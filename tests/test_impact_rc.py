import unittest
from pathlib import Path
from types import SimpleNamespace

from repotrellis.calls import Projection
from repotrellis.impact import Architecture
from repotrellis.symbol_api import Snapshot


class ImpactTests(unittest.TestCase):
    def query(self, equal=False, reverse=False, **options):
        nodes = {u: dict(id=u, file="x", kind="function", name=u) for u in "ABCDE"}
        pairs = ["AB", "BD", "AC", "CA"] + (["CD"] if equal else ["CE", "ED"])
        view = Projection(nodes, (dict(source=a, target=b, sites=[], kind="call",
                                       status="candidate" if a == "B" else "resolved")
                                  for a, b in pairs))
        graph = SimpleNamespace(nodes=nodes, project=lambda *a, **kw: view,
                                coverage=dict(skipped=[], truncated=False))
        report = dict(nodes=[dict(id="x", directory="", language="Python",
                                  is_test=False, is_config=False)], edges=[])
        return Architecture(report, graph).query(
            "D" if reverse else "A", direction="upstream" if reverse else "downstream",
            candidates=True, **options)

    def test_shortcut_and_cycle(self):
        for reverse in (False, True):
            for equal in (False, True):
                r = self.query(equal, reverse)
                item = next(i for i in r["items"] if i["id"] == ("A" if reverse else "D"))
                step = -1 if reverse else 1
                self.assertEqual(item["path"], list("ABD")[::step])
                self.assertEqual(item["status"], "candidate")
                alt = item["resolvedPath"]
                self.assertEqual(alt["path"], list("ACD" if equal else "ACED")[::step])
                self.assertTrue(all(r["edges"][i]["status"] == "resolved" for i in alt["edges"]))

    def test_shared_budget_and_depth(self):
        for options in (dict(depth=2), dict(budget=6)):
            r = self.query(**options)
            item = next(i for i in r["items"] if i["id"] == "D")
            self.assertEqual(item["resolvedSearch"], "limited")
            self.assertLessEqual(r["examined"], options.get("budget", 25000))
        r = self.query(limit=3)
        self.assertEqual(len(r["items"]), 3)
        self.assertIn("resolvedPath", r["items"][-1])
        self.assertIn("results", r["limits"])

    def test_file_modes(self):
        snap = Snapshot((Path(__file__).parent / "fixtures/ts").resolve(), 100)
        opts = dict(graph="file", start="app.ts", direction="downstream")
        all_edges = snap.query("/api/impact", opts)["edges"]
        self.assertEqual({e["dependency"] for e in all_edges}, {"type-only", "mixed"})
        opts.update(include_types=False)
        self.assertEqual(snap.query("/api/impact", opts)["files"], ["both.ts", "mixed.ts"])
        self.assertFalse(snap.query("/api/path", dict(opts, end="types.ts"))["items"])
        with self.assertRaises(ValueError):
            snap.query("/api/impact", dict(opts, include_types=1))
