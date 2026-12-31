"""File graphs over resolved dependencies only."""
from collections.abc import Iterable
from dataclasses import dataclass, field

from .ir import Dependency


@dataclass(slots=True)
class Edge:
    kinds: set[str] = field(default_factory=set)
    typed: set[str] = field(default_factory=set)
    lines: set[int] = field(default_factory=set)
    count: int = 0
    type_only: bool = True
    mixed: bool = False


@dataclass(slots=True)
class Vertex:
    incoming: int = 0
    outgoing: int = 0
    cycle: int | None = None
    runtime_cycle: int | None = None


@dataclass(slots=True)
class Graph:
    vertices: dict[str, Vertex]
    edges: dict[tuple[str, str], Edge]
    cycles: list[list[str]]
    runtime_cycles: list[list[str]]
    kinds: list[str]


def strongly_connected(nodes, edges, *, include_singletons=False):
    """Iterative Kosaraju, including self-loops, without recursion limits."""
    outgoing = {node: [] for node in nodes}
    incoming = {node: [] for node in outgoing}
    for source, target in edges:
        outgoing[source].append(target)
        incoming[target].append(source)
    seen, order = set(), []
    for root in sorted(outgoing):
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(outgoing[root]))]
        while stack:
            node, neighbors = stack[-1]
            child = next(neighbors, None)
            if child is None:
                order.append(node)
                stack.pop()
            elif child not in seen:
                seen.add(child)
                stack.append((child, iter(outgoing[child])))
    seen.clear()
    cycles = []
    for root in reversed(order):
        if root in seen:
            continue
        component, stack = [], [root]
        seen.add(root)
        while stack:
            node = stack.pop()
            component.append(node)
            for child in incoming[node]:
                if child not in seen:
                    seen.add(child)
                    stack.append(child)
        if include_singletons or len(component) > 1 or root in outgoing[root]:
            cycles.append(sorted(component))
    return sorted(cycles, key=lambda c: (-len(c), c))


def build_graph(paths: Iterable[str], dependencies: Iterable[Dependency]) -> Graph:
    vertices = {path: Vertex() for path in paths}
    edges = {}
    for dependency in dependencies:
        source, target, ref = dependency.source, dependency.target, dependency.ref
        if source == target:
            continue
        pair = source, target
        if pair not in edges:
            edges[pair] = Edge()
            vertices[source].outgoing += 1
            vertices[target].incoming += 1
        edge = edges[pair]
        edge.count += 1
        edge.mixed |= ref.mixed
        edge.kinds.add(ref.kind)
        edge.lines.add(ref.line)
        if ref.type_only:
            edge.typed.add(ref.kind)
        else:
            edge.type_only = False

    cycles = strongly_connected(vertices, edges)
    runtime = strongly_connected(vertices, (pair for pair, edge in edges.items() if not edge.type_only))
    for number, group in enumerate(runtime, 1):
        for path in group:
            vertices[path].runtime_cycle = number

    # Removing edges can split a component but cannot merge separate ones.
    kinds = []
    for number, group in enumerate(cycles, 1):
        for path in group:
            vertices[path].cycle = number
        kinds.append("runtime" if any(vertices[p].runtime_cycle for p in group) else "type")
    return Graph(vertices, edges, cycles, runtime, kinds)
