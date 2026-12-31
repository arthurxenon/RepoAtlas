"""Read-only environment checks."""
import subprocess
import sys
from importlib.metadata import version, PackageNotFoundError

from .languages.trees import parse_tree


def doctor():
    ok = sys.version_info >= (3, 10)
    print("Python", sys.version.split()[0], sys.executable, "OK" if ok else "requires 3.10+")
    try:
        print(subprocess.check_output(["git", "--version"], timeout=5, text=True).strip())
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Git unavailable ({exc}). Directory walk ignores .gitignore. Add Git to PATH.")
        ok = False
    for package in ("tree-sitter", "tree-sitter-javascript", "tree-sitter-typescript"):
        try:
            print(package, version(package))
        except PackageNotFoundError:
            print(package, "missing package metadata")
            ok = False
    for ext, sample in (("js", "function f() {}"), ("jsx", "const f = () => <div/>"),
                        ("ts", "function f(): void {}"), ("tsx", "const f = (): JSX.Element => <div/>")):
        try:
            syntax = parse_tree(sample, "check." + ext)
            if syntax.issues or not syntax.symbols:
                raise ValueError(syntax.issues or "missing declaration")
            print(ext, "OK")
        except (ImportError, OSError, AttributeError, ValueError, TypeError, RuntimeError) as exc:
            print(ext, "FAILED", exc)
            ok = False
    if not ok:
        print("For parser issues run python -m pip install --upgrade . in the source directory using this environment.")
    return int(not ok)
