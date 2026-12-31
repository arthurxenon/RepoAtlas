"""Bounded queries over reusable file and symbol projections."""
from collections import defaultdict
from heapq import nlargest

from .calls import Projection, SymbolGraph


class Architecture:
    @classmethod
    def from_report(cls, report):
        """Create a reusable analysis from analyze_symbols() output."""
        return cls(report, SymbolGraph.from_report(report))

    def __init__(self, report, graph):
        self.files = {n["id"]: n for n in report["nodes"]}
        self.graph = graph
        imports = Projection(self.files, (
            dict(e, kind="/".join(e["kinds"]), status="resolved", sites=e["lines"],
                 dependency="type-only" if e["type_only"] else "mixed" if e["mixed"] else "potential-runtime")
            for e in report["edges"]))
        self.runtime = Projection(self.files, (e for e in imports.edges if not e["type_only"]))
        self.views = {"file": imports, "calls": graph.project(expanded=True),
                      "references": graph.project(None, expanded=True)}
        self.resolved = {"file": imports}
        for name in ("calls", "references"):
            view = self.views[name]
            self.resolved[name] = Projection(view.nodes, (e for e in view.edges
                                                         if e["status"] == "resolved"))
        self.declarations = defaultdict(list)
        for node in graph.nodes.values():
            if node["kind"] in ("function", "method", "constructor", "arrow", "lambda"):
                self.declarations[node["file"]].append(node["id"])

    def describe(self, uid, file=False):
        node = dict(id=uid, file=uid, kind="file", name=uid) if file else self.graph.nodes[uid]
        meta = self.files[node["file"]]
        return dict(node, **{k: meta[k] for k in ("directory", "language", "is_test", "is_config")})

    def query(self, start, *, end=None, graph="calls", direction=None,
              candidates=False, include_types=True, depth=6, limit=None, budget=25000):
        """Return one shortest witness per impact or bounded simple paths to end."""
        if direction is None:
            direction = "upstream" if end is None else "downstream"
        if limit is None:
            limit = 100 if end is None else 3
        for value, maximum in ((limit, 200 if end is None else 8), (depth, 32), (budget, 50000)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError("Invalid query limit")
        if (type(include_types) is not bool or (not include_types and graph != "file")
                or type(candidates) is not bool or direction not in ("upstream", "downstream")
                or not isinstance(graph, str) or graph not in self.views):
            raise ValueError("Invalid graph options")
        view = (self.views if candidates else self.resolved)[graph]
        if not include_types:
            view = self.runtime
        for uid in [start] + ([] if end is None else [end]):
            if not isinstance(uid, str) or uid not in view.nodes:
                raise ValueError("Unknown endpoint")
        reverse = direction == "upstream"
        reasons, items, nodes, edges, paths = set(), [], {}, [], set()
        indices = {}
        file = graph == "file"

        def edge_id(edge):
            key = id(edge)
            if key not in indices:
                indices[key] = len(edges)
                sites = []
                for i in edge["sites"][:20]:
                    if file:
                        sites.append(dict(file=edge["source"], line=i))
                    else:
                        ref = self.graph.sites[i]
                        sites.append(dict(site=i, file=ref["file"], line=ref["line"],
                                          column=ref["column"], alternatives=len(ref["targets"])))
                if len(edge["sites"]) > 20:
                    reasons.add("sites")
                edges.append(dict(edge, sites=sites))
            return indices[key]

        def witness(record):
            chain, links = [], []
            while record:
                node, edge, record = record
                chain.append(node)
                if edge:
                    links.append(edge)
            return chain, links

        def collect(alternatives, work):
            for record in view.walk(start, depth, reverse, stop=end, budget=work,
                                    alternatives=alternatives, reasons=reasons):
                uid = record[0]
                if (end is None and uid == start) or (end is not None and uid != end):
                    continue
                chain, links = witness(record)
                key = tuple(chain)
                if key in paths:
                    continue
                if len(items) == limit:
                    reasons.add("results")
                    return
                paths.add(key)
                for node in chain:
                    if node not in nodes:
                        nodes[node] = self.describe(node, file)
                uncertain = any(e["status"] != "resolved" for e in links)
                items.append(dict(id=uid, distance=len(links), path=chain[::-1],
                                  edges=[edge_id(e) for e in reversed(links)],
                                  status="candidate" if uncertain else "resolved"))

        # Reserve the first pass for linear shortest-path search.
        work = [budget]
        collect(False, work)
        if end is not None and items and start != end and limit > 1:
            collect(True, work)
        if candidates and not file and end is None:
            pending = {i["id"]: i for i in items if i["status"] == "candidate"}
            boundaries = set()
            if pending:
                for record in self.resolved[graph].walk(start, depth, reverse, budget=work,
                                                        reasons=boundaries):
                    item = pending.pop(record[0], None)
                    if item is None:
                        continue
                    chain, links = witness(record)
                    for node in chain:
                        if node not in nodes:
                            nodes[node] = self.describe(node)
                    item["resolvedPath"] = dict(path=chain[::-1], distance=len(links),
                                                edges=[edge_id(e) for e in reversed(links)])
                    if not pending:
                        break
                reasons.update(boundaries)
            for item in items:
                item["resolvedSearch"] = ("found" if item["id"] not in pending else
                                          "limited" if boundaries else "not-found-in-graph")
        affected = sorted({nodes[r["id"]]["file"] for r in items})
        symbols = []
        if file:
            for path in affected:
                ids = self.declarations[path]
                if len(ids) > 200 - len(symbols):
                    reasons.add("declarations")
                symbols.extend(ids[:200-len(symbols)])
        else:
            symbols = list(dict.fromkeys(r["id"] for r in items))
        declarations = [self.describe(uid) for uid in symbols]
        candidates_available = False
        if not file and not candidates and not items:
            probe_reasons = set()
            probe_work = [budget]
            for record in self.views[graph].walk(start, depth, reverse, stop=end,
                                                 budget=probe_work, reasons=probe_reasons):
                uid = record[0]
                if (end is None and uid != start) or (end is not None and uid == end):
                    candidates_available = True
                    break
        return dict(graph=graph, direction=direction, candidates=candidates,
                    include_types=include_types if file else None, items=items, nodes=nodes, edges=edges, files=affected, symbols=declarations,
                    testFiles=[p for p in affected if self.files[p]["is_test"]],
                    testSymbols=[n["id"] for n in declarations if n["is_test"]],
                    limits=sorted(reasons), examined=budget-work[0],
                    truncated=self.graph.coverage["truncated"], skipped=len(self.graph.coverage["skipped"]),
                    candidates_available=candidates_available)

    def diagnostics(self):
        """Rank unique direct neighbors and sample bounded upstream reach."""
        result = dict(skipped=len(self.graph.coverage["skipped"]),
                      truncated=self.graph.coverage["truncated"])
        for name in ("file", "calls"):
            view = self.resolved[name]
            file = name == "file"
            rows, unused = [], []
            for uid, node in view.nodes.items():
                incoming = len({e["source"] for e in view.incoming(uid)})
                outgoing = len({e["target"] for e in view.outgoing(uid)})
                rows.append((incoming, outgoing, uid))
                if (not file and not incoming and not node.get("synthetic")
                        and node["kind"] in ("function", "method", "class", "arrow")
                        and not node.get("exports") and not self.views["references"].incoming(uid)):
                    unused.append(uid)

            def rank(index):
                top = nlargest(10, (r for r in rows if r[index]), key=lambda r: r[index])
                output = []
                for incoming, outgoing, uid in top:
                    reasons = set()
                    reach = sum(1 for _ in view.walk(uid, 4, True, budget=[5000], reasons=reasons))-1
                    output.append(dict(node=self.describe(uid, file), incoming=incoming,
                                       outgoing=outgoing, reach=reach, limited=bool(reasons)))
                return output
            result[name] = dict(fanIn=rank(0), fanOut=rank(1), unused=len(unused),
                                review=[self.describe(u) for u in unused[:20]])
        recursion = self.resolved["calls"].recursion()
        groups = [g for g in recursion["cycles"] if len(g) > 1]
        result.update(direct=len(recursion["direct"]), mutual=len(groups),
                      recursive=[self.describe(u) for u in recursion["direct"][:20]],
                      groups=[dict(size=len(g), members=[self.describe(u) for u in g[:10]])
                              for g in groups[:10]])
        return result
