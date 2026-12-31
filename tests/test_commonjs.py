import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from repotrellis.analyzer import analyze, analyze_symbols


class CommonJSTests(unittest.TestCase):
    def scan(self, files):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name, source in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf8")
        self.report = analyze(root)
        self.index = analyze_symbols(root)["symbol_index"]
        self.symbols = {s["id"]: s for s in self.index["symbols"]}
        return self.report

    def edge(self, source, target):
        return any(e["source"] == source and e["target"] == target for e in self.report["edges"])

    def call(self, path, name, status, target=None):
        matches = [r for r in self.index["references"]
                   if r["file"] == path and r["name"] == name and r["kind"] == "call"]
        self.assertEqual(len(matches), 1, matches)
        ref = matches[0]
        self.assertEqual(ref["status"], status, ref)
        if target:
            got = [(self.symbols[i]["file"], self.symbols[i]["qualified"]) for i in ref["targets"]]
            self.assertEqual(got, [target])

    def test_require_relative_file_and_member(self):
        self.scan({
            "lib.js": "function greet() {}\nmodule.exports = { greet }\n",
            "main.js": "const lib = require('./lib')\nlib.greet()\n",
        })
        self.assertTrue(self.edge("main.js", "lib.js"))
        self.call("main.js", "lib.greet", "resolved", ("lib.js", "greet"))

    def test_require_parent_and_index(self):
        self.scan({
            "index.js": "function greet() {}\nmodule.exports = { greet }\n",
            "src/main.js": "const lib = require('..')\nlib.greet()\n",
            "pkg/nested/app.js": "require('../..')\n",
        })
        self.assertTrue(self.edge("src/main.js", "index.js"))
        self.assertTrue(self.edge("pkg/nested/app.js", "index.js"))
        self.call("src/main.js", "lib.greet", "resolved", ("index.js", "greet"))

    def test_require_directory_index(self):
        self.scan({
            "lib/index.js": "function greet() {}\nexports.greet = greet\n",
            "main.js": "const { greet } = require('./lib')\ngreet()\n",
        })
        self.assertTrue(self.edge("main.js", "lib/index.js"))
        self.call("main.js", "greet", "resolved", ("lib/index.js", "greet"))

    def test_package_main_precedes_index(self):
        self.scan({
            "pkg/package.json": '{"main":"entry.js"}',
            "pkg/entry.js": "function greet() {}\nmodule.exports = { greet }\n",
            "pkg/index.js": "function other() {}\nmodule.exports = { other }\n",
            "main.js": "const lib = require('./pkg')\nlib.greet()\n",
        })
        self.assertTrue(self.edge("main.js", "pkg/entry.js"))
        self.assertFalse(self.edge("main.js", "pkg/index.js"))
        self.call("main.js", "lib.greet", "resolved", ("pkg/entry.js", "greet"))

    def test_package_main_missing_falls_back_to_index(self):
        self.scan({
            "pkg/package.json": '{"main":"missing.js"}',
            "pkg/index.js": "function greet() {}\nmodule.exports.greet = greet\n",
            "main.js": "require('./pkg')\n",
        })
        self.assertTrue(self.edge("main.js", "pkg/index.js"))

    def test_default_function_export(self):
        self.scan({
            "lib.js": "function greet() {}\nmodule.exports = greet\n",
            "main.js": "const greet = require('./lib')\ngreet()\n",
        })
        self.call("main.js", "greet", "resolved", ("lib.js", "greet"))

    def test_reexport_require(self):
        self.scan({
            "lib.js": "function greet() {}\nmodule.exports = greet\n",
            "index.js": "module.exports = require('./lib')\n",
            "main.js": "const greet = require('./index')\ngreet()\n",
        })
        self.assertTrue(self.edge("index.js", "lib.js"))
        self.call("main.js", "greet", "resolved", ("lib.js", "greet"))

    def test_destructure_alias(self):
        self.scan({
            "lib.js": "function greet() {}\nexports.greet = greet\n",
            "main.js": "const { greet: run } = require('./lib')\nrun()\n",
        })
        self.call("main.js", "run", "resolved", ("lib.js", "greet"))

    def test_dynamic_require_unresolved(self):
        self.scan({
            "lib.js": "function greet() {}\nmodule.exports = { greet }\n",
            "main.js": "const name = './lib'\nconst lib = require(name)\nlib.greet()\n",
        })
        self.assertFalse(self.report["edges"])
        self.call("main.js", "lib.greet", "unresolved")

    def test_computed_export_unresolved(self):
        self.scan({
            "lib.js": "function greet() {}\nconst key = 'greet'\nexports[key] = greet\n",
            "main.js": "const { greet } = require('./lib')\ngreet()\n",
        })
        self.call("main.js", "greet", "unresolved")

    def test_shadowed_require_does_not_bind(self):
        self.scan({
            "lib.js": "function greet() {}\nmodule.exports = { greet }\n",
            "main.js": "function require(x) { return { greet() {} } }\nconst lib = require('./lib')\nlib.greet()\n",
        })
        self.call("main.js", "lib.greet", "unresolved")

    def test_missing_parent_without_index(self):
        self.scan({
            "lib.js": "function greet() {}\n",
            "src/main.js": "require('..')\n",
        })
        self.assertFalse(self.edge("src/main.js", "lib.js"))
        node = next(n for n in self.report["nodes"] if n["id"] == "src/main.js")
        self.assertIn("..", node["unresolved"])

    def test_package_main_outside_root_ignored(self):
        self.scan({
            "pkg/package.json": '{"main":"../../outside.js"}',
            "pkg/index.js": "function greet() {}\n",
            "main.js": "require('./pkg')\n",
        })
        self.assertTrue(self.edge("main.js", "pkg/index.js"))
        self.assertFalse(any(e["target"].startswith("..") for e in self.report["edges"]))
