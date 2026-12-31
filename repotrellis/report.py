"""Schema 1 serialization. Internal records never escape through the API."""
import posixpath
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .files import classify_file
from .graph import Graph
from .ir import Diagnostic, Resolution, SourceFile
from .metrics import architecture_summary, statistics


def _node(file: SourceFile, result: Resolution, graph: Graph):
    path = file.path
    vertex = graph.vertices[path]
    is_test, is_config = classify_file(path)
    calls = []
    for call in file.syntax.calls:
        target = result.targets.get(call)
        calls.append({
            "caller": call.caller, "name": call.name, "line": call.line,
            "target": {"file": target.file, "symbol": target.symbol} if target else None,
        })
    targets = {id(dep.ref): dep.target for dep in result.dependencies}
    return {
        "parser": file.syntax.parser or ("ast" if file.language == "Python" else None),
        "imports": [dict(asdict(ref), target=targets.get(id(ref))) for ref in file.syntax.imports],
        "id": path, "name": posixpath.basename(path), "language": file.language,
        "lines": file.lines,
        "symbols": [
            asdict(s)
            for s in file.syntax.symbols
        ],
        "calls": calls,
        "external": sorted({m.spelling for m in result.missing if m.external and m.spelling}),
        "unresolved": sorted({m.spelling for m in result.missing if not m.external}),
        "parse_error": file.error,
        "in_degree": vertex.incoming, "out_degree": vertex.outgoing,
        "cycle": vertex.cycle,
        "cycle_kind": graph.kinds[vertex.cycle - 1] if vertex.cycle else None,
        "runtime_cycle": vertex.runtime_cycle,
        "is_test": is_test, "is_config": is_config,
        "directory": posixpath.dirname(path) or ".",
    }


def make_report(root: Path, files: dict[str, SourceFile], resolved: dict[str, Resolution],
                graph: Graph, diagnostics: list[Diagnostic], truncated: bool) -> dict:
    nodes = [_node(files[path], resolved[path], graph) for path in sorted(files)]
    if any(n["parser"] == "lexical" for n in nodes):
        reasons = sorted({f.syntax.fallback for f in files.values() if f.syntax.fallback})
        diagnostics.append(Diagnostic("", "Tree-sitter unavailable. " + " / ".join(reasons) +
            ". Lexical scan is approximate and lacks syntax validation and ranges. "
            "Run repotrellis doctor, then python -m pip install --upgrade . from the source directory."))
    groups = [{"files": group, "kind": kind} for group, kind in zip(graph.cycles, graph.kinds)]
    edges = [
        {"source": source, "target": target, "kinds": sorted(edge.kinds),
         "type_kinds": sorted(kind + " type" for kind in edge.typed),
         "lines": sorted(edge.lines), "mixed": edge.mixed or bool(edge.typed and not edge.type_only), "count": edge.count, "type_only": edge.type_only}
        for (source, target), edge in sorted(graph.edges.items())
    ]
    return {
        "schema_version": 1, "version": __version__, "root": str(root), "name": root.name,
        "nodes": nodes, "edges": edges, "cycles": graph.cycles,
        "runtime_cycles": graph.runtime_cycles, "cycle_groups": groups,
        "summary": architecture_summary(nodes, groups),
        "diagnostics": [{"path": d.path, "message": d.message} for d in diagnostics],
        "truncated": truncated, "stats": statistics(files, resolved, graph),
    }
