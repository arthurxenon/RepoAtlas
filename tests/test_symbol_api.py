"""End-to-end HTTP queries using the same handler as the loopback server."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from xenoravel.server import serve_local
from xenoravel.symbol_api import Snapshot
from test_server import FakeServer


class SymbolApiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "pkg").mkdir()
        self.path = self.root / "pkg" / "code.py"
        self.path.write_text("""def leaf(): pass
def middle(): leaf()
def entry(): middle(); unknown()
def alt(): pass
def alt(): pass
def choice(): alt()
class Base: pass
class Derived(Base):
    def work(self): entry()
def construct(): Derived()
def ref(): return leaf
""")
        (self.root / "other.py").write_text("def leaf(): pass\n")
        with patch("xenoravel.server.ThreadingHTTPServer", FakeServer), \
                patch.object(FakeServer, "serve_forever", lambda server: setattr(self, "server", server)):
            serve_local(self.root, open_browser=False)
        token = json.loads(self.server.request("GET", "/api/config")[1])["token"]
        self.headers = {"X-Xenoravel-Token": token, "Content-Type": "application/json"}
        self.scan = self.post("scan", path=str(self.root))["scan"]

    def post(self, route, expected=200, **data):
        data.setdefault("scan", getattr(self, "scan", None))
        status, body = self.server.request("POST", "/api/"+route, self.headers, json.dumps(data).encode())
        self.assertEqual(status, expected, body[:250])
        return json.loads(body)

    def uid(self, name):
        return self.post("symbols", q=name, directory="pkg")["items"][0]["id"]

    def graph(self, name, **kwargs):
        return self.post("neighborhood", id=self.uid(name), **kwargs)

    def test_lazy_config_changes(self):
        (self.root / "main.js").write_text("require('./pkg')")
        for name in ("index.js", "a.js", "b.js"):
            (self.root / "pkg" / name).write_text("module.exports = () => 1")
        for path, first, second in (
                (self.root / "pkg/package.json", '{"main":"a.js"}', '{"main":"b.js"}'),
                (self.root / "tsconfig.json", '{}', '{"compilerOptions":{"baseUrl":"."}}')):
            for value in (first, second, None):
                with self.subTest(path=path, value=value):
                    self.scan = self.post("scan", path=str(self.root))["scan"]
                    if value is None:
                        path.unlink()
                    else:
                        path.write_text(value)
                    self.assertIn("Analyze again", self.post("symbols", 400)["error"])
            self.scan = self.post("scan", path=str(self.root))["scan"]
            self.post("symbols")

    def test_snapshot_config_changes(self):
        (self.root / "main.js").write_text("require('./pkg')")
        for name in ("index.js", "a.js", "b.js"):
            (self.root / "pkg" / name).write_text("module.exports = () => 1")
        (self.root / "app.ts").write_text("import './alias'\n")
        (self.root / "src").mkdir()
        (self.root / "src" / "one.ts").write_text("export {}\n")
        (self.root / "src" / "two.ts").write_text("export {}\n")
        cases = (
            (self.root / "pkg/package.json", '{"main":"a.js"}', '{"main":"b.js"}'),
            (self.root / "tsconfig.json",
             '{"compilerOptions":{"baseUrl":".","paths":{"alias":["src/one.ts"]}}}',
             '{"compilerOptions":{"baseUrl":".","paths":{"alias":["src/two.ts"]}}}'),
        )
        for path, first, second in cases:
            for action, setup, mutate in (
                    ("change", first, second),
                    ("create", None, first),
                    ("delete", first, None)):
                with self.subTest(path=path, action=action):
                    if path.exists():
                        path.unlink()
                    if setup is not None:
                        path.write_text(setup)
                    self.scan = self.post("scan", path=str(self.root))["scan"]
                    self.post("symbols")
                    if mutate is None:
                        path.unlink()
                    else:
                        path.write_text(mutate)
                    self.assertIn("Analyze again", self.post("symbols", 400)["error"])
                    self.scan = self.post("scan", path=str(self.root))["scan"]
                    self.post("symbols")
                    self.post("impact", start="main.js", graph="file")
            if path.exists():
                path.unlink()

    def test_search(self):
        rows = self.post("symbols", q="LEAF", language="Python", kind="function")["items"]
        self.assertEqual(len({r["id"] for r in rows}), 2)
        row, = self.post("symbols", q="Derived.work", file="pkg/code.py", kind="method")["items"]
        self.assertEqual(row["parent"], self.uid("Derived"))
        self.assertEqual(row["level"], 2)
        self.assertEqual(self.post("symbols", language="TypeScript")["total"], 0)

    def test_bfs(self):
        for direction, depth, names in [("in", 1, {"middle", "entry"}),
                                        ("out", 1, {"middle", "leaf"}),
                                        ("both", 2, {"middle", "leaf", "entry", "work"})]:
            result = self.graph("middle", direction=direction, depth=depth)
            self.assertEqual({n["name"] for n in result["nodes"]}, names)
        self.assertEqual(len(self.graph("entry", direction="out", expand=[self.uid("middle")])["nodes"]), 3)

    def test_limits_and_validation(self):
        for limits in ({"nodes": 2}, {"edges": 1}):
            result = self.graph("middle", **limits)
            self.assertEqual((len(result["nodes"]), result["hiddenNodes"], result["hiddenEdges"]), (2, 1, 1))
        for args in (dict(depth=0), dict(nodes=41), dict(edges=81), dict(kinds=["fake"]),
                     dict(candidates=1), dict(direction="wrong")):
            self.post("neighborhood", 400, id=self.uid("middle"), **args)

    def test_kinds(self):
        for name, kind in [("work", "member_of"), ("Derived", "inherits"), ("ref", "read"), ("construct", "new")]:
            result = self.graph(name, kinds=[kind], direction="out")
            self.assertEqual([e["kind"] for e in result["edges"]], [kind])

    def test_alternatives(self):
        self.assertFalse(self.graph("choice")["edges"])
        result = self.graph("choice", candidates=True)
        a, b = result["edges"]
        self.assertEqual(a["firstSite"], b["firstSite"])
        self.assertEqual(a["status"], "candidate")
        self.assertEqual(len(result["items"][0]["targets"]), 2)
        self.assertEqual(result["metrics"]["calls"], 1)
        result = self.graph("entry")
        self.assertEqual(result["metrics"]["unresolved_calls"], 1)
        self.assertNotIn("unknown", [n["name"] for n in result["nodes"]])

    def test_lazy_cache_and_invalidation(self):
        with patch("xenoravel.server.Snapshot", wraps=Snapshot) as build:
            self.post("scan", path=str(self.root))
            build.assert_not_called()
            self.post("symbols", 400)
            self.scan = self.post("scan", path=str(self.root))["scan"]
            self.uid("leaf")
            self.uid("choice")
            self.assertEqual(build.call_count, 1)
            self.path.write_text("def changed(): pass")
            self.post("source", 400, file="pkg/code.py")
            self.scan = self.post("scan", path=str(self.root))["scan"]
            self.assertEqual(self.post("symbols", q="choice")["total"], 0)
            self.assertEqual(build.call_count, 2)

    def test_parallel_scans(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda _: self.post("scan", path=str(self.root)), range(2)))
        statuses = [self.server.request("POST", "/api/symbols", self.headers,
                    json.dumps({"scan": r["scan"]}).encode())[0] for r in responses]
        self.assertCountEqual(statuses, [200, 400])
        self.post("symbols", 400)

    def test_bad_encoding_source(self):
        self.path.write_bytes(b"# coding: missing_codec_xyz\n")
        self.scan = self.post("scan", path=str(self.root))["scan"]
        self.post("source", 400, file="pkg/code.py")

    def test_source(self):
        self.assertEqual(self.post("source", file="pkg/code.py", line=2)["lines"][1], "def middle(): leaf()")
        for path in ("../other.py", "pkg/../other.py", "pkg\\code.py", str(self.path), ".git/config"):
            self.post("source", 400, file=path)
        for route in ("symbols", "neighborhood", "source"):
            self.assertEqual(self.server.request("POST", "/api/"+route)[0], 403)
        self.path.write_text("a" * 1048577)
        self.post("source", 400, file="pkg/code.py")

    def test_link_replacement(self):
        self.post("symbols")
        # Simulate a reparse point appearing after indexing, including on Windows without symlink privileges.
        with patch("xenoravel.files._linked", side_effect=lambda p: p.name == "pkg"):
            self.post("source", 400, file="pkg/code.py")

    def test_paging(self):
        self.path.write_text("".join(f"def numbered{i}(): pass\n" for i in range(52)))
        self.scan = self.post("scan", path=str(self.root))["scan"]
        first = self.post("symbols", q="numbered")
        second = self.post("symbols", q="numbered", offset=40)
        self.assertEqual([len(p["items"]) for p in (first, second)], [40, 12])

    def test_witnesses(self):
        start, end = self.uid("entry"), self.uid("leaf")
        path = self.post("path", start=start, end=end)
        self.assertEqual(path["items"][0]["path"], [start, self.uid("middle"), end])
        self.assertEqual(path["edges"][0]["sites"][0]["line"], 3)
        self.assertFalse(self.post("path", start=end, end=start)["items"])
        self.assertIn("depth", self.post("path", start=start, end=end, depth=1)["limits"])
        upstream = self.post("impact", start=end, limit=2)
        self.assertEqual([r["distance"] for r in upstream["items"]], [1, 2])
        self.assertIn("results", upstream["limits"])
        self.assertEqual(upstream["files"], ["pkg/code.py"])
        self.assertEqual(self.post("path", start=end, end=start, direction="upstream")
                         ["items"][0]["path"], path["items"][0]["path"][::-1])

    def test_candidate_chain(self):
        self.path.write_text("def tail(): pass\ndef alt(): tail()\ndef alt(): pass\n"
                             "def choice(): alt()\ndef root(): choice()\n")
        self.scan = self.post("scan", path=str(self.root))["scan"]
        start = self.uid("root")
        args = dict(start=start, direction="downstream")
        self.assertEqual(len(self.post("impact", **args)["items"]), 1)
        result = self.post("impact", candidates=True, **args)
        self.assertEqual([r["status"] for r in result["items"]], ["resolved"]+["candidate"]*3)
        self.assertEqual(result["edges"][1]["sites"], result["edges"][2]["sites"])
        self.assertEqual(result["edges"][1]["sites"][0]["alternatives"], 2)

    def test_diamond_and_recursion(self):
        self.path.write_text("def top(): a(); b()\ndef a(): bottom()\ndef b(): bottom()\n"
                             "def bottom(): top(); bottom()\n")
        self.scan = self.post("scan", path=str(self.root))["scan"]
        args = dict(start=self.uid("top"), end=self.uid("bottom"))
        paths = self.post("path", **args)["items"]
        self.assertEqual([p["distance"] for p in paths], [2, 2])
        self.assertNotEqual(paths[0]["path"], paths[1]["path"])
        self.assertIn("work", self.post("path", budget=1, **args)["limits"])
        diag = self.post("architecture")
        self.assertEqual((diag["direct"], diag["mutual"]), (1, 1))

    def test_file_impact(self):
        (self.root / "test_other.py").write_text("import other\ndef test_it(): pass\n")
        self.scan = self.post("scan", path=str(self.root))["scan"]
        result = self.post("impact", graph="file", start="other.py")
        self.assertEqual(result["testFiles"], ["test_other.py"])
        self.assertEqual(len(result["testSymbols"]), 1)
        self.assertEqual(result["edges"][0]["sites"][0]["line"], 1)
        self.assertFalse(self.post("symbols", q="test_it", exclude=["is_test"])["items"])

    def test_analysis_security(self):
        uid = self.uid("entry")
        for route in ("path", "impact", "architecture"):
            self.assertEqual(self.server.request("POST", "/api/"+route)[0], 403)
        for key, value in [("depth", True), ("graph", []), ("direction", "both"),
                           ("budget", 50001), ("candidates", 1), ("limit", None), ("bad", 1)]:
            self.post("impact", 400, start=uid, **{key: value})
        self.post("path", 400, start=uid, end=None)
        self.post("scan", path=str(self.root))
        self.post("impact", 400, start=uid)

    def test_lazy_change(self):
        self.path.write_text("def newer(): pass")
        self.post("symbols", 400)

    def test_invalidated(self):
        uid = self.uid("leaf")
        self.path.write_text("def newer(): pass")
        self.post("source", 400, file="pkg/code.py")
        for route, opts in [("architecture", {}), ("symbols", {}), ("impact", dict(start=uid)),
                            ("path", dict(start=uid, end=uid)), ("neighborhood", dict(id=uid))]:
            with self.subTest(route=route):
                self.post(route, 400, **opts)
        self.scan = self.post("scan", path=str(self.root))["scan"]
        self.uid("newer")

    def test_expand_duplicates(self):
        uid = self.uid("leaf")
        self.post("neighborhood", 400, id=uid, expand=[uid]*41)

    def test_bad_target(self):
        for method in ("GET", "POST"):
            self.assertEqual(self.server.request(method, "http://[", self.headers)[0], 400)

    def test_icon(self):
        self.assertIn(b'rel="icon"', self.server.request("GET", "/")[1])

    def test_generator(self):
        from xenoravel.graph import strongly_connected
        self.assertEqual(strongly_connected(iter("ab"), [("a", "b"), ("b", "a")]), [["a", "b"]])

    def test_inflight_invalidation(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        started, resume = Event(), Event()
        query = Snapshot.query

        def delayed(snapshot, route, data):
            result = query(snapshot, route, data)
            if route == "/api/architecture":
                started.set()
                resume.wait(10)
            return result

        with patch.object(Snapshot, "query", delayed), ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.post, "architecture", 400)
            try:
                self.assertTrue(started.wait(10))
                self.path.write_text("def newer(): pass")
                self.post("source", 400, file="pkg/code.py")
            finally:
                resume.set()
            pending.result()
