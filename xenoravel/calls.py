"""Experimental symbol relationships over the version 1 lexical index."""
from collections import defaultdict, deque

from .graph import strongly_connected

CALLS = ("call", "new")
HERITAGE = ("inherits", "extends_type", "implements")


class Projection:
    """An induced graph with fixed relation and certainty filters."""

    def __init__(self, nodes, edges):
        self.nodes = nodes
        self.edges = list(edges)
        self._out = defaultdict(list)
        self._in = defaultdict(list)
        for edge in self.edges:
            self._out[edge["source"]].append(edge)
            self._in[edge["target"]].append(edge)

    def incoming(self, uid):
        return tuple(self._in.get(uid, ()))

    def outgoing(self, uid):
        return tuple(self._out.get(uid, ()))

    def walk(self, start, depth, reverse=False, *, stop=None, budget=None,
             alternatives=False, reasons=None):
        """Yield BFS paths as linked (vertex, incoming traversal edge, parent) records."""
        if start not in self.nodes:
            raise KeyError(start)
        if depth is not None and depth < 0:
            raise ValueError("Negative depth")
        if reasons is None:
            reasons = set()
        seen = {start}
        queue = deque([((start, None, None), 0)])
        adjacency, key = (self._in, "source") if reverse else (self._out, "target")
        while queue:
            record, distance = queue.popleft()
            uid = record[0]
            yield record
            if uid == stop:
                if alternatives:
                    continue
                return
            links = adjacency.get(uid, ())
            if distance == depth:
                if links:
                    reasons.add("depth")
                continue
            if budget is not None and not budget[0]:
                if links:
                    reasons.add("work")
                continue
            if alternatives:
                seen = set()
                parent = record
                while parent:
                    seen.add(parent[0])
                    parent = parent[2]
            for edge in links:
                if budget is not None:
                    if not budget[0]:
                        reasons.add("work")
                        break
                    budget[0] -= 1
                child = edge[key]
                if child not in seen:
                    seen.add(child)
                    queue.append(((child, edge, record), distance + 1))

    def _search(self, start, depth, reverse, stop=None):
        return {uid: parent[0] if parent else None
                for uid, _, parent in self.walk(start, depth, reverse, stop=stop)}

    def dependencies(self, start, depth=None, *, reverse=False):
        parents = self._search(start, depth, reverse)
        del parents[start]
        return list(parents)

    def shortest_path(self, start, end):
        parents = self._search(start, None, False, end)
        if end not in parents:
            return []
        path = []
        while end is not None:
            path.append(end)
            end = parents[end]
        return path[::-1]

    def components(self, *, cycles_only=False):
        pairs = ((e["source"], e["target"]) for e in self.edges)
        return strongly_connected(self.nodes, pairs, include_singletons=not cycles_only)

    def recursion(self):
        return dict(direct=sorted({e["source"] for e in self.edges if e["source"] == e["target"]}),
                    cycles=self.components(cycles_only=True))


