"""Resolve only against the scanned source index."""
import json
import posixpath as pp
import re

from ..files import _linked, read_source
from ..ir import Dependency, Diagnostic, Missing, Resolution

SUFFIXES = (".ts", ".tsx", ".d.ts", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs")
SUBSTITUTE = {".js": (".ts", ".tsx", ".d.ts"), ".jsx": (".tsx", ".ts"),
              ".mjs": (".mts", ".d.mts"), ".cjs": (".cts", ".d.cts")}
STRING = r'"(?:\\.|[^"\\])*"'


def config_options(path):
    raw = read_source(path).decode("utf-8-sig")
    raw = re.sub(STRING + r"|//[^\n]*|/\*[\s\S]*?\*/",
                 lambda m: m[0] if m[0].startswith('"') else " ", raw)
    raw = re.sub(STRING + r"|,(?=\s*[}\]])", lambda m: "" if m[0] == "," else m[0], raw)
    options = json.loads(raw).get("compilerOptions", {})
    base, paths = options.get("baseUrl"), options.get("paths", {})
    if not isinstance(base, (str, type(None))) or not isinstance(paths, dict):
        raise ValueError("Invalid baseUrl or paths")
    for key, values in paths.items():
        if key.count("*") > 1 or not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError("Invalid paths entry")
    return base, paths


def normalize_root(root):
    key = pp.normpath(root).replace("\\", "/")
    if key in (".", ""):
        return ""
    if key.startswith("./"):
        key = key[2:]
    return key


def file_candidates(base):
    if not base:
        return
    stem, ext = pp.splitext(base)
    if ext in SUFFIXES:
        yield base
        for suffix in SUBSTITUTE.get(ext, ()):
            yield stem + suffix
        return
    for suffix in SUFFIXES:
        yield base + suffix


def index_candidates(base):
    prefix = pp.join(base, "index") if base else "index"
    for suffix in SUFFIXES:
        yield prefix + suffix


def candidates(base):
    key = normalize_root(base)
    yield from file_candidates(key)
    yield from index_candidates(key)


class JSResolver:
    def __init__(self, files, diagnostics):
        self.files = files
        self.diagnostics = diagnostics
        self.configs = {}
        self.matches = {}
        self.packages = {}
        self.root = None

    def configure_root(self, root):
        self.root = root

    def config(self, directory):
        if self.root is None:
            return "", None, {}
        current = directory
        while current not in self.configs:
            path = self.root / current / "tsconfig.json"
            if path.is_file() and not _linked(path):
                try:
                    self.configs[current] = (current, *config_options(path))
                except (ValueError, OSError, AttributeError, RecursionError) as exc:
                    self.diagnostics.append(Diagnostic(pp.join(current, path.name), str(exc)))
                    self.configs[current] = (current, None, {})
                break
            if not current:
                self.configs[current] = ("", None, {})
                break
            current = pp.dirname(current)
        self.configs[directory] = self.configs[current]
        return self.configs[current]

    def lookup(self, root, seen=None):
        key = normalize_root(root)
        if key not in self.matches:
            found = tuple(p for p in file_candidates(key) if p in self.files)
            if not found:
                found = self.package_main(key, seen)
            if not found:
                found = tuple(p for p in index_candidates(key) if p in self.files)
            self.matches[key] = found
        return self.matches[key]

    def package_main(self, key, seen=None):
        if self.root is None:
            return ()
        token = key or "."
        if token in self.packages:
            return self.packages[token]
        seen = set() if seen is None else seen
        if token in seen or len(seen) >= 4:
            self.packages[token] = ()
            return ()
        seen.add(token)
        folder = self.root / key if key else self.root
        path = folder / "package.json"
        if not path.is_file() or _linked(path) or _linked(folder):
            self.packages[token] = ()
            return ()
        try:
            raw = read_source(path).decode("utf-8-sig")
            main = json.loads(raw).get("main")
        except (ValueError, OSError, AttributeError, RecursionError, json.JSONDecodeError):
            self.packages[token] = ()
            return ()
        if not isinstance(main, str) or not main.strip() or main.startswith(("/", "\\")) or ":" in main.split("/")[0]:
            self.packages[token] = ()
            return ()
        target = normalize_root(pp.join(key, main) if key else main)
        if target.startswith(".."):
            self.packages[token] = ()
            return ()
        found = self.lookup(target, seen)
        self.packages[token] = found
        return found

    def resolve(self, file):
        result = Resolution()
        directory = pp.dirname(file.path)
        folder, base, paths = self.config(directory)
        for ref in file.syntax.imports:
            spec = ref.module
            local = spec.startswith(("./", "../", "/")) or spec in (".", "..")
            roots = [pp.join(directory, spec)] if local else []
            if not local:
                prefix = pp.join(folder, base or "")
                for key in sorted(paths, key=lambda k: ("*" in k, -len(k.partition("*")[0]))):
                    left, wildcard, right = key.partition("*")
                    if key == spec or (wildcard and spec.startswith(left) and spec.endswith(right)
                                       and len(spec) >= len(left) + len(right)):
                        capture = spec[len(left):len(spec)-len(right)]
                        roots.extend(pp.join(prefix, v.replace("*", capture)) for v in paths[key])
                        local = True
                        break
                if base is not None:
                    roots.append(pp.join(prefix, spec))
            matches = list(dict.fromkeys(p for root in roots for p in self.lookup(root)))
            if matches:
                result.dependencies.append(Dependency(file.path, matches[0], ref, len(matches) > 1))
            else:
                result.missing.append(Missing(ref, spec, not local))
            if len(matches) > 1 or (local and not matches):
                message = "Ambiguous (first selected) " + ", ".join(matches) if matches else "Unresolved"
                self.diagnostics.append(Diagnostic(file.path, f"L{ref.line} {spec} — {message}", ref.line))
        return result
