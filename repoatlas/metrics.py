"""Repository statistics and architecture notes."""
from collections import Counter

from .graph import Graph
from .ir import Resolution, SourceFile


def statistics(files: dict[str, SourceFile], resolved: dict[str, Resolution], graph: Graph):
    return {
        "files": len(files),
        "lines": sum(file.lines for file in files.values()),
        "dependencies": len(graph.edges),
        "type_dependencies": sum(edge.type_only for edge in graph.edges.values()),
        "cycles": len(graph.cycles),
        "runtime_cycles": len(graph.runtime_cycles),
        "type_cycles": graph.kinds.count("type"),
        "symbols": sum(len(file.syntax.symbols) for file in files.values()),
        "resolved_calls": sum(
            call in resolved[path].targets
            for path, file in files.items() for call in file.syntax.calls
        ),
        "languages": dict(Counter(file.language for file in files.values())),
    }


def architecture_summary(nodes, cycle_groups):
    """Descriptive architecture notes. Counts are not quality scores."""
    incoming = sorted((node for node in nodes if node["in_degree"] > 0), key=lambda node: (-node["in_degree"], node["id"]))[:5]
    outgoing = sorted((node for node in nodes if node["out_degree"] > 0), key=lambda node: (-node["out_degree"], node["id"]))[:5]
    isolated = [node["id"] for node in nodes if node["in_degree"] == 0 and node["out_degree"] == 0]
    return {
        "top_incoming": [{"id": node["id"], "in_degree": node["in_degree"]} for node in incoming],
        "top_outgoing": [{"id": node["id"], "out_degree": node["out_degree"]} for node in outgoing],
        "isolated": isolated,
        "cycle_groups": cycle_groups,
        "explanations": {
            "top_incoming": "Files imported by the largest number of other analyzed files. The count describes coupling; it is not a quality score.",
            "top_outgoing": "Files that import the largest number of other analyzed files. The count describes fan-out; it is not a quality score.",
            "cycles": "Each group is a strongly connected component in the static import graph. A cycle is a structural observation, not proof of a runtime error. Type-dependent groups lose all cycles when type-only edges are removed. A runtime group contains at least one potential runtime cycle, possibly involving only a subset of files.",
            "isolated": "Files with no detected internal imports and no analyzed files that import them. They may still use external packages or serve as entry points.",
        },
    }
