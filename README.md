<p align="center">
  <img src="https://raw.githubusercontent.com/arthurxenon/Xenoravel/main/docs/assets/banner.svg" alt="Xenoravel — unravel the architecture of your code" width="100%">
</p>

<p align="center">
  <a href="https://pypi.org/project/xenoravel/"><img src="https://img.shields.io/pypi/v/xenoravel?style=flat-square&color=9be0c3" alt="PyPI version"></a>
  <a href="https://github.com/arthurxenon/Xenoravel/actions/workflows/ci.yml"><img src="https://github.com/arthurxenon/Xenoravel/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-81b7f4?style=flat-square" alt="Python 3.10 or later">
  <a href="https://github.com/arthurxenon/Xenoravel/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-9be0c3?style=flat-square" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#installation">Installation</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#explore-your-architecture">Features</a> ·
  <a href="https://github.com/arthurxenon/Xenoravel/blob/main/docs/user-guide.md">User guide</a> ·
  <a href="https://github.com/arthurxenon/Xenoravel/blob/main/docs/impact.md">Architecture impact</a> ·
  <a href="https://github.com/arthurxenon/Xenoravel/blob/main/docs/interactive-symbols.md">Interactive Symbol Graph</a> ·
  <a href="https://github.com/arthurxenon/Xenoravel/blob/main/docs/symbols.md">Experimental symbol resolution</a> ·
  <a href="https://github.com/arthurxenon/Xenoravel/blob/main/docs/architecture.md">Architecture</a> ·
  <a href="https://github.com/arthurxenon/Xenoravel/releases">Downloads</a>
</p>

## A map of your codebase

Xenoravel is a local repository architecture explorer that turns source files into navigable dependency graphs. Start with a high-level map of the repository, drill down into individual files, and inspect imports, symbols, coupling and circular dependencies without running the code being analyzed.

It is built for understanding unfamiliar repositories, reviewing AI-generated code and exploring the structure of growing projects. No accounts, API keys, cloud processing or telemetry are required to use the application.

**Formerly RepoAtlas.** Xenoravel is the new name of this project. Earlier releases remain available under their original name; the unrelated PyPI package `repoatlas` is not this project.

## Installation

Requires **Python 3.10+**. The distribution, CLI and Python import are all named `xenoravel`. Do not install the unrelated PyPI package named `repoatlas`.

### Install from PyPI

