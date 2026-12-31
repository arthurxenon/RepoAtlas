# RepoTrellis analysis pipeline

## Decisions

Keep the synchronous analyze(root, max_files) facade shared by HTTP and CLI.
Use per-scan resolver instances so indexes cannot leak between scans.
Collect syntax first, then resolve against all discovered paths, including
files with parse errors. Keep source locations on references. Aggregate
resolved imports by file pair only after resolution. Run the same iterative
SCC algorithm twice. Serialize schema 1 at the boundary.

## Flow and ownership

1. CLI and HTTP both call `repotrellis.analyzer.analyze(root, max_files=3000)`.
   The facade composes built-ins. Internal `run_analysis` accepts an explicit
   tuple of engines, so tests can add one without global registration.
2. `files.discover` uses the registered suffixes and Git or the filesystem walk.
   `read_source` enforces the 1 MiB limit before the language decoder runs.
   Python uses its encoding cookie rules. The default is UTF-8 with optional BOM.
3. `languages/python.py` parses an AST, then visits it once for declarations,
   imports and calls. Complexity is estimated in the visitor because it needs
   Python syntax. `languages/javascript.py` selects `trees.py` or the token fallback.
   The tree visitor uses an explicit stack and cached grammar objects. Each file
   gets a fresh parser. ERROR and missing nodes generate diagnostics with
   locations. Valid subtrees can still contribute symbols and imports.
   The adapter recognizes the TypeScript grammar recovery for export type *.
   All engines return `Syntax`.
4. The facade constructs each used resolver factory once per scan. A resolver
   receives every `SourceFile` and the diagnostic list. Python builds an index
   of unambiguous module names and qualified symbols. Local aliases feed
   `resolve_call`. JS and TS share extension and index-file lookup.
5. `graph.build_graph` consumes file IDs and resolved dependencies. Each
   directed pair contributes one degree at each end, even for repeated imports.
   A pair is type-only when every occurrence is type-only. Self imports are
   discarded here. The standalone SCC function also supports self-loops.
6. `metrics.statistics` counts files, symbols, resolved calls and graph facts.
   `report.make_report` converts records to schema 1 and calls the legacy
   architecture summary helper on the sorted node projections. This preserves
   tie-breaking and the existing summary API. No parser constructs a JSON node.

The graph imports only IR and standard-library types. Language implementations
depend on IR and the language contract. Neither layer imports the facade.
File classification belongs to the report projection and does not remove tests
or configuration files from analysis.

## Records and invariants

- `SourceFile` owns the root-relative POSIX path, language, module identifier,
  physical line count, optional error and syntax. Source strings and ASTs are
  not retained in the report. Symbols have start and optional end lines.
- `ImportRef` preserves the written module, declaration kind, type flag and
  one-based line. Re-exports have kind `export`. Optional binding name, alias,
  relative level and scope information support Python. `Call` stores its caller,
  spelling and line. Locations are relative to the enclosing file.
- `Resolution` stores `Dependency` objects pointing to original references,
  `Missing` entries with their external classification, and a sparse map of
  calls to `Target`. An absent call target serializes as null. A target file
  must exist in the scan. A parser never needs to predict which files exist.
- Read and parse failures leave a file in the graph. `Diagnostic` carries a
  path, message and optional line. Schema 1 exposes path and message only.
  Ambiguous Python modules and scan truncation also produce diagnostics.
- Removing type-only edges cannot merge SCCs. A full group is classified as
  runtime when any member is in a runtime SCC. Full and runtime indexes are
  independent and one-based. Static membership does not predict a runtime error.

## Adding an analyzer

1. Implement `parse(source, path) -> Syntax`. Extract supported declarations
   only. Leave unsupported collections empty. Raise a syntax or decoding error
   for a failed file. Never execute repository code.
2. Implement a resolver class accepting `(files, diagnostics)`. Its
   `resolve(file) -> Resolution` method must return root-relative targets or
   missing references. Reuse an existing resolver when module semantics agree.
3. Create an `Analyzer` with language label, dotted suffixes, capability names,
   parser and resolver factory. Optional module and decode functions override
   path identity and UTF-8. Capabilities document supported extraction and do
   not enable parser features. Duplicate suffixes fail during registration.
4. Exercise the engine with an explicit tuple before adding it to `BUILTINS`.
   Production registration is explicit. There is no dynamic plugin loading.

The executable example lives entirely in `tests/test_architecture.py`.

```python
LINKS = Analyzer("Links", (".links",), frozenset({"imports"}), parse_links, LinkResolver)
report = analyzer.run_analysis(root, 10, (*analyzer.BUILTINS, LINKS))
```

To replace the JS/TS scanner, preserve the existing reference kinds, line
numbers and type flags and supply a new parse callable. Keep JSResolver if
the lookup rules stay the same. Run the snapshot suite before changing lookup.

## Validation and limits

