"""Read-only, scan-local queries for the interactive symbol explorer."""
from collections import defaultdict, deque
from hashlib import sha256

from . import files
from .analyzer import BUILTINS, LANGUAGES, registry, run_analysis
from .calls import CALLS, HERITAGE, SymbolGraph

KINDS = CALLS + HERITAGE + ("member_of", "read", "write")
PAGE = 40


def number(data, key, default, low, high):
    value = data.get(key, default)
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Invalid {key}")
    return value


def strings(value):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("Expected a list of strings")
    return value


class Snapshot:
    def __init__(self, root, limit):
        self.root = root
        self.hashes = {}
        if root.resolve(strict=True) != root:
            raise ValueError("Repository moved")
        report = run_analysis(root, limit, BUILTINS, symbols=True, fingerprints=self.hashes)
        self.graph = graph = SymbolGraph.from_report(report)
        self.view = graph.project(None, expanded=True)
        self.metrics = graph.metrics()
        self.missing = defaultdict(list)
        for i, site in enumerate(graph.sites):
            if not site["targets"]:
                self.missing[site["source"]].append(i)
        self.rows = []
        languages = {n["id"]: n["language"] for n in report["nodes"]}
        stack = [(uid, None, 0) for uid in reversed(graph._children[None])]
        while stack:
            uid, parent, level = stack.pop()
            node = graph.nodes[uid]
            node.update(parent=parent, level=level, language=languages[node["file"]])
            self.rows.append(node)
            stack.extend((child, uid, level + 1) for child in reversed(graph._children[uid]))
        self.types = sorted({n["kind"] for n in self.rows})

    def query(self, route, data):
        offset = number(data, "offset", 0, 0, 10**9)
        if route == "/api/symbols":
            query, directory, path, language, kind = strings(
                [data.get(k, "") for k in ("q", "directory", "file", "language", "kind")])
            query = query.casefold()
            rows = [n for n in self.rows
                    if (not path or path == n["file"])
                    and (not directory or n["file"].startswith(directory + "/"))
                    and (not language or language == n["language"])
                    and (not kind or kind == n["kind"])
                    and query in n.get("qualified", n["name"]).casefold()]
            coverage = self.graph.coverage
            return dict(items=rows[offset:offset+PAGE], total=len(rows), types=self.types,
                        skipped=len(coverage["skipped"]), truncated=coverage["truncated"])
        if route == "/api/source":
            return self.source(data)
        return self.neighborhood(data, offset)

    def source(self, data):
        name, = strings([data.get("file")])
        if name not in self.hashes:
            raise ValueError("Unknown source")
        path = files._candidate(self.root, name, LANGUAGES)
        if not path or path.resolve(strict=True) != path or not path.is_relative_to(self.root):
            raise ValueError("Unsafe source")
        raw = files.read_source(path)
        if sha256(raw).digest() != self.hashes[name]:
            raise ValueError("Source changed. Analyze again.")
        source = registry(BUILTINS)[path.suffix.lower()].decode(raw)
        lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        line = number(data, "line", 1, 1, len(lines))
        start = max(0, line - 51)
        chunk = lines[start:start+101]
        return dict(start=start+1, total=len(lines), lines=[s[:2000] for s in chunk],
                    clipped=any(len(s) > 2000 for s in chunk))

    def neighborhood(self, data, offset):
        root, direction = strings([data.get("id"), data.get("direction", "both")])
        nodes = self.graph.nodes
        if root not in nodes or direction not in ("in", "out", "both"):
            raise ValueError("Invalid symbol or direction")
        depth = number(data, "depth", 1, 1, 4)
        limit = number(data, "nodes", 15, 1, 40)
        cap = number(data, "edges", 32, 1, 80)
        extra = set(strings(data.get("expand", [])))
        kinds = set(strings(data.get("kinds", list(CALLS))))
        possible = data.get("candidates", False)
        if not kinds.issubset(KINDS) or type(possible) is not bool or len(extra) > 40:
            raise ValueError("Invalid filter")
        levels = {root: 0}
        queue = deque([root])
        seen, hidden, edges = set(), set(), []
        while queue:
            uid = queue.popleft()
            level = levels[uid]
            if abs(level) >= depth and uid not in extra:
                continue
            for sign, links, key in ((1, self.view.outgoing, "target"), (-1, self.view.incoming, "source")):
                if direction == ("in" if sign == 1 else "out"):
                    continue
                for edge in links(uid):
                    if edge["kind"] not in kinds or (not possible and edge["status"] != "resolved"):
                        continue
                    if id(edge) in seen:
                        continue
                    seen.add(id(edge))
                    other = edge[key]
                    if len(edges) >= cap or (other not in levels and len(levels) >= limit):
                        hidden.add(other)
                        continue
                    if other not in levels:
                        levels[other] = level + (sign if not level else (1 if level > 0 else -1))
                        queue.append(other)
                    edges.append({k: v for k, v in edge.items() if k != "sites"} |
                                 {"firstSite": next(iter(edge["sites"]), None)})
        details = self.details(root, offset, data.get("section", "all"))
        parent = nodes[root]["parent"]
        return dict(nodes=[dict(nodes[k], rank=v) for k, v in levels.items()], edges=edges,
                    hiddenNodes=len(hidden.difference(levels)), hiddenEdges=len(seen)-len(edges),
                    metrics=self.metrics[root], parent=nodes.get(parent), **details)

    def details(self, uid, offset, section):
        # Page by expression, keeping alternatives together even for incoming calls.
        rows = {}
        for i in self.missing.get(uid, ()):
            rows["out", i] = self.graph.sites[i]["kind"]
        for side, links in (("out", self.view.outgoing), ("in", self.view.incoming)):
            for edge in links(uid):
                for i in edge["sites"] or [(edge["source"], edge["target"])]:
                    rows[side, i] = edge["kind"]
        if section in ("in", "out"):
            rows = {key: value for key, value in rows.items() if key[0] == section}
        elif section in ("missing", "candidate"):
            status = "unresolved" if section == "missing" else "candidate"
            rows = {key: value for key, value in rows.items()
                    if isinstance(key[1], int) and self.graph.sites[key[1]]["status"] == status
                    and (section != "missing" or value in CALLS)}
        elif section != "all":
            raise ValueError("Invalid inspector section")
        items = []
        for (side, i), kind in list(rows.items())[offset:offset+PAGE]:
            if isinstance(i, tuple):
                site = dict(source=i[0], targets=[i[1]], status="resolved")
                i = None
            else:
                site = self.graph.sites[i]
            items.append(dict(site, site=i, side=side, relation=kind,
                              caller=self.graph.nodes[site["source"]],
                              targets=[self.graph.nodes[t] for t in site["targets"]]))
        return dict(items=items, total=len(rows))
