import os
import re
import subprocess
import stat
from pathlib import Path


IGNORED = {".deps", ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", "dist", "build", "coverage", ".next", ".nuxt", ".idea", ".vscode", "vendor", "site-packages"}
MAX_BYTES = 1024 * 1024
TEST_DIRECTORIES = {"test", "tests", "__tests__", "spec", "specs", "testing"}
TEST_FILE = re.compile(r"(^test_.+\.pyi?$)|(.+_test\.pyi?$)|(.+\.(test|spec)\.(js|jsx|mjs|cjs|ts|tsx|mts|cts)$)|(^conftest\.py$)", re.I)
CONFIG_FILE = re.compile(r"(.+\.config\.(js|jsx|mjs|cjs|ts|tsx|mts|cts)$)|(^\..+rc\.(js|cjs|mjs|ts)$)|(^(config|settings|conf)\.py$)", re.I)


def _linked(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return True
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _candidate(root: Path, relative: str, suffixes) -> Path | None:
    path = root / relative
    try:
        parts = path.relative_to(root).parts
        if not parts or any(p in IGNORED or p == ".." for p in parts):
            return None
        current = root
        for part in parts:
            current /= part
            if _linked(current):
                return None
        if path.suffix.lower() in suffixes and path.is_file():
            return path
    except (OSError, ValueError):
        pass
    return None


def discover(root: Path, suffixes):
    """Use Git's ignore semantics when available; otherwise walk safely."""
    try:
        result = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "."], capture_output=True, timeout=15, check=True)
        for relative in sorted(set(result.stdout.decode("utf-8", errors="surrogateescape").split("\0"))):
            if relative and (path := _candidate(root, relative, suffixes)):
                yield path
        return
    except (OSError, subprocess.SubprocessError):
        pass
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED and not _linked(Path(folder) / d))
        for name in sorted(files):
            path = Path(folder) / name
            if path.suffix.lower() in suffixes and not _linked(path) and path.is_file():
                yield path


def classify_file(ident):
    """Return visualization roles. Analysis still keeps every discovered file."""
    parts = ident.replace("\\", "/").split("/")
    name = parts[-1]
    is_test = any(part.lower() in TEST_DIRECTORIES for part in parts[:-1]) or bool(TEST_FILE.fullmatch(name))
    is_config = bool(CONFIG_FILE.fullmatch(name))
    return is_test, is_config


def read_source(path: Path) -> bytes:
    with path.open("rb") as file:
        size = os.fstat(file.fileno()).st_size
        if size > MAX_BYTES:
            raise ValueError("File exceeds the 1 MiB analysis limit")
        raw = file.read(min(size + 1, MAX_BYTES + 1))
        if len(raw) > size:
            raw += file.read(MAX_BYTES + 1 - len(raw))
    if len(raw) > MAX_BYTES:
        raise ValueError("File exceeds the 1 MiB analysis limit")
    return raw