class SymbolGraph:
    @classmethod
    def from_report(cls, report):
        return cls(report["symbol_index"], truncated=report["truncated"],
                   diagnostics=report["diagnostics"])

    def __init__(self, index, *, truncated=None, diagnostics=None):
        if index["version"] != 1:
            raise ValueError("Unsupported symbol index")
        self.coverage = dict(skipped=index["skipped"], truncated=truncated, diagnostics=diagnostics)
        self.nodes = {s["id"]: s for s in index["symbols"]}
        self.sites = []
        self._edges = {}
        self._children = defaultdict(list)
        # Scopes are emitted parent-first. Blocks and comprehensions inherit context.
        owners, contexts = {}, {}
        for scope in index["scopes"]:
            sid = scope["id"]
            owner = scope["owner"]
            if not owner and (not scope["parent"] or scope["kind"] == "function"):
                kind = "lambda" if scope["parent"] else "module"
                owner = sid
                self.nodes[sid] = dict(id=sid, file=scope["file"], scope=scope["parent"],
                                       name=kind, kind=kind, synthetic=True)
                if "position" in scope:
                    self.nodes[sid]["line"], self.nodes[sid]["column"] = scope["position"]
            owners[sid] = owner or owners[scope["parent"]]
            if scope["kind"] == "class":
                self.nodes[sid] = dict(id=sid, file=scope["file"], scope=sid,
                                       name="class_init", kind="class_init", synthetic=True)
                contexts[sid] = sid
            else:
                contexts[sid] = owner or contexts[scope["parent"]]

        for uid, symbol in self.nodes.items():
            parent = owners.get(symbol["scope"])
            self._children[parent].append(uid)
            if (symbol["kind"] in ("method", "constructor", "arrow")
                    and self.nodes[parent]["kind"] in ("class", "interface")):
                self._add(uid, parent, "member_of", "resolved", None)

        for ref in index["references"]:
            if ref["kind"] in HERITAGE and "subject" not in ref:
                raise ValueError("Rebuild the symbol index to identify heritage subjects")
            source = ref.get("subject", contexts[ref["scope"]])
            site = len(self.sites)
            self.sites.append(dict(ref, source=source))
            for target in ref["targets"]:
                kind = ref["kind"]
                if (kind == "call" and self.nodes[target]["kind"] == "class"
                        and ref["file"].lower().endswith((".py", ".pyi"))):
                    kind = "new"
                self._add(source, target, kind, ref["status"], site)
        self.edges = list(self._edges.values())

    def _add(self, source, target, kind, status, site):
        key = source, target, kind, status
        if key not in self._edges:
            cross = self.nodes[source]["file"] != self.nodes[target]["file"]
            self._edges[key] = dict(source=source, target=target, kind=kind, status=status,
                                    cross_file=cross, sites=[], count=0)
        if site is not None:
            edge = self._edges[key]
            edge["sites"].append(site)
            edge["count"] += 1

    def project(self, kinds=CALLS, *, expanded=False, file=None, class_id=None):
        nodes = self.nodes
        if class_id is not None:
            if nodes[class_id]["kind"] != "class":
                raise ValueError("Expected a class")
            ids = [class_id]
            for uid in ids:
                ids.extend(self._children.get(uid, ()))
            nodes = {uid: nodes[uid] for uid in ids}
        if file is not None:
            nodes = {uid: s for uid, s in nodes.items() if s["file"] == file}
        return Projection(nodes, (e for e in self.edges
                                  if (expanded or e["status"] == "resolved")
                                  and (kinds is None or e["kind"] in kinds)
                                  and e["source"] in nodes and e["target"] in nodes))

    def metrics(self, *, expanded=False):
        view = self.project(expanded=expanded)
        result = {}
        for uid in self.nodes:
            result[uid] = dict(fan_in=len(view.incoming(uid)), fan_out=len(view.outgoing(uid)),
                               callers=len({e["source"] for e in view.incoming(uid)}),
                               targets=len({e["target"] for e in view.outgoing(uid)}),
                               calls=0, ambiguous=0, unresolved=0, unresolved_calls=0)
        for site in self.sites:
            row = result[site["source"]]
            missing = site["status"] == "unresolved"
            row["unresolved"] += missing
            if site["kind"] in CALLS:
                row["calls"] += 1
                row["ambiguous"] += site["status"] == "candidate"
                row["unresolved_calls"] += missing
        return result

    def call_stats(self):
        counts = dict(resolved=0, candidate=0, unresolved=0, calls=0)
        for site in self.sites:
            if site["kind"] in CALLS:
                counts["calls"] += 1
                counts[site["status"]] += 1
        counts["skipped"] = len(self.coverage["skipped"])
        counts["truncated"] = self.coverage["truncated"]
        return counts

    def to_dict(self):
        unresolved = [i for i, s in enumerate(self.sites)
                      if s["kind"] in CALLS and s["status"] == "unresolved"]
        return dict(version=1, coverage=self.coverage, nodes=list(self.nodes.values()),
                    edges=self.edges, sites=self.sites, unresolved_calls=unresolved,
                    metrics=self.metrics(), resolved=self.project().recursion(),
                    expanded=self.project(expanded=True).recursion(),
                    call_stats=self.call_stats())


def analyze_calls(root, max_files=3000):
    from .analyzer import analyze_symbols
    return SymbolGraph.from_report(analyze_symbols(root, max_files))
