import tempfile
import unittest
from pathlib import Path

from repotrellis.analyzer import analyze, classify_file


class Version011AnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, path, source):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")

    def test_typescript_type_and_value_imports(self):
        self.write("src/types.ts", "export interface User { id: string }\nexport type Id = string;\n")
        self.write("src/runtime.ts", "export function load() { return 1; }\n")
        self.write(
            "src/app.ts",
            "import type { User } from './types';\n"
            "import { type Id } from './types';\n"
            "import { load } from './runtime';\n"
            "import { type User, load as loadAgain } from './runtime';\n"
            "export type { User } from './types';\n",
        )
        result = analyze(self.root)
        edges = {(edge["source"], edge["target"]): edge for edge in result["edges"]}
        type_edge = edges[("src/app.ts", "src/types.ts")]
        value_edge = edges[("src/app.ts", "src/runtime.ts")]
        self.assertTrue(type_edge["type_only"])
        self.assertEqual(type_edge["kinds"], ["export", "import"])
        self.assertIn("import type", type_edge["type_kinds"])
        self.assertIn("export type", type_edge["type_kinds"])
        self.assertFalse(value_edge["type_only"])
        self.assertEqual(result["stats"]["type_dependencies"], 1)
        self.assertEqual(result["schema_version"], 1)
        self.assertIn("cycles", result)
        self.assertIn("summary", result)

    def test_default_import_named_type_is_runtime(self):
        self.write("src/dep.ts", "const type = 1;\nexport default type;\n")
        self.write("src/app.ts", "import type from './dep';\n")
        result = analyze(self.root)
        self.assertEqual(len(result["edges"]), 1)
        self.assertFalse(result["edges"][0]["type_only"])
        self.assertEqual(result["edges"][0]["kinds"], ["import"])

    def test_type_only_and_runtime_cycles(self):
        self.write("types/a.ts", "import type { B } from './b';\nexport type A = B;\n")
        self.write("types/b.ts", "import type { A } from './a';\nexport type B = A;\n")
        self.write("runtime/a.ts", "import { b } from './b';\nexport const a = 1;\n")
        self.write("runtime/b.ts", "import { a } from './a';\nexport const b = 2;\n")
        self.write("mixed/a.ts", "import { b } from './b';\nexport const a = 1;\n")
        self.write("mixed/b.ts", "import type { A } from './a';\nexport type B = A;\n")
        result = analyze(self.root)
        groups = {tuple(group["files"]): group["kind"] for group in result["cycle_groups"]}
        self.assertEqual(groups[("types/a.ts", "types/b.ts")], "type")
        self.assertEqual(groups[("runtime/a.ts", "runtime/b.ts")], "runtime")
        self.assertEqual(groups[("mixed/a.ts", "mixed/b.ts")], "type")
        self.assertEqual(result["cycles"], [group["files"] for group in result["cycle_groups"]])
        self.assertEqual(result["runtime_cycles"], [["runtime/a.ts", "runtime/b.ts"]])
        nodes = {node["id"]: node for node in result["nodes"]}
        self.assertEqual(nodes["types/a.ts"]["cycle_kind"], "type")
        self.assertEqual(nodes["runtime/a.ts"]["cycle_kind"], "runtime")
        self.assertIsNone(nodes["types/a.ts"]["runtime_cycle"])
        self.assertEqual(nodes["runtime/a.ts"]["runtime_cycle"], 1)
        self.assertEqual(result["stats"]["cycles"], 3)
        self.assertEqual(result["stats"]["runtime_cycles"], 1)
        self.assertEqual(result["stats"]["type_cycles"], 2)

    def test_file_roles_and_summary(self):
        self.write("src/core.ts", "export const core = 1;\n")
        self.write("src/app.ts", "import { core } from './core';\n")
        self.write("src/util.ts", "import { core } from './core';\n")
        self.write("tests/app.test.ts", "import { core } from '../src/core';\n")
        self.write("vite.config.ts", "export default {};\n")
        self.write("src/lonely.ts", "export const lonely = 1;\n")
        result = analyze(self.root)
        nodes = {node["id"]: node for node in result["nodes"]}
        self.assertTrue(nodes["tests/app.test.ts"]["is_test"])
        self.assertTrue(nodes["vite.config.ts"]["is_config"])
        self.assertFalse(nodes["src/core.ts"]["is_test"])
        self.assertEqual(nodes["src/core.ts"]["directory"], "src")
        self.assertEqual(result["summary"]["top_incoming"][0]["id"], "src/core.ts")
        self.assertEqual(result["summary"]["top_incoming"][0]["in_degree"], 3)
        self.assertIn("src/lonely.ts", result["summary"]["isolated"])
        self.assertIn("vite.config.ts", result["summary"]["isolated"])
        self.assertIn("not a quality score", result["summary"]["explanations"]["top_incoming"])
        self.assertIn("not proof of a runtime error", result["summary"]["explanations"]["cycles"])
        self.assertEqual(result["stats"]["files"], 6)
        self.assertEqual(len(result["nodes"]), 6)

    def test_classify_file_helpers(self):
        self.assertEqual(classify_file("pkg/test_mod.py"), (True, False))
        self.assertEqual(classify_file("web/app.spec.ts"), (True, False))
        self.assertEqual(classify_file("jest.config.js"), (False, True))
        self.assertEqual(classify_file(".eslintrc.js"), (False, True))
        self.assertEqual(classify_file("src/settings.py"), (False, True))
        self.assertEqual(classify_file("src/main.py"), (False, False))


if __name__ == "__main__":
    unittest.main()
