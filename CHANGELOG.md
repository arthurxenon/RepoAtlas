# Changelog

## 0.2.1

### Changes since 0.2.0

- RepoAtlas is now Xenoravel. The Python distribution, import package and command are all named `xenoravel`. Historical RepoAtlas releases remain available under their original name. Schema version 1, graph semantics and JSON field names are unchanged.
- The local HTTP token header is now `X-Xenoravel-Token`. Previous `X-RepoAtlas-Token` and `X-RepoTrellis-Token` headers remain accepted for migration. Browser preferences are retained.
- Updated the README, user guide, screenshots, demo, packaging checks and test tooling for the new name. Installation instructions cover a future PyPI release, GitHub Releases wheels and a local checkout.
- First-run call statistics now come from the symbol index: resolved, candidate and unresolved counts. Until the index is built the dashboard shows that state instead of a misleading zero. Schema 1 `stats.resolved_calls` remains the legacy Python heuristic.
- Symbol Graph opens a selected file on recommended functions, classes and methods, ranked by resolved links. Files without those declarations show an empty recommended list. All declaration kinds remain available.
- Impact Analysis distinguishes an empty resolved search from candidate-only links and offers to include candidates without enabling them automatically.
- CommonJS resolution handles `require('.')`, `require('..')`, directory indexes, `package.json` `main`, and supported `module.exports` / `exports.name` / destructured `require` bindings. JavaScript `require` prefers a `.js` file over a TypeScript sibling. Replaced or shadowed `require` loaders, detached `exports`, and uncertain public objects stay unresolved. Simple alias exports such as `module.exports = exports` remain supported. Dynamic and computed cases stay unresolved.
- Changing, creating or removing `package.json` or `tsconfig.json` invalidates a scan, including after the symbol index is built, and asks for Analyze again.
- Added contributing notes and GitHub issue templates.

This changelog describes the 0.2.1 source tree. It does not claim that the distribution has already been published to PyPI or that a GitHub Release has been created.

## 0.2.0

### Changes since 0.1.5

- Explore Python, JavaScript and TypeScript declarations with the optional scope-aware symbol index. Export references and call graphs with `repoatlas symbols` and `repoatlas calls`.
- Use the [Symbol Graph](docs/interactive-symbols.md) to search declarations, expand callers and callees, inspect unresolved sites and preview source locally.
- Trace [dependency paths and impact](docs/impact.md) for files and symbols. Compare shortest and fully resolved routes, filter type-only dependencies and export bounded results as JSON.
- Review fan-in, fan-out, recursion and unreferenced declarations through the Python and local HTTP APIs. Filter test and configuration files independently in the UI.
- Improved package and module resolution, type-only forwarding, scan invalidation and request validation. CI checks archive contents and runs tests against an installed wheel.
- Existing file reports retain their workflow with additive JSON fields. Symbol and call analysis remain experimental. See [static analysis limits](docs/symbols.md#absolute-self-imports).

## 0.2.0rc2 (historical candidate)

- Separate JS and TS member names from lexical bindings and preserve class expression names.
- Respect type-only forwarding and parenthesized default exports.
- Resolve Python package attributes and relative imports at the scan root.
- Invalidate stale scans across queries, reject malformed request targets and enforce the raw expansion limit.
- Handle single-pass SCC inputs, enable neighbor filtering on selection and supply an inline favicon.
- Check both archives and run the installed wheel outside the checkout in CI.

## 0.2.0rc1 (historical candidate)

- Keep the shortest impact chain and show a separate fully resolved route when available within the shared budget.
- Filter type-only imports in both file queries and label mixed and potential runtime dependencies.
- Treat calls through reassigned Python module attributes conservatively and reject direct JS class calls without new.
- Reject nonstandard JSON numbers and return a client error for unreadable Python source encodings.
- Separate parser fallback checks from the installed test suite in CI.

## 0.2.0b1 (historical prerelease)

- Added [Dependency Path and Impact Analysis](docs/impact.md) for files and symbols with directional witnesses, limits, candidate tracking and JSON export.
- Added local HTTP and Python queries, ranked fan-in/out, bounded transitive reach, recursion and unreferenced declaration review.
- Added independent test/config exclusions, a calls-first inspector, scoped Python lambda positions and shorter graph labels.

## 0.2.0a3 (historical prerelease)

- Added [Symbol Graph](docs/interactive-symbols.md) with a searchable declaration tree, bounded neighborhoods, branch expansion and keyboard navigation.
- Added a site-based inspector, candidate groups, unresolved calls and read-only local source windows.
- Added lazy, scan-scoped symbol, neighborhood and source queries to the loopback server.

## 0.2.0a2 (historical prerelease)

- Added the [experimental symbol graph](docs/call-graph.md), Python queries, call metrics and separate resolved and expanded recursion analysis.
- Added optional `symbols` and `calls` JSON commands and tracked heritage subjects and TypeScript implements clauses.

## 0.2.0a1 (historical prerelease)

- Added [experimental symbol resolution](docs/symbols.md) for Python, JavaScript and TypeScript through `repoatlas.analyzer.analyze_symbols`.
- Preserved the file report, CLI and HTTP workflows. The optional index records lexical scopes, declarations, references and possible targets.

## 0.1.5

- Prevented simultaneous Windows listeners on one port. Startup prints the active version.
- Standard pip installation includes Tree-sitter and both grammar packages. Added doctor and actionable lexical fallback diagnostics.
- Cached JS/TS candidates per scan, bounded file reads and checked Windows reparse points.
- Added mixed lexical import flags, regression cases and reproducible profiling tools.
- Improved directory aggregation, SCC layout, matrix navigation and list pagination. Saved per-project preferences locally.
- Preserved schema 1, the Python facade and existing commands. No new call graph.


## 0.1.4

- Added optional Tree-sitter JS/JSX/TS/TSX syntax analysis, lexical fallback diagnostics, symbol ranges and per-reference import details.
- Added nearest tsconfig baseUrl and paths lookup, extension substitutions and ambiguity diagnostics.
- Added Overview, SCC-based Hierarchical and scrollable Matrix views, directed Focus depth and neighbor filtering.
- Extended diagnostics with directory coupling and cycles, combined file degree and unresolved references.
- Retained CLI, Python and HTTP entry points and schema 1. Added parser, imports, mixed flags and columns.
- Added regression fixtures, browser projection tests and [validation results](docs/validation.md).

## 0.1.3

- Split file discovery, language analysis, dependency graphs, metrics and schema 1 serialization behind the existing analyze() entry point.
- Separated syntax records from resolved dependencies and call targets. Python and JS/TS now use the same internal analyzer contract.
- Added a test-only analyzer, graph and resolution tests, and complete v0.1.2 report snapshots for seven repositories.
- Updated version metadata and the dashboard version label. No language, endpoint, CLI option or runtime dependency was added.

## 0.1.2

- Restored schema 1 import and export names in `edges[].kinds`. Read type-only declaration names from `type_kinds`. Mixed edges stay visible when type-only dependencies are hidden.
- Fixed long import lists, re-exports of a symbol named `from`, and false literal matches in computed dynamic paths.
- Reused runtime component membership to classify full groups. The inspector and graph now distinguish individual membership from group classification.
- Preserved Focus across compatible filters, cleared hidden selections, separated reciprocal arrows and kept zoom when toggling labels.
- Added seven fixture projects and CLI/API parity checks. The broken Python fixture intentionally produces a diagnostic when scanning this repository.
