import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from xenoravel import files
from xenoravel.analyzer import analyze
from xenoravel.languages.javascript import lexical, parse


class Stability(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf8")

    def test_alias_cycles_and_rescan(self):
        self.write("tsconfig.json", '{"compilerOptions":{"paths":{"@/*":["src/*"],"@/b":["b"]}}}')
        self.write("src/b.ts", "")
        self.write("a.ts", "import {\n type T,\n value as V\n} from '@/b';")
        self.write("b.ts", "import './a'; import type {C} from './c';")
        self.write("c.ts", "import('./a'); import('./' + id)")
        data = analyze(self.root)
        self.assertEqual(data["cycles"], [["a.ts", "b.ts", "c.ts"]])
        self.assertEqual(data["runtime_cycles"], [["a.ts", "b.ts"]])
        self.assertEqual([(e["source"], e["target"], e["type_only"]) for e in data["edges"]],
                         [("a.ts", "b.ts", False), ("b.ts", "a.ts", False),
                          ("b.ts", "c.ts", True), ("c.ts", "a.ts", False)])
        self.assertTrue(data["edges"][0]["mixed"])
        self.write("a.ts", "")
        self.assertEqual(analyze(self.root)["cycles"], [])

    def test_incompatible_grammar(self):
        self.write("a.ts", "import './b'")
        self.write("b.ts", "")
        with patch("xenoravel.languages.trees.parse_tree", side_effect=TypeError("ABI mismatch")):
            report = analyze(self.root)
        self.assertEqual(len(report["edges"]), 1)
        warning, = report["diagnostics"]
        for value in ("ABI mismatch", "xenoravel doctor", "pip install"):
            self.assertIn(value, warning["message"])

    def test_lexical_loader(self):
        call = "require('./lib');"
        self.assertEqual(len(lexical(call, "a.js").imports), 1)
        for source in ("require=other;" + call, call + "function require(){}",
                       "function run(require){" + call + "}"):
            self.assertFalse(lexical(source, "a.js").imports)

    def test_lexical(self):
        code = """// require('fake')
const text = "import('fake')";
import {type T, x} from 'real';
export {type T} from 'typed';
import(name); import('lazy');"""
        self.assertEqual([(r.module, r.type_only, r.mixed) for r in lexical(code, "a.ts").imports],
                         [("real", False, True), ("typed", True, False), ("lazy", False, False)])

    @unittest.skipUnless(parse("", "a.ts").parser == "tree-sitter", "requires TS grammar")
    def test_nested_and_unicode(self):
        prefix = "/*🗺é*/ "
        code = prefix + """class Box { constructor(){ function nested(){
class Inner { field = () => 0 }
} } run(){} }
type T = import('./x').T;
import('./x'); const broken = ;"""
        parsed = parse(code, "a.ts")
        self.assertTrue(parsed.issues)
        self.assertEqual(parsed.symbols[0].column, len(prefix.encode()) + 1)
        self.assertEqual([s.qualified for s in parsed.symbols[:6]],
                         ["Box", "Box.constructor", "Box.constructor.nested",
                          "Box.constructor.nested.Inner", "Box.constructor.nested.Inner.field", "Box.run"])
        self.assertEqual([(i.line, i.type_only) for i in parsed.imports], [(4, True), (5, False)])

    def test_limits(self):
        self.write("a.py", " " * files.MAX_BYTES)
        self.assertEqual(len(files.read_source(self.root / "a.py")), files.MAX_BYTES)
        self.write("a.py", " " * (files.MAX_BYTES + 1))
        self.assertIn("1 MiB", analyze(self.root)["nodes"][0]["parse_error"])
        with patch.object(files, "read_source", side_effect=PermissionError("denied")):
            self.assertEqual(analyze(self.root)["nodes"][0]["parse_error"], "denied")

    def test_paths(self):
        with self.assertRaises(ValueError):
            analyze(" ")
        with self.assertRaises(OSError):
            analyze(self.root / "missing")
        with patch.object(Path, "lstat", return_value=SimpleNamespace(st_mode=0, st_file_attributes=1024)):
            self.assertTrue(files._linked(self.root))

    def test_no_execution(self):
        self.write("main.py", "raise Exception('never run')")
        self.write("app.js", "throw new Error('never run')")
        self.assertEqual(analyze(self.root)["stats"]["languages"], {"JavaScript": 1, "Python": 1})