Install [Xenoravel on PyPI](https://pypi.org/project/xenoravel/) in your Python environment, then launch it from the repository you want to explore:

```sh
python -m pip install xenoravel
xenoravel serve .
```

Use `xenoravel --version` to check the installed version and `xenoravel doctor` to check your environment. Prefer a virtual environment for installation. Alternatively, install from a GitHub Releases wheel or from a local checkout.

### Install a wheel from GitHub Releases

Download `xenoravel-0.2.1-py3-none-any.whl` from [GitHub Releases](https://github.com/arthurxenon/Xenoravel/releases), then:

```sh
python -m pip install --upgrade xenoravel-0.2.1-py3-none-any.whl
xenoravel --version
```

The matching source distribution is `xenoravel-0.2.1.tar.gz`.

### Install from a local checkout

```sh
git clone https://github.com/arthurxenon/Xenoravel.git
cd Xenoravel
python -m venv .venv
```

Linux / macOS:

```sh
. .venv/bin/activate
python -m pip install .
xenoravel doctor
xenoravel serve .
```

Windows PowerShell:

```powershell
.\.venv\Scripts\python -m pip install .
.\.venv\Scripts\xenoravel doctor
.\.venv\Scripts\xenoravel serve .
```

To install a locally built wheel from `dist/`:

```sh
python -m pip install --upgrade dist/xenoravel-0.2.1-py3-none-any.whl
xenoravel --version
```

The local source distribution is `dist/xenoravel-0.2.1.tar.gz`. After running `xenoravel serve .`, the browser opens `http://127.0.0.1:8765`. Use Ctrl+C to stop the server.

<p align="center">
  <img src="https://raw.githubusercontent.com/arthurxenon/Xenoravel/main/docs/assets/xenoravel-demo.gif" alt="Xenoravel demonstration: directory overview, file dependencies, symbol graph, upstream impact analysis, and exact source locations" width="100%">
  <br><sub>Xenoravel exploring its own source code. The animation shows a real scan, including potential impact chains and related tests. Intentionally invalid test fixtures are included in the repository.</sub>
</p>

## Quick start

Git is optional for analysis. Install in a virtual environment so the CLI and native language grammars use the same interpreter. To migrate from a GitHub-installed RepoAtlas release, uninstall `repoatlas-local` first or create a fresh environment.

On Windows, pass a quoted directory path, for example `xenoravel serve ".\example"`. If the port is occupied, use `--port 0` to pick a free port.

### Explore a repository

After installation, run `xenoravel serve .`. Select a file or symbol and choose **Impact Analysis ·
Dependency Path**. Inspect upstream callers, follow downstream imports, or
export chains with source locations. See [limits and Python API](https://github.com/arthurxenon/Xenoravel/blob/main/docs/impact.md).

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

Export the index with `xenoravel symbols . -o symbols.json`
or the call graph with `xenoravel calls . -o calls.json`.

![Upstream impact analysis with a resolved transitive call chain](https://raw.githubusercontent.com/arthurxenon/Xenoravel/main/docs/assets/impact-rc.png)


### CLI and Python API

Generate a machine-readable architecture report without the UI:

```sh
xenoravel scan /path/to/project -o report.json
xenoravel scan . --max-files 500
xenoravel --help
```

Use the public Python API in your own tooling:

```python
from xenoravel.analyzer import analyze

report = analyze("./my-project")
print(report["stats"])
print(report["cycles"])
```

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

![Overview with directory groups and aggregated dependency links](https://raw.githubusercontent.com/arthurxenon/Xenoravel/main/docs/assets/overview.png)

</details>

<details>
<summary><strong>File graph — dependencies and inspector</strong></summary>

![File graph highlighting incoming and outgoing links for a selected module](https://raw.githubusercontent.com/arthurxenon/Xenoravel/main/docs/assets/file-graph.png)

</details>

<details>
<summary><strong>Hierarchical — dependency layers</strong></summary>

![Hierarchical view arranging importers above their dependencies](https://raw.githubusercontent.com/arthurxenon/Xenoravel/main/docs/assets/hierarchical.png)

</details>

<details>
<summary><strong>Matrix — directed dependency matrix</strong></summary>

![Matrix of directed imports with color-coded cells](https://raw.githubusercontent.com/arthurxenon/Xenoravel/main/docs/assets/matrix.png)

</details>

### Analysis at a glance

- **Static parsing:** Python AST and Tree-sitter for JavaScript, JSX, TypeScript and TSX, with a lexical fallback when native grammars are unavailable.
- **Dependency resolution:** relative imports, common Python layouts, JavaScript index modules and supported TypeScript `baseUrl` / `paths` aliases.
- **Cycle analysis:** strongly connected components in both the full graph and the graph of potential runtime dependencies. Type-only cycles are differentiated from potential runtime cycles.
- **File inspector:** declarations, import locations, unresolved references, incoming and outgoing links, approximate Python complexity and legacy best-effort Python call heuristics.
- **Symbol graph (experimental):** explore statically resolved calls, construction, and other symbol relationships in Python, JavaScript and TypeScript; inspect candidates, unresolved calls, and source locations. Use [impact analysis](https://github.com/arthurxenon/Xenoravel/blob/main/docs/impact.md) to trace potential callers and dependency paths.
- **Filtering:** language, directory, tests, configuration files, type-only imports and cycles. Complete JSON reports remain intact when the visualization is filtered.
- **Local workflow:** browser-based UI, CLI, Python API, saved local preferences and a diagnostic command for the installation environment.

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
| Legacy file-report call heuristics (`scan` / `analyze()`) | Best-effort | Not available |
| Experimental symbol-level call resolution and graph | Best-effort (AST) | Best-effort (Tree-sitter required) |
| CommonJS `require`, `module.exports` and `exports.name` | Not applicable | File edges and supported symbol bindings |

The experimental [symbol index](https://github.com/arthurxenon/Xenoravel/blob/main/docs/symbols.md) and [call graph](https://github.com/arthurxenon/Xenoravel/blob/main/docs/call-graph.md), available through the Symbol Graph UI and the `symbols` and `calls` commands, support common lexical and cross-file calls in all three languages. After the symbol index is built, the UI, `/api/calls` and `xenoravel calls` report resolved, candidate and unresolved call sites from that index. Candidate sites are not counted as resolved. The ordinary file report stays at schema version 1 and its `stats.resolved_calls` field still uses the legacy Python heuristics. JS/TS files parsed with the lexical fallback are skipped by the symbol index. No compiler type inference or runtime dispatch is simulated.

## Local-first by design

Xenoravel reads source text rather than executing programs or importing their modules. Its HTTP server binds to IPv4 loopback only and uses a local session token with host/origin validation. The tool is designed for local use, not exposure as a public server. Reports contain absolute repository paths, and the browser can store recent paths and preferences locally — inspect exported data before sharing it.

## Documentation and development

| Document | Contents |
| --- | --- |
| [User guide](https://github.com/arthurxenon/Xenoravel/blob/main/docs/user-guide.md) | Installation, all views, filters, report schema, configuration and limitations |
| [Architecture](https://github.com/arthurxenon/Xenoravel/blob/main/docs/architecture.md) | Internal modules, intermediate representation, analysis pipeline and extension guide |
| [Validation](https://github.com/arthurxenon/Xenoravel/blob/main/docs/validation.md) | Test coverage, benchmark methodology, observed performance and verification limits |
| [Changelog](https://github.com/arthurxenon/Xenoravel/blob/main/CHANGELOG.md) | Changes by release |
| [Contributing](https://github.com/arthurxenon/Xenoravel/blob/main/CONTRIBUTING.md) | Development setup, tests and pull request notes |

Contributions and reproducible bug reports are welcome. To run the independent Python and JavaScript test suites after installing from source:

```sh
python -m unittest discover -s tests -v
node --test tests/views.test.js
```

Release builds:

```sh
python -m pip install build
python -m build
python tools/check_dist.py
python -m pip check
```

## Roadmap

- [x] Python AST and Tree-sitter file-level static analysis
- [x] Type-only dependency classification and cycle detection
- [x] Overview, File graph, Hierarchical, Matrix and Focus visualization
- [x] Installable packages, environment diagnostics and local preferences
- [x] Scope-aware resolution and interactive symbol neighborhoods (0.2.0)
- [x] Bounded dependency paths, impact analysis and recursion diagnostics
- [ ] Extended TypeScript configuration and monorepo support
- [ ] Architecture snapshots, comparison and rules
- [ ] Unused symbol candidates with explicit confidence levels

## Static analysis limitations

Xenoravel is an architecture exploration aid, not a compiler or a proof of correctness. Dynamic dispatch and computed imports are not fully resolved; results are approximate. A structural cycle or high degree alone is not evidence of a bug. Source files, directory exclusions, supported configuration cases and the visualization cap are documented in the [user guide](https://github.com/arthurxenon/Xenoravel/blob/main/docs/user-guide.md).

Python absolute self-imports can select the wrong target when a package attribute shares a name with a submodule. See the [example and review guidance](https://github.com/arthurxenon/Xenoravel/blob/main/docs/symbols.md#absolute-self-imports).

RC.2 passed GitHub Actions on Windows and Ubuntu with Python 3.10 and 3.14. See the [validation report](https://github.com/arthurxenon/Xenoravel/blob/main/docs/validation.md) for the exact environment and test results.

## License

MIT — see [LICENSE](https://github.com/arthurxenon/Xenoravel/blob/main/LICENSE).
