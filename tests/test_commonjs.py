import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from xenoravel.symbol_api import Snapshot
from xenoravel.analyzer import analyze, analyze_symbols


class CommonJSTests(unittest.TestCase):
    def scan(self, files):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name, source in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf8")
        self.root = root.resolve()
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

    def test_replaced_loader(self):
        use = "const x = require('./lib'); x.f();"
        for source in ("require = () => ({});" + use, use + "function require() {}",
                       use + "var require;", "function run(require) {" + use + "}",
                       "{" + use + "let require;}", "({require} = obj);" + use,
                       "function run() {if (flag) {var require;}" + use + "}"):
            with self.subTest(source=source):
                self.scan({"main.js": source, "lib.js": "function f(){} exports.f=f"})
                self.assertFalse(self.report["edges"])
                self.call("main.js", "x.f", "unresolved")

    def test_loader_local_to_block(self):
        self.scan({"lib.js": "function f(){} exports.f=f",
                   "main.js": "{let require; require=other; const y=require('./lib'); y.f();}"
                              "const x=require('./lib'); x.f()"})
        self.assertTrue(self.edge("main.js", "lib.js"))
        self.call("main.js", "x.f", "resolved", ("lib.js", "f"))
        self.call("main.js", "y.f", "unresolved")

    def test_exports_detached_or_uncertain(self):
        for body in ("exports={f}", "exports.f=f; module.exports={}",
                     "module.exports={}; exports.f=f", "exports={}; exports.f=f",
                     "if(flag) exports.f=f", "exports.f=f; if(flag) module.exports={}",
                     "exports.f=f; exports.f=unknown()", "exports.f=f; delete exports.f",
                     "module.exports={f}; module.exports[key]=other",
                     "if(flag) module.exports={}; module.exports.f=f; exports.f=other",
                     "function reset(){module.exports={}} exports.f=f; reset()",
                     "exports.f=f; exports=module.exports; exports.f=other"):
            with self.subTest(body=body):
                self.scan({"lib.js": "function f(){} " + body,
                           "main.js": "const x=require('./lib'); x.f()"})
                self.call("main.js", "x.f", "unresolved")

    def test_public_object_after_replacement(self):
        self.scan({"lib.js": "function f(){} function g(){} exports.f=f;"
                             "module.exports={f:g}; exports.f=f; module.exports.g=g",
                   "main.js": "const x=require('./lib'); x.f(); x.g()"})
        for name in ("x.f", "x.g"):
            self.call("main.js", name, "resolved", ("lib.js", "g"))

    def test_default_property_is_not_module_value(self):
        self.scan({"lib.js": "function f(){} exports.default=f",
                   "main.js": "const x=require('./lib'); x(); x.default()"})
        self.call("main.js", "x", "unresolved")
        self.call("main.js", "x.default", "resolved", ("lib.js", "f"))

    def test_direct_expression(self):
        for expr in ("function(){return 42}", "()=>42", "function named(){}"):
            with self.subTest(expr=expr):
                self.scan({"lib.js": "module.exports=" + expr,
                           "main.js": "const x=require('./lib'); x()"})
                self.call("main.js", "x", "resolved")
                target, = [s for s in self.symbols.values() if "default" in s["exports"]]
                self.assertEqual(target["file"], "lib.js")
                self.assertIn(target["kind"], ("function", "arrow"))

    def test_js_require_priority(self):
        self.scan({"lib.js": "function f(){} exports.f=f", "lib.ts": "export function f(){}",
                   "main.js": "const x=require('./lib'); x.f()",
                   "main.ts": "const x=require('./lib'); x.f()"})
        self.assertTrue(self.edge("main.js", "lib.js"))
        self.assertTrue(self.edge("main.ts", "lib.ts"))
        self.call("main.js", "x.f", "resolved", ("lib.js", "f"))
        self.call("main.ts", "x.f", "unresolved")

    def test_require_with_configured_paths(self):
        self.scan({"tsconfig.json": '{"compilerOptions":{"baseUrl":".","paths":{"alias":["src/lib"]}}}',
                   "src/lib.js": "function f(){} exports.f=f", "src/lib.ts": "export function f(){}",
                   "main.js": "const x=require('alias'); x.f()",
                   "other.js": "import {f} from 'alias'; f()"})
        self.assertTrue(self.edge("main.js", "src/lib.js"))
        self.call("main.js", "x.f", "resolved", ("src/lib.js", "f"))
        self.assertTrue(self.edge("other.js", "src/lib.ts"))

    def test_impact_without_candidates(self):
        for prefix, suffix, expected in (("", "", True), ("require=other;", "", False),
                                         ("", "; module.exports={}", False)):
            self.scan({"main.js": prefix + "const x=require('./lib'); function run(){x.f()}",
                       "lib.js": "function f(){} exports.f=f" + suffix})
            snap = Snapshot(self.root, 100)
            run, = [s["id"] for s in snap.rows if s["name"] == "run"]
            result = snap.analysis.query(run, direction="downstream", candidates=False)
            self.assertEqual("lib.js" in result["files"], expected)

    def test_alias_exports_resolve(self):
        for body in ("exports.f=f; module.exports=exports",
                     "module.exports=exports; exports.f=f",
                     "exports=module.exports; exports.f=f",
                     "module.exports=exports={f}",
                     "exports=module.exports={f}",
                     "exports.f=f; module.exports=module.exports",
                     "exports.f=f; module.exports={}; module.exports=exports",
                     "exports.f=f; module.exports={f:g}; module.exports=exports"):
            with self.subTest(body=body):
                self.scan({"lib.js": "function f(){} function g(){} " + body,
                           "main.js": "const x=require('./lib'); x.f()"})
                self.call("main.js", "x.f", "resolved", ("lib.js", "f"))

    def test_alias_exports_stay_conservative(self):
        for body in ("exports.f=f; exports={f:g}",
                     "exports.f=f; module.exports={f:g}",
                     "module.exports={}; exports.f=f",
                     "exports.f=f; if(flag) module.exports=exports",
                     "function reset(){ module.exports=exports } exports.f=f",
                     "exports.f=f; module.exports=unknown()",
                     "module.exports=function(){}; module.exports=exports;"):
            with self.subTest(body=body):
                self.scan({"lib.js": "function f(){} function g(){} " + body,
                           "main.js": "const x=require('./lib'); x.f()"})
                if body == "exports.f=f; module.exports={f:g}":
                    self.call("main.js", "x.f", "resolved", ("lib.js", "g"))
                elif body == "exports.f=f; exports={f:g}":
                    self.call("main.js", "x.f", "resolved", ("lib.js", "f"))
                else:
                    self.call("main.js", "x.f", "unresolved")
