# Xenoravel user guide

See [Architecture impact](impact.md) for file and symbol paths, upstream exposure, exports and diagnostic limits.

Select a file and choose **Explore symbols** or open
**Symbol Graph** in the visualization toolbar. See the [interactive guide and API](interactive-symbols.md).

Xenoravel is a local architecture explorer for source repositories. It builds a navigable map of internal dependencies, highlights circular dependency groups, and exposes file-level symbols and experimental static call resolution for Python, JavaScript and TypeScript. It is designed for code review and for understanding unfamiliar or AI-generated codebases.

**0.2.1 (formerly RepoAtlas)** · Python 3.10+ · Windows / Linux / macOS · native Tree-sitter grammars

For a quick review, select a repository and click **Analyze**. Select a file,
then open **Impact Analysis**. Check **Include type-only** before running.
Switch to **Dependency Path** to choose a destination. Expand results to read
source lines. **Export all JSON** includes hidden results within the search limits.
Close the dialog, open **Symbol Graph**, select a declaration and repeat for calls.
Use **Files** to return and **Analyze** after edits.

## Quick start

Install [Xenoravel from PyPI](https://pypi.org/project/xenoravel/) in an active virtual environment, then run it from the repository you want to explore:

```sh
python -m pip install xenoravel
xenoravel doctor
xenoravel serve .
```

To install a GitHub Releases wheel or a locally built archive in an active virtual environment, run
`python -m pip install --upgrade xenoravel-0.2.1-py3-none-any.whl`
or `python -m pip install --upgrade xenoravel-0.2.1.tar.gz` from the
directory containing the archive. Check `xenoravel --version` and `xenoravel doctor`.

For the source instructions below, run from the extracted project directory. Use a virtual environment to keep the CLI and grammars on the same interpreter.

### Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install .
.\.venv\Scripts\xenoravel doctor
.\.venv\Scripts\xenoravel serve .
```

### Linux

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
xenoravel doctor
xenoravel serve /path/to/project
```

Installation requests the native grammars by default. The legacy `.[syntax]` spelling still works. Python uses the standard AST. The application never installs packages at runtime. Git is optional for analysis. Doctor returns 1 for missing checks and tests JS, JSX, TS and TSX with real snippets. If running directly from source without grammars, check the lexical warning in Diagnostics or stderr, then repeat the pip command using the same interpreter. Neither .deps nor PYTHONPATH is needed.

The browser opens the local dashboard on `http://127.0.0.1:8765`. If it does not open, visit that address manually. You can change the repository path in the toolbar. Stop the server with Ctrl+C. Use `--port 0` to select a free port or `--port 8766` if the default port is occupied, or `--no-browser` to prevent automatic browser launch.

### CLI and Python API

```sh
python -m xenoravel scan /path/to/project -o report.json
python -m xenoravel scan . --max-files 500
python -m xenoravel symbols . -o symbols.json
python -m xenoravel calls . -o calls.json
python -m xenoravel --help
```

```python
from xenoravel.analyzer import analyze

report = analyze("./my-project")
print(report["stats"])
print(report["cycles"])
```

Editable installation for development:

```sh
python -m pip install -e .
xenoravel serve .
```

The distribution, CLI and import name are all `xenoravel`. Historical v0.2.0 and earlier releases use the former `repoatlas-local` distribution and `repoatlas` command/import. Do not install the unrelated PyPI package named `repoatlas`.

## Explore the architecture

1. **Overview** starts automatically above 35 files or 1.4 directed pairs per file. Change Depth to adjust directory prefixes. Click a group to expand its files. Circles count files and arrows count import references across groups. Dashed arrows are type-only. An asterisk marks mixed dependencies.
2. **File graph** keeps Free and Directories layouts. Select a file and enable Neighbors only to hide unrelated nodes.
3. **Hierarchical** places importers above dependencies in the visible graph. Click a cyclic component to inspect its members on the same level. Collapse all restores the condensed view.
4. **Matrix** uses importer rows and target columns. Scroll to explore the full selection. Click a colored cell for individual imports and line numbers. Mint indicates potential runtime use, violet type-only and gold mixed references. Toggle Groups for directory blocks, including internal links on the diagonal. Sort by directory, name or degree.
5. **Focus** follows incoming, outgoing or both directions for one to three hops from the selected file.
6. **Symbol Graph** (experimental) explores lexical and cross-file symbol relationships in Python, JavaScript and TypeScript. Select a declaration to inspect calls, construction, callers, and source locations. See the [Interactive Symbol Graph guide](interactive-symbols.md).
7. **Impact Analysis / Dependency Path** can trace potential upstream callers or importers, downstream dependencies, and paths between files or symbols. See [impact analysis and its limits](impact.md).


- Search by relative file path; filter by language, directory, or circular dependency group.
- Hide test files and configuration files independently. These filters change the file list and graph only; the JSON report still contains every analyzed file.
- Hide TypeScript type-only dependencies (`import type`, `export type`, and named `type` specifiers) without removing those edges from the analysis.
- Click a file or a graph node for outgoing imports, incoming imports, declarations, physical line counts, and approximate Python function complexity. Selecting a node paints outgoing edges green and incoming edges blue, and dims the rest of the graph.
- Use **Free** for the original force layout or **Directories** to group files by folder. **Labels** toggles node captions. Pan and zoom the graph; **Fit** resets the framing.
- A red outline marks a file on a potential runtime cycle. Gold marks a file that belongs to a cycle only when type-only edges are included. A circular group is a structural observation, not proof of a runtime error, and not necessarily a single simple cycle.
- Open **Diagnostics** for an architecture summary (highest incoming and outgoing counts, cycle groups, files without internal links) plus syntax errors, ambiguous modules, skipped oversized files, or truncation. Dependency counts describe coupling; they are not quality scores.
- **Export JSON** saves the complete analysis, even when the graph is filtered. Reports include the local absolute root path; inspect them before sharing.

## Analysis scope

| Feature | Python | JavaScript / TypeScript |
| --- | --- | --- |
| File inventory, dependency graph, cycle detection | Yes | Yes |
| Parsing | Standard-library AST | Tree-sitter with lexical fallback |
| Relative imports | Yes | Yes |
| Type-only imports | Not distinguished | `import type`, `export type`, and named `type` specifiers |
| Absolute imports | Local module index | Nearest tsconfig baseUrl and paths, otherwise external |
| Symbols | Functions, async functions, classes and nested declarations | Functions, methods, arrows, classes, interfaces, enums and type aliases |
| Function complexity | Approximate | Not yet |
| Legacy file-report call heuristics (`scan` / `analyze()`) | Best-effort named calls, selected import aliases and self/cls methods | Not available |
| Experimental symbol-level call resolution and graph | Best-effort lexical and cross-file calls | Best-effort lexical and cross-file calls (Tree-sitter required) |

The Symbol Graph UI, `xenoravel symbols` and `xenoravel calls` use the experimental [symbol index](symbols.md) and [call graph](call-graph.md). They resolve supported local bindings and common ES imports, aliases and exports across files, while reporting uncertain targets as candidates and missing targets as unresolved. After the index is built, the dashboard, `POST /api/calls` and `xenoravel calls` use the same resolved / candidate / unresolved call-site counts. Candidates are not counted as resolved. Until the index exists, the UI reports that the call index is not built. JavaScript and TypeScript require a usable Tree-sitter syntax tree for this index; files parsed via the lexical fallback are skipped. The ordinary file-level `scan`/`analyze()` report remains separate, and its `stats.resolved_calls` field reflects only the legacy Python heuristics. Dynamic dispatch, complex calls and compiler-driven type resolution remain incomplete.

The Python analyzer recognizes regular packages, common `src/` layouts and simple namespace paths. JavaScript/TypeScript resolution supports relative specifiers, including `.` and `..`, common source extensions, `index` modules, `package.json` `main`, literal static/dynamic imports and CommonJS `require`. Supported symbol bindings include `const lib = require('./mod')`, destructured `require`, `module.exports = name`, `exports.name = name` and `module.exports = require('./other')`. TypeScript `import type` / `export type` edges are marked `type_only` and kept in the report. A mixed import such as `import { type User, load }` is treated as a runtime dependency. The analyzer computes strongly connected components separately with and without type-only edges. No language server, runtime imports, compiler or type inference is used. Package `exports` maps remain unsupported.

### JSON report (schema_version 1)

The CLI, Python `analyze()`, local scan endpoint and browser export share one report. `version` identifies Xenoravel. Paths in `nodes[].id`, `edges[].source` and `edges[].target` are relative to `root`.

Each node adds `parser` and `imports` (including unresolved records with a null target). Tree-sitter ranges on imports and symbols use one-based lines and UTF-8 byte columns with exclusive ends. They cover declarations or calls, including the expression itself for arrows. Syntax diagnostics can accompany partial results. The lexical engine lacks reliable ranges, full declarations and syntax diagnostics.

Each directed file pair has one edge. For example, a type import on line 2 and a value import on line 5 produce these fields.

```json
{"source":"app.ts","target":"lib.ts","kinds":["import"],"type_kinds":["import type"],"lines":[2,5],"count":2,"type_only":false,"mixed":true}
```

- `kinds` retains v0.1.0 names including `import`, `export`, `dynamic import` and `require`. Consumers of v0.1.1 should look for `import type` and `export type` in `type_kinds` instead. Both lists are sorted and unique.
- `type_kinds` records wholly type-only declarations. A single mixed clause contributes a potential runtime dependency and no type-only declaration. `type_only` is true only if every occurrence is type-only. `count` counts occurrences and `lines` lists unique one-based start lines.
- `cycles` lists full components with cycles. `cycle_groups` adds a `kind` to each group. A `type` group loses every cycle when type-only edges are removed, even if it contains value imports. A `runtime` group contains one or more potential runtime cycles.
- `runtime_cycles` lists components after removing type-only edges. Node fields `cycle` and `runtime_cycle` are independent one-based indexes into the respective lists or null. `cycle_kind` describes the full group. Use `runtime_cycle` to check individual membership.
- `stats`, `summary`, diagnostics and the inspector describe the complete scan. Filters intersect in the list and graph. Hiding type-only dependencies switches cycle highlighting and **Cycles only** to runtime membership. Other filters keep report membership for the sidebar. Hierarchical recomputes components after filtering. Focus persists until the selected file is filtered out or selection is cleared.

### Limitations

This is a static **architecture aid**, not a compiler or proof of correctness. Conditional imports are treated as potential dependencies. Runtime import hooks, Python wildcard re-exports, local alias shadowing, dynamic dispatch and complex calls are not fully resolved. Computed import paths are unsupported. Compiler options and type erasure can change runtime behavior. The fallback JS/TS token scanner is deliberately approximate; it is not a replacement for a full parser and may misinterpret complex regular expressions, templates or unusual syntax. Type-only detection follows common TypeScript import syntax and does not use the TypeScript compiler, so unusual specifier lists can be misclassified. Inherited tsconfig settings, monorepo package resolution and package `exports` are not supported yet. Unresolved absolute Python imports may be external, standard-library, or an unrecognized local module. Physical lines include comments and blanks. Call resolution and complexity are estimates. A file graph ignores imports that resolve back to the same file. Test and config filters use path and filename heuristics (`tests/`, `*.test.ts`, `*.config.js`, `settings.py`, and similar names).

Git-aware scans use `git ls-files` to honor ignore rules for untracked files; without Git, a built-in directory exclusion list is used. Common generated folders are skipped, symlinks/junctions are not followed, source files over 1 MiB are flagged, and scans default to 3,000 candidate files. Node-link views show up to 180 nodes at once, prioritizing connected files; filter the list or use Focus to explore a larger graph. The JSON report retains all analyzed files.

## Privacy and architecture

Xenoravel reads source text without executing it or importing project modules. There is no telemetry, external frontend CDN, API key, or cloud dependency. The server binds to IPv4 loopback only and protects scan requests with a per-session token and host/origin validation. It is intended for local use, not exposure through a public reverse proxy.

```text
xenoravel/
  analyzer.py       Public analyze() and scan orchestration
  files.py          Discovery, size limits and file roles
  ir.py             Typed syntax and resolution records
  languages/        Analyzer contract, Python and JS/TS engines
  graph.py          File pairs, degrees and iterative SCC
  metrics.py        Counts and architecture summary
  report.py         Schema 1 serialization
  server.py         Loopback HTTP API and embedded web assets
  __main__.py       CLI
  web/              Browser interface, Canvas graph and file inspector
tests/              Standard-library unittest suite and eight fixture projects
.github/workflows/  Cross-platform CI
```

See [Architecture](architecture.md) for the data flow, extension guide,
regression snapshots and current limitations. Public entry points and schema 1
remain compatible in 0.2.1 with additive JSON fields. See the [validation report](validation.md). The language interface is internal.

## Local preferences

The repository input suggests up to ten successful paths. The browser stores paths, selection, mode, filters, manual depth and display controls in localStorage for this host and port. Clear history removes paths and their associated preferences. Reset settings keeps history. A disabled storage backend limits preferences to this session. Scans run locally. Use a private browser profile on shared machines.

Overview chooses a prefix depth based on the largest group. Hover or open a group for internal, incoming and outgoing import counts. Use Collapse all to undo expansions. Large file lists load in batches of 150.

## Development

```sh
python -m unittest discover -s tests -v
node --test tests/views.test.js
python -m pip install build
python -m build
python -m pip check
python -m xenoravel scan . -o self-report.json
```

### Roadmap

- [x] Local explorer and portable JSON report
- [x] Python AST import / declaration analysis and SCC detection
- [x] Initial JavaScript / TypeScript dependency extraction
- [x] Directory grouping, visualization filters and TypeScript type-only imports
- [x] Extensible parser interfaces and Tree-sitter JS/TS parsing
- [x] Experimental lexical symbol resolution and symbol-level call graph for Python, JavaScript and TypeScript
- [x] Interactive Symbol Graph, impact analysis and dependency paths
- [ ] Improve symbol resolution accuracy and coverage (including dynamic dispatch, alias mutation and scope edge cases)
- [ ] Inherited tsconfig settings, monorepo support and custom ignore patterns
- [ ] Unused public symbol candidates with explicit confidence levels
- [ ] Snapshot comparisons between Git revisions and architecture rules

## License

MIT — see [LICENSE](../LICENSE).
