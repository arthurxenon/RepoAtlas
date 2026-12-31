import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from repotrellis.__main__ import main
from repotrellis.calls import analyze_calls


class CallTests(unittest.TestCase):
    def scan(self, code, **files):
        with TemporaryDirectory() as root:
            for name, text in {"main.py": code, **files}.items():
                Path(root, name).write_text(text, encoding="utf8")
            self.graph = analyze_calls(root)
        self.ids = {s.get("qualified", s["name"]): uid for uid, s in self.graph.nodes.items()}
        return self.graph.project()

    def test_direct(self):
        view = self.scan("def f(): pass\ndef g(): f()")
        edge, = view.incoming(self.ids["f"])
        self.assertEqual((edge["source"], edge["status"], edge["kind"], edge["cross_file"]),
                         (self.ids["g"], "resolved", "call", False))

    def test_repeat(self):
        view = self.scan("def f(): pass\ndef g(): f(); f()")
        edge, = view.edges
        self.assertEqual(edge["count"], 2)
        self.assertEqual([(self.graph.sites[i]["line"], self.graph.sites[i]["column"])
                          for i in edge["sites"]], [(2, 10), (2, 15)])
        row = self.graph.metrics()[self.ids["g"]]
        self.assertEqual((row["fan_out"], row["targets"], row["calls"]), (1, 1, 2))

    def test_cross_file(self):
        view = self.scan("from lib import f\nf()", **{"lib.py": "def f(): pass"})
        edge, = view.edges
        self.assertTrue(edge["cross_file"])
        self.assertEqual(self.graph.nodes[edge["target"]]["file"], "lib.py")
        self.assertFalse(self.graph.project(file="main.py").edges)

    def test_nested(self):
        view = self.scan("def f(): pass\ndef outer():\n def inner(x=f()): f()\n return lambda: f()")
        self.assertEqual({e["source"] for e in view.incoming(self.ids["f"])},
                         {self.ids[n] for n in ("outer", "outer.inner", "lambda")})

    def test_module(self):
        view = self.scan("def f(): pass\n[f() for x in xs]")
        self.assertEqual(view.edges[0]["source"], self.ids["module"])

    def test_class_context(self):
        view = self.scan("def f(): return C()\nclass C:\n x=f()\n def __init__(self): f()")
        self.assertFalse(view.recursion()["cycles"])
        self.assertEqual({e["source"] for e in view.incoming(self.ids["f"])},
                         {self.ids["class_init"], self.ids["C.__init__"]})
        self.assertEqual(view.outgoing(self.ids["f"])[0]["kind"], "new")

    def test_members(self):
        self.scan("", **{"x.ts": "class C { constructor(){} m(){ this.m() } } new C()"})
        c = self.ids["C"]
        view = self.graph.project(None, class_id=c)
        self.assertEqual({(e["source"], e["kind"]) for e in view.incoming(c)},
                         {(self.ids[k], "member_of") for k in ("C.constructor", "C.m")})
        self.assertEqual(self.graph.project().incoming(c)[0]["kind"], "new")
        self.assertEqual(self.graph.project().recursion()["direct"], [])
        self.assertEqual(self.graph.project(expanded=True).recursion()["direct"], [self.ids["C.m"]])

    def test_direct_recursion(self):
        view = self.scan("def f(): f()")
        self.assertEqual(view.recursion()["cycles"], [[self.ids["f"]]])

    def test_mutual(self):
        view = self.scan("def f(): g()\ndef g(): f()\ndef h(): pass")
        self.assertEqual(view.recursion()["cycles"], [sorted([self.ids["f"], self.ids["g"]])])
        self.assertIn([self.ids["h"]], view.components())

    def test_candidates(self):
        view = self.scan("def f(): pass\ndef f(): pass\ndef g(): f()")
        self.assertFalse(view.edges)
        a, b = self.graph.project(expanded=True).edges
        self.assertEqual(a["sites"], b["sites"])
        self.assertNotEqual(a["target"], b["target"])
        row = self.graph.metrics(expanded=True)[self.ids["g"]]
        self.assertEqual((row["calls"], row["ambiguous"], row["targets"]), (1, 1, 2))

    def test_missing_and_read(self):
        view = self.scan("def f(): pass\nx=f\nmissing(y)")
        self.assertFalse(view.edges)
        self.assertEqual(self.graph.project(["read"]).edges[0]["target"], self.ids["f"])
        i, = self.graph.to_dict()["unresolved_calls"]
        self.assertEqual(self.graph.sites[i]["targets"], [])
        self.assertEqual(self.graph.metrics()[self.ids["module"]]["unresolved"], 2)

    def test_heritage(self):
        view = self.scan("class A: pass\nclass B(A): pass", **{
            "x.ts": "interface I {} interface J extends I {} class C implements J {}"})
        self.assertFalse(view.edges)
        self.assertEqual({(e["source"], e["kind"], e["target"]) for e in self.graph.edges},
                         {(self.ids[a], k, self.ids[b]) for a, k, b in
                          [("B", "inherits", "A"), ("J", "extends_type", "I"), ("C", "implements", "J")]})

    def test_shortest(self):
        view = self.scan("def a(): b(); c()\ndef b(): c()\ndef c(): pass")
        self.assertEqual(view.shortest_path(self.ids["a"], self.ids["c"]), [self.ids["a"], self.ids["c"]])

    def test_transitive(self):
        view = self.scan("def a(): b()\ndef b(): c()\ndef c(): pass")
        a, b, c = (self.ids[k] for k in "abc")
        self.assertEqual(view.dependencies(a), [b, c])
        self.assertEqual(view.dependencies(c, 1, reverse=True), [b])

    def test_no_path(self):
        view = self.scan("def a(): b()\ndef b(): pass")
        self.assertEqual(view.shortest_path(self.ids["b"], self.ids["a"]), [])

    def test_deterministic_cli(self):
        with TemporaryDirectory() as root:
            Path(root, "x.py").write_text("def a(): a()")
            output = Path(root, "calls.json")
            main(["calls", root, "-o", str(output)])
            data = json.loads(output.read_text())
            self.assertEqual(data["edges"][0]["source"], data["resolved"]["direct"][0])
            self.assertEqual(data, analyze_calls(root).to_dict())

    def test_integrity(self):
        self.scan("class A:\n def f(self): self.f()\nA()\nmissing()")
        doc = self.graph.to_dict()
        ids = {s["id"] for s in doc["nodes"]}
        self.assertEqual(len(ids), len(doc["nodes"]))
        for site in doc["sites"]:
            self.assertIn(site["source"], ids)
            self.assertTrue(set(site["targets"]) <= ids)
        for edge in doc["edges"]:
            self.assertIn(edge["source"], ids)
            self.assertIn(edge["target"], ids)
            for i in edge["sites"]:
                self.assertIn(edge["target"], doc["sites"][i]["targets"])
                self.assertEqual(edge["source"], doc["sites"][i]["source"])
