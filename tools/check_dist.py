"""Smoke-test the built wheel outside the checkout in a clean environment."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def check():
    sys.path.insert(0, str(ROOT))
    from repotrellis import __version__
    stem = ROOT / "dist" / ("repotrellis-" + __version__)
    wheel = Path(str(stem) + "-py3-none-any.whl")
    expected = {p.relative_to(ROOT).as_posix() for p in (ROOT / "repotrellis").rglob("*")
                if p.suffix in {".py", ".html", ".css", ".js"}}
    with zipfile.ZipFile(wheel) as binary, tarfile.open(str(stem) + ".tar.gz") as source:
        assert binary.testzip() is None
        for name in expected:
            data = (ROOT / name).read_bytes()
            assert binary.read(name) == data, name
            assert source.extractfile(stem.name + "/" + name).read() == data, name
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        venv.create(work / "env", with_pip=True)
        scripts = work / "env" / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        cli = scripts / ("repotrellis.exe" if os.name == "nt" else "repotrellis")

        def run(*args):
            subprocess.run(args, cwd=work, check=True, env={k: v for k, v in os.environ.items()
                                                         if k != "PYTHONPATH"})

        run(python, "-I", "-m", "pip", "install", wheel)
        run(python, "-I", "-m", "pip", "check")
        run(cli, "doctor")
        run(cli, "scan", ROOT / "tests/fixtures/plain", "-o", "scan.json")
        report = json.loads((work / "scan.json").read_text(encoding="utf8"))
        assert report["version"] == __version__ and report["edges"]
        run(python, "-I", "-c", "from importlib.resources import files; "
            "assert all(files('repotrellis').joinpath(p).read_bytes() for p in " +
            repr(sorted(n.split("/", 1)[1] for n in expected if "/web/" in n)) + ")")
        run(python, "-I", "-m", "unittest", "discover", "-s", ROOT / "tests")
        print("Verified", wheel.name, "and sdist")


if __name__ == "__main__":
    check()
