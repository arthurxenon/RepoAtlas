# Symbol resolution (introduced in 0.2.0)

For the development UI and snapshot API see [Interactive Symbol Graph](interactive-symbols.md).

The experimental Python entry point runs locally. It reads source without importing or running the project. To save just the experimental document, use the following from a checkout with dependencies installed.

```python
import json
from pathlib import Path
from repotrellis.analyzer import analyze_symbols

report = analyze_symbols(".", max_files=3000)
index = report["symbol_index"]
Path("symbols.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
```

The ordinary `analyze(root, max_files)`, CLI and HTTP endpoints keep schema 1 and their existing file-level call heuristics. Only the new function adds `symbol_index`. Use its references for symbol work. Check the enclosing report's `truncated` and `diagnostics` before interpreting missing targets.

## Pipeline

1. Existing discovery, decoding and parsers produce the file IR. In experimental mode the parser also hands off the same AST or Tree-sitter tree.
2. The language collectors in `repotrellis/symbols` register declarations in per-file tables keyed by ID.
3. During this walk each scope maps local spellings to lists of IDs. The collectors buffer syntax-only reference records alongside declarations so that the tree can be released immediately.
4. The existing file resolvers supply import destinations. Python matches statement and alias metadata. JS/TS matches source positions and rejects ambiguous file choices. Each unit links its exports and applies deferred writes and scope directives.
5. The buffered references now have complete enclosing tables, including later bindings. Reads, calls, construction, inheritance and selected writes remain distinct.
6. Lookup walks outward, then follows only matching imports and exports. A visited set limits each traversal to 64 distinct export states and breaks cycles. Member chains over 64 components are unsupported. There is no repository-wide name search.
7. Serialization produces flat tables. Follow scope parents to the nearest owner for a caller or lexical context. The optional [graph builder](call-graph.md) consumes this index separately. Heritage references include the derived declaration ID in `subject` and TS `implements` has its own reference kind.

## Document version 1

- `skipped` lists discovered files without a usable semantic tree, including syntax errors, lexical fallback and excessive nesting.
- `scopes` contains `id`, `file`, `kind`, nullable `parent` and `owner`, and Python `directives`. Scope IDs are `<path>#s<zero-based scope ordinal>`.
- `symbols` contains `id`, `file`, `scope`, `name`, `qualified`, `kind`, `line`, `column` and `exports`. Examples of kinds include function, method, constructor, arrow, class, interface, parameter, import and variable. Qualified names use enclosing named declarations separated by dots. Blocks can share a qualified name. Exports are direct public spellings on local bindings. Python includes all module bindings accessible by attribute, including private names. Forwarding exports are followed during resolution.
- IDs use `<repository-relative POSIX path>#<line>:<column>:<zero-based declaration ordinal in file>`. The last separator identifies the suffix even in paths containing `#`. Ordinals follow deterministic collector order. IDs distinguish overloads and repeated bindings within the same snapshot and parser version. Edits can change IDs.
- Positions are one-based UTF-8 byte coordinates. Python definitions start at the declaration node, JS/TS generally at the name. References start at the expression.
- `references` contains `file`, `scope`, `line`, `column`, `name`, `kind`, `status` and sorted unique `targets` (symbol IDs). Kinds include `read`, `call`, `new`, `inherits`, `extends_type` and `write`. Construction points to the class when known. Its constructor is a separate declaration inside the class.

| Status | Interpretation |
| --- | --- |
| resolved | One statically identified binding under supported lexical and module rules. Execution and reachability are unknown. |
| candidate | One or more plausible declarations with uncertainty from dispatch, mutation, decorators, multiple declarations or export paths. |
| unresolved | Empty targets. Examples include computed calls, missing modules and calls through untyped parameters. |

For example, if `lib.py` declares `def f(): pass`, then `from lib import f as go` followed by `go()` resolves to `lib.py`'s `f`. The expression `callback = go` produces a read of the same symbol. A nested `def go` shadows the import. In a method, `self.run()` or `this.run()` yields a candidate for a known class member. A TS function with two overload signatures and an implementation yields three candidates. A computed `obj[key]()` yields an unresolved call.

## Scope rules and limitations

Python modules provide global bindings. Functions, lambdas and comprehensions introduce scopes. Methods skip the class namespace for bare names. Explicit global and nonlocal directives redirect binding lookup. The first positional parameter of an undecorated method can identify a receiver. Wildcard imports impede certainty.

JS/TS uses module or file-local script global scopes, function and class scopes, lexical blocks and function-scoped var. Arrows inherit the enclosing receiver in methods. Ordinary nested functions break that chain. ES imports, aliases, namespaces, default and named exports and star forwarding are supported in common forms. Type-only imports cannot establish runtime calls.

This is a lexical approximation. There is no control-flow ordering, definite assignment, temporal dead zone simulation, full destructuring analysis, shared browser global environment or dynamic loader. CommonJS support is limited to literal `require` bindings, simple destructuring, and top-level `module.exports` / `exports.name` assignments whose right-hand side is an identifier, object of identifiers, function or class, or another literal `require`. Computed exports, reassigned loaders and `require(variable)` stay unresolved. Conditional declarations may be unavailable at runtime. Python star exports and __all__, descriptor behavior, monkey patching, inherited member search, computed properties, static versus instance dispatch, inferred instance types, TS namespace merging, generic specialization and overload selection remain incomplete. The collectors do not enumerate every type annotation or implicit operation. Repeated assignments can produce separate variable records. An unresolved call can still have independently resolved argument reads.

## Validation

Run `python -m unittest discover -s tests` with installed grammars.
Direct JS class calls without new are unresolved. Python writes to dotted
attributes weaken calls through the same binding and spelling. Aliases,
runtime mutation, decorators, callbacks and inheritance can change dispatch.

Run `python -m tools.bench_symbols` for deterministic, equal-sized Python and TS import rings with one cross-file call per file. To reproduce the original measurement use the same benchmark script with `--baseline` against v0.1.5. Times below are medians of three warm scans after one warm-up. Peak MiB comes from a separate tracemalloc scan and excludes native parser allocations and process overhead. The clock includes discovery and the standard report. Measurements used Windows and Python 3.14.7.

| Files | v0.1.5 seconds / MiB | Alpha ordinary seconds / MiB | Alpha with index seconds / MiB |
| ---: | ---: | ---: | ---: |
| 20 | 0.0796 / 0.28 | 0.0604 / 0.28 | 0.0628 / 0.28 |
| 2,000 | 1.6182 / 9.22 | 1.3930 / 9.25 | 1.5080 / 22.91 |

The final paired difference was 2.4 ms on 20 files (no peak difference at this precision) and 115 ms (+8.3%) and 13.66 MiB on 2,000. An earlier development run on 2,000 measured 1.1827 versus 1.4711 seconds (+24.4%) and 9.25 versus 22.77 MiB. Filesystem and discovery latency vary. The separate baseline run does not establish a speedup. These small generated modules exercise many imports, with limited nesting and few declarations per file.

## Absolute self-imports

Inside `pkg/__init__.py`, an absolute self-import such as `from pkg import x`
can be misresolved if the package defines an attribute `x` and also contains
`pkg/x.py`. The binding visible during package initialization depends on
execution order. The index does not simulate that sequence. Check the
initializer and the submodule before relying on a call target or impact
path through this binding, even if the graph shows a single resolved target.
