import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repotrellis.analyzer import analyze
from repotrellis.languages.javascript import parse

TREE = parse("", "empty.ts").parser == "tree-sitter"


class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, path, source=""):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source, encoding="utf8")

    def test_paths(self):
        self.write("pkg/tsconfig.json", '''{
          // JSONC
          "compilerOptions": {"baseUrl":"src","paths":{"@/*":["missing/*","*"],"@/lib":["tools"],},},
        }''')
        self.write("pkg/app.ts", """import type {T} from '@/lib';
            import {type A, b} from '@/tools/index.js';
            import 'util'; import '@/missing'; import './sub.mjs';""")
        for name in ["src/tools/index.ts", "src/lib.ts", "src/util.ts", "sub.mts"]:
            self.write("pkg/"+name)
        data = analyze(self.root)
        self.assertEqual(data["nodes"][0]["unresolved"], ["@/missing"])
        self.assertEqual([e["target"] for e in data["edges"]],
                         ["pkg/src/tools/index.ts", "pkg/src/util.ts", "pkg/sub.mts"])
        edge = data["edges"][0]
        self.assertEqual((edge["count"], edge["type_only"], edge["mixed"]), (2, False, True))

    def test_ambiguous(self):
        self.write("main.js", "require('./x')")
        self.write("x.js")
        self.write("x.ts")
        data = analyze(self.root)
        self.assertTrue(any("Ambiguous" in d["message"] for d in data["diagnostics"]))
        self.assertEqual(len(data["edges"]), 1)

    def test_fallback(self):
        self.write("main.jsx", "import './x'")
        with patch("repotrellis.languages.trees.parse_tree", side_effect=ImportError):
            data = analyze(self.root)
        self.assertEqual(data["nodes"][0]["parser"], "lexical")
        self.assertTrue(any("Lexical" in d["message"] for d in data["diagnostics"]))

    @unittest.skipUnless(TREE, "Install syntax extra")
    def test_tree(self):
        code = """interface I { run(): void }
enum E { V }
type T = import('./t').T
class Page { async run() { return <p/> } }
const f = async () => import('./lazy');
function g() { require('./q'); }
const regex = /require('fake')/;
import {type A, b} from './b';
export type * from './e';"""
        syntax = parse(code, "app.tsx")
        self.assertEqual(syntax.issues, [])
        self.assertEqual([r.module for r in syntax.imports], ["./t","./lazy","./q","./b","./e"])
        self.assertTrue(syntax.imports[0].type_only and syntax.imports[-1].type_only)
        self.assertTrue(syntax.imports[3].mixed)
        self.assertEqual([s.qualified for s in syntax.symbols],
                         ["I","I.run","E","T","Page","Page.run","f","g"])
        self.assertEqual(syntax.symbols[5].kind, "async method")
        self.assertEqual(syntax.symbols[6].kind, "async arrow")
        self.assertEqual((syntax.imports[1].line,syntax.imports[1].column), (5,23))

    @unittest.skipUnless(TREE, "Install syntax extra")
    def test_ranges_and_errors(self):
        for ext in ("js", "jsx", "ts", "tsx"):
            source = "/*я*/ import './x';"
            parsed = parse(source, "a."+ext)
            self.assertEqual(parsed.parser, "tree-sitter")
            ref, = parsed.imports
            self.assertEqual((ref.column, ref.end_column), (8, len(source.encode())+1))
        self.write("x.jsx", "export const View = () => <div/>;")
        self.write("broken.ts", "import './x'; const z = ;")
        report = analyze(self.root)
        self.assertTrue(report["nodes"][0]["parse_error"])
        self.assertEqual(report["edges"][0]["target"], "x.jsx")
        self.assertIsNone(report["nodes"][1]["parse_error"])

    @unittest.skipUnless(TREE, "Install syntax extra")
    def test_reference_project(self):
        data = analyze(Path(__file__).parent / "fixtures" / "aliases")
        self.assertEqual(data["stats"]["dependencies"], 3)
        self.assertEqual(data["stats"]["symbols"], 6)
        self.assertEqual([d["path"] for d in data["diagnostics"]], ["broken.ts"])
        self.assertEqual(data["nodes"][0]["external"], [])
        self.assertTrue(any(e["mixed"] for e in data["edges"]))
