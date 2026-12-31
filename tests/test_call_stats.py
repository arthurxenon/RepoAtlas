import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from repotrellis.__main__ import main
from repotrellis.analyzer import analyze, analyze_symbols
from repotrellis.calls import SymbolGraph, analyze_calls
from repotrellis.symbol_api import Snapshot


class CallStatsTests(unittest.TestCase):
    def project(self, files):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name, source in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf8")
        return root

    def test_javascript_schema_count_stays_legacy(self):
        root = self.project({
            "lib.js": "export function greet() { return 1 }\n",
            "main.js": "import { greet } from './lib.js'\nexport function run() { greet(); missing() }\n",
        })
        report = analyze(root)
        self.assertEqual(report["stats"]["resolved_calls"], 0)
        graph = analyze_calls(root)
        stats = graph.call_stats()
        self.assertGreaterEqual(stats["resolved"], 1)
        self.assertEqual(stats["resolved"] + stats["candidate"] + stats["unresolved"], stats["calls"])
        self.assertEqual(stats["candidate"], 0)
        self.assertGreaterEqual(stats["unresolved"], 1)
        self.assertEqual(graph.to_dict()["call_stats"], stats)

    def test_candidates_are_not_resolved(self):
        root = self.project({"main.py": "def f(): pass\ndef f(): pass\ndef g(): f()\n"})
        stats = analyze_calls(root).call_stats()
        self.assertEqual(stats["resolved"], 0)
        self.assertEqual(stats["candidate"], 1)
        self.assertNotEqual(stats["candidate"], stats["resolved"])

    def test_cli_calls_include_stats(self):
        root = self.project({
            "lib.js": "export function greet() {}\n",
            "main.js": "import { greet } from './lib.js'\ngreet()\n",
        })
        output = root / "calls.json"
        self.assertEqual(main(["calls", str(root), "-o", str(output)]), 0)
        data = json.loads(output.read_text())
        self.assertEqual(data["call_stats"]["resolved"], analyze_calls(root).call_stats()["resolved"])
        self.assertGreaterEqual(data["call_stats"]["resolved"], 1)
        scan = root / "scan.json"
        main(["scan", str(root), "-o", str(scan)])
        self.assertEqual(json.loads(scan.read_text())["stats"]["resolved_calls"], 0)

    def test_snapshot_endpoint_matches_graph(self):
        root = self.project({
            "lib.ts": "export function greet() {}\n",
            "main.ts": "import { greet } from './lib'\nexport function run() { greet(); unknown() }\n",
        })
        snap = Snapshot(root.resolve(), 100)
        stats = snap.query("/api/calls", {})
        self.assertTrue(stats["ready"])
        self.assertEqual({k: stats[k] for k in ("resolved", "candidate", "unresolved", "calls")},
                         {k: snap.graph.call_stats()[k] for k in ("resolved", "candidate", "unresolved", "calls")})
        listed = snap.query("/api/symbols", {"recommend": True, "file": "main.ts"})
        self.assertEqual(listed["call_stats"]["resolved"], stats["resolved"])
        names = [item["name"] for item in listed["items"]]
        self.assertNotIn("greet", names)

    def test_recommend_prefers_connected_functions(self):
        root = self.project({"app.js": """
export function used() { helper() }
function helper() {}
const local = 1
function unused() {}
"""})
        snap = Snapshot(root.resolve(), 50)
        rows = snap.query("/api/symbols", {"file": "app.js", "recommend": True})["items"]
        kinds = {row["kind"] for row in rows}
        self.assertTrue(kinds <= {"function", "method", "class", "constructor", "arrow"})
        self.assertNotIn("variable", kinds)
        self.assertEqual(rows[0]["name"], "used")
        all_rows = snap.query("/api/symbols", {"file": "app.js", "recommend": False})["items"]
        self.assertTrue(any(row["kind"] == "variable" for row in all_rows))

    def test_recommend_empty_when_file_has_no_functions(self):
        root = self.project({
            "lib.js": "module.exports = {}\n",
            "main.js": "require('./lib')\n",
        })
        snap = Snapshot(root.resolve(), 20)
        listed = snap.query("/api/symbols", {"file": "lib.js", "recommend": True})
        self.assertTrue(listed["recommended"])
        self.assertEqual(listed["items"], [])
        self.assertEqual(listed["total"], 0)
        all_rows = snap.query("/api/symbols", {"file": "lib.js", "recommend": False})["items"]
        self.assertTrue(any(row["kind"] == "module" or row.get("synthetic") for row in all_rows))

    def test_candidates_available_without_resolved_path(self):
        root = self.project({"main.py": "def f(): pass\ndef f(): pass\ndef g(): f()\n"})
        snap = Snapshot(root.resolve(), 20)
        start = next(uid for uid, node in snap.graph.nodes.items() if node.get("qualified") == "g")
        resolved = snap.query("/api/impact", {"start": start, "direction": "downstream"})
        self.assertFalse(resolved["items"])
        self.assertTrue(resolved["candidates_available"])
        opened = snap.query("/api/impact", {"start": start, "direction": "downstream", "candidates": True})
        self.assertTrue(opened["items"])
        self.assertTrue(all(item["status"] == "candidate" for item in opened["items"]))
        self.assertFalse(opened["candidates_available"])
