<p align="center">
  <img src="docs/assets/banner.svg" alt="RepoAtlas — understand the architecture behind your code" width="100%">
</p>

<p align="center">
  <a href="https://github.com/arthurxenon/RepoAtlas/releases/tag/v0.1.5"><img src="https://img.shields.io/badge/release-v0.1.5%20alpha-9be0c3?style=flat-square" alt="Release v0.1.5 alpha"></a>
  <a href="https://github.com/arthurxenon/RepoAtlas/actions/workflows/ci.yml"><img src="https://github.com/arthurxenon/RepoAtlas/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-81b7f4?style=flat-square" alt="Python 3.10 or later">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-9be0c3?style=flat-square" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#explore-your-architecture">Features</a> ·
  <a href="docs/user-guide.md">User guide</a> ·
  <a href="docs/impact.md">Architecture impact</a> ·
  <a href="docs/interactive-symbols.md">Interactive Symbol Graph</a> ·
  <a href="docs/symbols.md">Experimental symbol resolution</a> ·
  <a href="docs/architecture.md">Architecture</a> ·
  <a href="https://github.com/arthurxenon/RepoAtlas/releases">Downloads</a>
</p>

## A map of your codebase

RepoAtlas is a local repository architecture explorer that turns source files into navigable dependency graphs. Start with a high-level map of the repository, drill down into individual files, and inspect imports, symbols, coupling and circular dependencies without running the code being analyzed.

It is built for understanding unfamiliar repositories, reviewing AI-generated code and exploring the structure of growing projects. No accounts, API keys, cloud processing or telemetry are required to use the application.

<p align="center">
  <img src="docs/assets/focus.png" alt="RepoAtlas Focus view showing the analyzer module, its incoming and outgoing dependencies, and file inspector" width="100%">
  <br><sub>RepoAtlas exploring its own source code. Tests and configuration files are hidden in the view; the summary describes the complete scan, including intentionally invalid test fixtures.</sub>
</p>

## Explore your architecture

| View | What it helps you understand |
| --- | --- |
| **Overview** | Aggregate dependencies between directories and expand groups to discover their contents. |
| **File graph** | Inspect individual files with free or directory-based layouts, selecting nodes to highlight imports and dependents. |
| **Hierarchical** | Follow dependency levels; expand condensed circular groups without imposing a false hierarchy. |
| **Matrix** | Explore dense graphs as a directed matrix of files or directory groups. |
| **Focus** | Follow incoming, outgoing or both directions up to three dependency hops from a selected file. |

<details>
<summary><strong>Overview — directory-level map</strong></summary>

![Overview with directory groups and aggregated dependency links](docs/assets/overview.png)

</details>

<details>
<summary><strong>File graph — dependencies and inspector</strong></summary>

![File graph highlighting incoming and outgoing links for a selected module](docs/assets/file-graph.png)

</details>

<details>
<summary><strong>Hierarchical — dependency layers</strong></summary>

![Hierarchical view arranging importers above their dependencies](docs/assets/hierarchical.png)

</details>

<details>
<summary><strong>Matrix — directed dependency matrix</strong></summary>

![Matrix of directed imports with color-coded cells](docs/assets/matrix.png)

</details>

### Analysis at a glance

- **Static parsing:** Python AST and Tree-sitter for JavaScript, JSX, TypeScript and TSX, with a lexical fallback when native grammars are unavailable.
- **Dependency resolution:** relative imports, common Python layouts, JavaScript index modules and supported TypeScript `baseUrl` / `paths` aliases.
- **Cycle analysis:** strongly connected components in both the full graph and the graph of potential runtime dependencies. Type-only cycles are differentiated from potential runtime cycles.
- **File inspector:** declarations, import locations, unresolved references, incoming and outgoing links, approximate Python complexity and best-effort Python call resolution.
- **Filtering:** language, directory, tests, configuration files, type-only imports and cycles. Complete JSON reports remain intact when the visualization is filtered.
- **Local workflow:** browser-based UI, CLI, Python API, saved local preferences and a diagnostic command for the installation environment.

## Quick start

For the **unreleased 0.2.0rc2** install or upgrade this checkout with `python -m pip install --upgrade .` and run
`repoatlas serve .`. Select a file or symbol and choose **Impact Analysis ·
Dependency Path**. Inspect upstream callers, follow downstream imports, or
export chains with source locations. See [limits and Python API](docs/impact.md).
Published alpha packages predate these tools.

The server caches one scan and builds its symbol index on demand. There is no
background file watcher. A mismatch during indexing or a changed source preview
invalidates the scan for every query. Choose **Analyze** after editing files.
Unobserved edits can leave cached results visible until the next scan.

Python decorator expressions are indexed as written. A bare decorator is a
read, and an explicit factory call is a call. Implicit application and returned
wrappers are outside the call graph. Calls to decorated definitions remain
candidates in the symbol index. Package attributes take precedence over matching
submodules when statically known. Dynamic imports and execution order can leave
targets unresolved.