Run `python -m unittest discover -s tests -v` from the project root.
The seven files in `tests/expected/` came from v0.1.2 CLI scans of the matching
fixture directories. The regression test substitutes root and version, removes
new parser, import, column and mixed metadata, normalizes newly available JS
end lines and excludes the optional lexical warning before comparing legacy fields. Treat a
difference as a behavior change. Review it against a separately checked-out
baseline and document the reason before updating an expectation.

The token scanner still approximates templates, regexes and unusual syntax.
Python binding is heuristic, particularly for shadowing and dynamic calls.
Call keys with identical spelling, caller and line share one resolution.
The JSON summary helper still consumes node dictionaries. The internal
extension interface has no external compatibility guarantee. The scan holds
IR, graph and report projections in memory during serialization.

## JavaScript resolution

The facade calls the optional configure_root hook on each per-scan resolver.
The JS resolver caches the nearest tsconfig.json at or above the source folder
within the scan root. JSON comments and trailing commas are supported. It reads
compilerOptions.baseUrl relative to the config and paths relative to that base
(or the config directory). Exact aliases precede the longest matching prefix
with one wildcard. Substitutions are tried in order, then baseUrl. Only paths
in the source index are eligible. Local and matched alias misses are unresolved.
Other bare misses remain external estimates, including unknown baseUrl names.

An explicit JS extension tries the named file before TS substitutions.
Extensionless specifiers try .ts, .tsx, .d.ts, .js, .jsx, .mts, .cts, .mjs
and .cjs. Directory specifiers, including `.`, `..` and `../`, then try
`package.json` `main` when that file is readable JSON with a relative `main`
that stays inside the scan, and finally index variants. Lookup keys are
normalized so a parent directory of the scan root resolves to index files
instead of the invalid spelling `..js`. Multiple matches generate a diagnostic
and the first wins. Relative paths use POSIX spelling. No extends, references,
include or exclude evaluation, package `exports` maps, URL loading, file
generation, case folding or full NodeNext semantics. No JS binding or type
checker runs.
A shadowed require can be misidentified. Computed paths and interpolation
are skipped. Escape sequences in module names are not decoded. A potential
runtime reference may be removed by a compiler. Syntax recovery can produce
false diagnostics. The lexical fallback cannot reliably identify mixed clauses.

## Browser projections

views.js computes new collections from the report. explorer.js binds controls,
matrix rendering and directory diagnostics. app.js owns selection, the report,
the inspector, the node-link canvas and export. The shared filter intersects
file predicates and induces edges on those endpoints. Cycle membership for
filtering uses the full or runtime report. Hiding type-only edges retains mixed
pairs and their original import counts. Focus performs separate bounded forward
and reverse traversals and displays the subgraph induced by their union.

Overview groups directory prefixes (deepening while a group exceeds 60% of files, with a 48-group soft cap).
Each ordered pair stores its source file pairs, summed occurrence count and
type flags. Expansion maps members to individual file IDs. Internal links
appear when expanded or on the grouped matrix diagonal. Directory diagnostics
use full directory paths. Mutual reachability between directories may involve
different files on each side without any file cycle.

Hierarchical runs iterative Kosaraju on visible edges, ranks the condensed DAG
by longest path from a source, and orders levels with four alternating neighbor
barycenter sweeps. Expanded SCCs retain the component rank. For free layout,
force relaxation and spacing precede a bounded search for swaps that reduce
straight-line crossings on small graphs. Neither layout guarantees planarity.
The 180-node drawing cap applies after grouping or condensation. It may hide
intermediate nodes. Inspect the caption, narrow filters or switch to Matrix.

Matrix indexes ordered pairs with a NUL separator, impossible in file names.
The scroll extent represents the entire square while the sticky canvas paints
only visible cells and headers. Storage scales with nodes and edges. The file
list renders 150 rows at a time. Diagnostics still allocate entries for the full scan.

## Stabilization in 0.1.5

Each JS resolver memoizes the ordered set of matching files for a normalized
candidate root. The index remains immutable throughout resolution. A new scan
creates a new resolver, including fresh negative results and tsconfig state.
Python uses AST. The doctor command calls the native parser directly so a
fallback cannot make a grammar check pass.

The layered layout tries adjacent swaps within a rank after barycenter sweeps.
Only strict reductions of proper straight segment intersections survive.
The search stops after six passes or a fixed comparison budget and skips
graphs above 65 displayed vertices or 180 edges. Expanded SCC peers and long vertical edges use
curved routes. Geometry stays independent of browser storage and zoom.

The browser validates saved selections against the filtered rescan. It saves
preferences for ten recent roots per origin. No report or session token is
written to storage. Unavailable storage falls back to session memory.

For 0.2, keep occurrence-level call references separate from aggregated file
edges. The existing Call and Target records support the Python estimates.
Stable declaration identifiers, lexical scope bindings, provenance and
ambiguous targets still need design before cross-language resolution.
