# Contributing to Xenoravel

Xenoravel (formerly RepoAtlas) is a local static architecture explorer. Thank you for helping improve first-run clarity, analysis accuracy and documentation.

## Development setup

```sh
git clone https://github.com/arthurxenon/Xenoravel.git
cd Xenoravel
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
xenoravel doctor
```

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1`.

For normal use, install `xenoravel` from [PyPI](https://pypi.org/project/xenoravel/). For development, use the editable checkout above. Do not install the unrelated PyPI package named `repoatlas`.

## Tests

```sh
python -m unittest discover -s tests -v
node --test tests/views.test.js
python -S -m unittest discover -s tests -p test_stability.py -v
```

The stability module also covers the lexical JavaScript fallback. After installing Tree-sitter, `xenoravel doctor` should report js, jsx, ts and tsx as OK.

Do not execute fixture or user repositories as part of analysis. Tests must keep schema 1, the CLI and the local HTTP API compatible unless a change is explicitly additive and documented.

## Pull requests

- Keep changes focused. Prefer correctness over new features.
- Add regression tests for bug fixes, including negative cases for static resolution.
- Update CHANGELOG.md and the relevant docs when behavior or limitations change.
- Do not bump the version to a final `0.2.1` in a development pull request unless a maintainer asks for a release commit.

## Reporting issues

Use the GitHub issue templates. Include the Xenoravel version, operating system, parser status from `xenoravel doctor`, and a small repository or fixture that reproduces the problem. Do not attach secrets or private source unless you intend to share it.
