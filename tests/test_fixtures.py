import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from repotrellis.analyzer import analyze


FIXTURES = Path(__file__).resolve().parent / "fixtures"


class FixtureTests(unittest.TestCase):
    def test_python(self):
        report = analyze(FIXTURES / "plain")
        self.assertEqual([(e["source"], e["target"], e["kinds"]) for e in report["edges"]],
                         [("main.py", "helper.py", ["from import"])])
        self.assertEqual(report["stats"]["resolved_calls"], 1)
        self.assertEqual(report["cycles"], [])

    def test_relative(self):
        report = analyze(FIXTURES / "relative")
        self.assertEqual(report["stats"]["dependencies"], 2)
        self.assertEqual(report["cycles"], [["pkg/a.py", "pkg/b.py"]])
        self.assertEqual(report["runtime_cycles"], report["cycles"])

    def test_js_literals_and_comments(self):
        report = analyze(FIXTURES / "js")
        self.assertEqual([(e["target"], e["kinds"], e["lines"]) for e in report["edges"]], [
            ("lazy.js", ["dynamic import"], [7]),
            ("lib/index.js", ["export", "require"], [5, 6]),
        ])
        self.assertEqual(report["summary"]["isolated"], ["fake.js"])

    def test_typescript(self):
        report = analyze(FIXTURES / "ts")
        self.assertEqual(report["stats"]["type_dependencies"], 1)
        self.assertEqual([(e["target"], e["kinds"], e["type_kinds"], e["type_only"],
                           e["count"], e["lines"]) for e in report["edges"]], [
            ("both.ts", ["import"], ["import type"], False, 2, [7, 8]),
            ("mixed.ts", ["import"], [], False, 1, [6]),
            ("types.ts", ["export", "import"], ["export type", "import type"], True, 3, [1, 2, 3]),
        ])

    def test_long_clause(self):
        with tempfile.TemporaryDirectory() as tmp:
            names = ", ".join(f"type T{i}" for i in range(75))
            Path(tmp, "app.ts").write_text("import { " + names + " } from './types';")
            Path(tmp, "types.ts").touch()
            edge, = analyze(tmp)["edges"]
            self.assertTrue(edge["type_only"])
            self.assertEqual(edge["target"], "types.ts")

    def test_roles(self):
        report = analyze(FIXTURES / "roles")
        self.assertEqual([(n["id"], n["is_test"], n["is_config"]) for n in report["nodes"]], [
            ("src/core.ts", False, False), ("tests/core.test.ts", True, False),
            ("vite.config.ts", False, True),
        ])
        self.assertEqual(report["summary"]["top_incoming"], [{"id": "src/core.ts", "in_degree": 2}])

    def test_component_membership(self):
        report = analyze(FIXTURES / "scc")
        self.assertEqual({tuple(g["files"]): g["kind"] for g in report["cycle_groups"]}, {
            ("a.ts", "b.ts"): "type", ("c.ts", "d.ts"): "runtime",
            ("e.ts", "f.ts"): "type", ("g.ts", "h.ts", "i.ts"): "runtime",
        })
        self.assertEqual(report["runtime_cycles"], [["c.ts", "d.ts"], ["g.ts", "h.ts"]])
        self.assertEqual([n["runtime_cycle"] for n in report["nodes"]],
                         [None, None, 1, 1, None, None, 2, 2, None])
        self.assertEqual(report["stats"]["type_cycles"], 2)

    def test_invalid_source(self):
        report = analyze(FIXTURES / "broken")
        self.assertEqual([d["path"] for d in report["diagnostics"]], ["bad.py"])
        bad, good = report["nodes"]
        self.assertTrue(bad["parse_error"])
        self.assertIsNone(good["parse_error"])
        self.assertEqual(good["external"], ["os"])

    def test_cli_matches_api(self):
        root = FIXTURES / "ts"
        expected = analyze(root)
        self.assertEqual(expected["schema_version"], 1)
        command = [sys.executable, "-m", "repotrellis", "scan", str(root)]
        self.assertEqual(json.loads(subprocess.check_output(command)), expected)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp, "report.json")
            subprocess.run([*command, "-o", str(output)], check=True)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), expected)
