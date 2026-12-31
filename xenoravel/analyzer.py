"""Public facade and composition of built-in language analyzers."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from . import files
from .files import IGNORED, MAX_BYTES, classify_file
from .graph import build_graph, strongly_connected
from .ir import Diagnostic, SourceFile
from .languages import Analyzer, registry
from .languages.javascript import JAVASCRIPT, TYPESCRIPT
from .languages.jsresolve import JSResolver
from .languages.python import PYTHON, PythonVisitor
from .metrics import architecture_summary
from .report import make_report

BUILTINS = (PYTHON, JAVASCRIPT, TYPESCRIPT)
LANGUAGES = {suffix: engine.language for suffix, engine in registry(BUILTINS).items()}


def discover(root: Path):
    yield from files.discover(root, LANGUAGES)


def analyze(root: str | Path, max_files: int = 3000) -> dict:
    return run_analysis(root, max_files, BUILTINS)


def analyze_symbols(root: str | Path, max_files: int = 3000) -> dict:
    """Return the standard report plus the experimental symbol_index section."""
    return run_analysis(root, max_files, BUILTINS, symbols=True)


def run_analysis(root: str | Path, max_files: int, analyzers: tuple[Analyzer, ...], *, symbols=False, fingerprints=None) -> dict:
    if isinstance(root, str) and not root.strip():
        raise ValueError("A repository directory is required")
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose a directory, not a file")
    if not 1 <= max_files <= 20000:
        raise ValueError("max_files must be between 1 and 20000")
    engines = registry(analyzers)
    if symbols:
        from .symbols import Index
        index = Index()
    sources = {}
    factories = {}
    diagnostics = []
    truncated = False
    for count, path in enumerate(files.discover(root, engines)):
        if count >= max_files:
            truncated = True
            break
        ident = path.relative_to(root).as_posix()
        engine = engines[path.suffix.lower()]
        factories[ident] = engine.resolver
        file = SourceFile(ident, engine.language, engine.module(ident))
        sources[ident] = file
        try:
            raw = files.read_source(path)
            if fingerprints is not None:
                fingerprints[ident] = sha256(raw).digest()
            source = engine.decode(raw)
            del raw
            file.lines = len(source.splitlines())
            if symbols and engine in BUILTINS:
                file.syntax = engine.parse(source, ident, keep_tree=True)
                tree, file.syntax.tree = file.syntax.tree, None
                if tree is not None and not file.syntax.issues:
                    index.add(file, tree)
                del tree
            else:
                file.syntax = engine.parse(source, ident)
            if file.syntax.issues:
                file.error = file.syntax.issues[0]
                diagnostics.extend(Diagnostic(ident, issue) for issue in file.syntax.issues)
        except (OSError, UnicodeError, SyntaxError, ValueError, RecursionError) as exc:
            file.error = str(exc)
            diagnostics.append(Diagnostic(ident, file.error, getattr(exc, "lineno", None)))

    # JS and TS share the same resolver and can reference each other.
    resolvers = {factory: factory(sources, diagnostics) for factory in dict.fromkeys(factories.values())}
    for resolver in resolvers.values():
        if hasattr(resolver, "configure_root"):
            resolver.configure_root(root)
        if isinstance(resolver, JSResolver):
            resolver.fingerprints = fingerprints
    resolved = {path: resolvers[factories[path]].resolve(file) for path, file in sources.items()}
    graph = build_graph(sources, (dep for result in resolved.values() for dep in result.dependencies))
    if truncated:
        diagnostics.append(Diagnostic("", f"Stopped at the {max_files} file limit; results are incomplete."))
    report = make_report(root, sources, resolved, graph, diagnostics, truncated)
    if symbols:
        report["symbol_index"] = index.finish(sources, resolved)
    return report
