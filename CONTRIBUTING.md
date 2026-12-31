# Contributing to RepoTrellis

RepoTrellis (formerly RepoAtlas) is a local static architecture explorer. Thank you for helping improve first-run clarity, analysis accuracy and documentation.

## Development setup

```sh
git clone https://github.com/arthurxenon/RepoTrellis.git
cd RepoTrellis
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
repotrellis doctor
```

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1`.

The package is not published to PyPI. Use a checkout or a locally built wheel.

## Tests

```sh
python -m unittest discover -s tests -v
node --test tests/views.test.js
python -S -m unittest discover -s tests -p test_stability.py -v
```

The stability module also covers the lexical JavaScript fallback. After installing Tree-sitter, `repotrellis doctor` should report js, jsx, ts and tsx as OK.

Do not execute fixture or user repositories as part of analysis. Tests must keep schema 1, the CLI and the local HTTP API compatible unless a change is explicitly additive and documented.

## Pull requests

- Keep changes focused. Prefer correctness over new features.
- Add regression tests for bug fixes, including negative cases for static resolution.
- Update CHANGELOG.md and the relevant docs when behavior or limitations change.
- Do not bump the version to a final `0.2.1` in a development pull request unless a maintainer asks for a release commit.

## Reporting issues

Use the GitHub issue templates. Include the RepoTrellis version, operating system, parser status from `repotrellis doctor`, and a small repository or fixture that reproduces the problem. Do not attach secrets or private source unless you intend to share it.