To test a locally built wheel, run
`python -m pip install --upgrade dist/repoatlas_local-0.2.0rc2-py3-none-any.whl`
and `repoatlas doctor`. Export the index with `repoatlas symbols . -o symbols.json`
or the call graph with `repoatlas calls . -o calls.json`.

![Shortest candidate and fully resolved static route](docs/assets/impact-rc.png)


Requires **Python 3.10+**. Install in a virtual environment so the CLI and native language grammars use the same interpreter. Git is optional for analysis.

### Install from a release

Download `repoatlas_local-0.1.5-py3-none-any.whl` from the [first alpha release](https://github.com/arthurxenon/RepoAtlas/releases/tag/v0.1.5).

```sh
python -m pip install repoatlas_local-0.1.5-py3-none-any.whl
repoatlas doctor
repoatlas serve /path/to/your/project
```

On Windows, pass a quoted directory path, for example `repoatlas serve ".\example"`.

The browser opens the explorer at `http://127.0.0.1:8765`. Use Ctrl+C to stop the server. If the port is occupied, use `--port 0` to pick a free port.

### Install from source

```sh
git clone https://github.com/arthurxenon/RepoAtlas.git
cd RepoAtlas
python -m venv .venv
```

<details>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\python -m pip install .
.\.venv\Scripts\repoatlas doctor
.\.venv\Scripts\repoatlas serve .
```

</details>

<details>
<summary>Linux / macOS</summary>

```sh
. .venv/bin/activate
python -m pip install .
repoatlas doctor
repoatlas serve .
```

</details>

The distribution is `repoatlas-local`, while the CLI and Python import are both `repoatlas`. The package is not published to PyPI. `pip` installs the native parser dependencies; the application itself performs no runtime package installation.

### CLI and Python API

Generate a machine-readable architecture report without the UI:

```sh
repoatlas scan /path/to/project -o report.json
repoatlas scan . --max-files 500
repoatlas --help
```

Use the public Python API in your own tooling:

```python
from repoatlas.analyzer import analyze

report = analyze("./my-project")
print(report["stats"])
print(report["cycles"])
```

## Language support

| Capability | Python | JavaScript / TypeScript |
| --- | --- | --- |
| Parser | Standard-library AST | Tree-sitter, lexical fallback |
| File dependencies and cycles | Yes | Yes |
| Relative imports | Yes | Yes |
| Absolute / aliased imports | Local module index | Supported `tsconfig` aliases |
| Declarations and symbols | Functions, classes, nested declarations | Functions, arrows, methods, classes, interfaces, enums, type aliases |
| Type-only dependency classification | Not distinguished | Yes |
| Approximate function complexity | Yes | Not yet |
| Static call resolution | Best-effort | Not yet |

## Local-first by design

RepoAtlas reads source text rather than executing programs or importing their modules. Its HTTP server binds to IPv4 loopback only and uses a local session token with host/origin validation. The tool is designed for local use, not exposure as a public server. Reports contain absolute repository paths, and the browser can store recent paths and preferences locally — inspect exported data before sharing it.

## Documentation and development

| Document | Contents |
| --- | --- |
| [User guide](docs/user-guide.md) | Installation, all views, filters, report schema, configuration and limitations |
| [Architecture](docs/architecture.md) | Internal modules, intermediate representation, analysis pipeline and extension guide |
| [Validation](docs/validation.md) | Test coverage, benchmark methodology, observed performance and verification limits |
| [Changelog](CHANGELOG.md) | Changes by release |

Contributions and reproducible bug reports are welcome. To run the independent Python and JavaScript test suites after installing from source:

```sh
python -m unittest discover -s tests -v
node --test tests/views.test.js
```

Release builds:

```sh
python -m pip install build
python -m build
python -m pip check
```

## Roadmap

- [x] Python AST and Tree-sitter file-level static analysis
- [x] Type-only dependency classification and cycle detection
- [x] Overview, File graph, Hierarchical, Matrix and Focus visualization
- [x] Installable alpha packages, environment diagnostics and local preferences
- [x] Scope-aware resolution and interactive symbol neighborhoods (development 0.2.0rc2)
- [x] Bounded dependency paths, impact analysis and recursion diagnostics
- [ ] Extended TypeScript configuration and monorepo support
- [ ] Architecture snapshots, comparison and rules
- [ ] Unused symbol candidates with explicit confidence levels

## Beta status and limitations

RepoAtlas is an architecture exploration aid, not a compiler or a proof of correctness. Dynamic dispatch and computed imports are not fully resolved; results are approximate. A structural cycle or high degree alone is not evidence of a bug. Source files, directory exclusions, supported configuration cases and the visualization cap are documented in the [user guide](docs/user-guide.md).

The project has been tested on Windows; GitHub Actions is configured for Windows and Ubuntu. See the [validation report](docs/validation.md) for the exact environment and test results.

## License

MIT — see [LICENSE](LICENSE).
