import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from repoatlas.analyzer import analyze, analyze_symbols


class SymbolTests(unittest.TestCase):
    def scan(self, **files):
        with TemporaryDirectory() as directory:
            for path, source in files.items():
                f = Path(directory, path)
                f.parent.mkdir(exist_ok=True)
                f.write_text(source, encoding="utf8")
            report = analyze_symbols(directory)
            self.index = report.pop("symbol_index")
            self.assertEqual(report, analyze(directory))
            self.assertEqual(self.index, analyze_symbols(directory)["symbol_index"])
            json.dumps(self.index)
        self.symbols = {s["id"]: s for s in self.index["symbols"]}
        self.assertEqual(len(self.symbols), len(self.index["symbols"]))

    def expect(self, path, name, status, *targets, kind="call", line=None):
        matches = [r for r in self.index["references"]
                   if r["file"] == path and r["name"] == name and r["kind"] == kind
                   and (line is None or r["line"] == line)]
        self.assertEqual(len(matches), 1, matches)
        r = matches[0]
        self.assertEqual(r["status"], status, r)
        self.assertCountEqual([(self.symbols[i]["file"], self.symbols[i]["qualified"],
                                self.symbols[i]["line"]) for i in r["targets"]], targets)

    def test_module_attribute_reassigned(self):
        self.scan(**{"a.py": "def f(): pass", "b.py": "import a as m\nm.f = replacement\nm.f()"})
        self.expect("b.py", "m.f", "candidate", ("a.py", "f", 1))

    def test_class_called_without_new(self):
        self.scan(**{"a.ts": "export class C {} C(); new C();"})
        self.expect("a.ts", "C", "unresolved")
        self.expect("a.ts", "C", "resolved", ("a.ts", "C", 1), kind="new")

    def test_python_alias_and_reexport(self):
        self.scan(**{"a.py": "def f(): pass", "b.py": "def f(): pass",
                     "api.py": "from b import f as run",
                     "use.py": "from api import run as go\ngo()\nx = go"})
        self.expect("use.py", "go", "resolved", ("b.py", "f", 1))
        self.expect("use.py", "go", "resolved", ("b.py", "f", 1), kind="read")

    def test_python_lexical(self):
        self.scan(**{"a.py": "def f(): pass", "b.py": """from a import f
def outer():
    def f(): pass
    def inner():
        nonlocal f
        f()
    def other():
        global f
        f()
    def opaque(f):
        f()
"""})
        self.expect("b.py", "f", "resolved", ("b.py", "outer.f", 3), line=6)
        self.expect("b.py", "f", "resolved", ("a.py", "f", 1), line=9)
        self.expect("b.py", "f", "unresolved", line=11)

    def test_python_methods(self):
        self.scan(**{"a.py": """class A: pass
class B(A):
    def f(self): pass
    def run(self): self.f()
"""})
        self.expect("a.py", "A", "resolved", ("a.py", "A", 1), kind="inherits")
        self.expect("a.py", "self.f", "candidate", ("a.py", "B.f", 3))

    def test_python_mutation_dynamic_and_invalid(self):
        self.scan(**{"bad.py": "def :", "x.py": """def f(): pass
f = unknown
f()
getattr(obj, key)()
"""})
        self.assertEqual(self.index["skipped"], ["bad.py"])
        self.expect("x.py", "f", "candidate", ("x.py", "f", 1))
        self.expect("x.py", "<dynamic>", "unresolved")

    def test_js_namespace_and_block(self):
        self.scan(**{"a.js": "export const f = () => 1;",
                     "b.ts": "export {f as g} from './a';",
                     "use.ts": """import * as api from './b';
api.g();
{ const api = opaque; api.g(); }
"""})
        self.expect("use.ts", "api.g", "resolved", ("a.js", "f", 1), line=2)
        self.expect("use.ts", "api.g", "unresolved", line=3)

    def test_js_alias_default_and_shadow(self):
        self.scan(**{"a.js": "export default class C {}\nexport function f() {}",
                     "use.js": """import C, {f as run} from './a';
new C(); run();
function test(run) {run();}
{const run = () => 1; run();}
"""})
        self.expect("use.js", "C", "resolved", ("a.js", "C", 1), kind="new")
        self.expect("use.js", "run", "resolved", ("a.js", "f", 2), line=2)
        self.expect("use.js", "run", "unresolved", line=3)
        self.expect("use.js", "run", "resolved", ("use.js", "run", 4), line=4)

    def test_this_and_inheritance(self):
        for path in ("a.js", "a.ts"):
            with self.subTest(path):
                self.scan(**{path: """class A {}
class B extends A {
  constructor(){this.run()}
  run(){ const f = () => this.other(); }
  other(){}
}"""})
                self.expect(path, "A", "resolved", (path, "A", 1), kind="inherits")
                self.expect(path, "this.run", "candidate", (path, "B.run", 4))
                self.expect(path, "this.other", "candidate", (path, "B.other", 5))

    def test_overloads(self):
        self.scan(**{"a.ts": """export function f(x: string): string;
export function f(x: number): number;
export function f(x: any){return x}
""", "b.ts": "import {f} from './a'; f(1)"})
        self.expect("b.ts", "f", "candidate", *(("a.ts", "f", i) for i in (1, 2, 3)))

    def test_js_dynamic(self):
        self.scan(**{"x.js": "let f = () => 1; f = other; f(); obj[key](); import(path);",
                     "bad.ts": "function ("})
        self.assertEqual(self.index["skipped"], ["bad.ts"])
        self.expect("x.js", "f", "candidate", ("x.js", "f", 1))
        dynamic = [r for r in self.index["references"] if r["name"] == "<dynamic>"]
        self.assertEqual([(r["status"], r["targets"]) for r in dynamic],
                         [("unresolved", []), ("unresolved", [])])

    def test_submodule_and_repeated_declarations(self):
        self.scan(**{"pkg/__init__.py": "", "pkg/mod.py": "def f(): pass\ndef f(): pass",
                     "pkg/use.py": "from . import mod as m\nm.f()"})
        self.expect("pkg/use.py", "m.f", "candidate", ("pkg/mod.py", "f", 1),
                    ("pkg/mod.py", "f", 2))

    def test_ambiguous_module(self):
        self.scan(**{"a.ts": "export function f() {}", "a.js": "export function f() {}",
                     "use.ts": "import {f} from './a'; f()"})
        self.expect("use.ts", "f", "unresolved")

    def test_export_cycle(self):
        self.scan(**{"a.ts": "export * from './b'", "b.ts": "export * from './a'",
                     "use.ts": "import {f} from './a'; f()"})
        self.expect("use.ts", "f", "unresolved")

    def test_interface_and_loop(self):
        self.scan(**{"a.ts": """interface Base {}
interface Derived extends Base {}
function f() {}
for (let f of arr) f();
f();
"""})
        self.expect("a.ts", "Base", "resolved", ("a.ts", "Base", 1), kind="extends_type")
        self.expect("a.ts", "f", "unresolved", line=4)
        self.expect("a.ts", "f", "resolved", ("a.ts", "f", 3), line=5)

    def test_type_import_cannot_call(self):
        self.scan(**{"a.ts": "export function f() {}",
                     "use.ts": "import type {f} from './a'; f()"})
        self.expect("use.ts", "f", "unresolved")

    def test_class_field_and_function_boundary(self):
        self.scan(**{"x.ts": """class C {
    run = () => this.work()
    work() { function detached(){ this.run() } }
    start() { this.run() }
}"""})
        self.expect("x.ts", "this.work", "candidate", ("x.ts", "C.work", 3))
        self.expect("x.ts", "this.run", "unresolved", line=3)
        self.expect("x.ts", "this.run", "candidate", ("x.ts", "C.run", 2), line=4)

    def test_python_class_is_not_closure(self):
        self.scan(**{"u.py": """def f(): pass
class C:
    def f(self): pass
    def run(self):
        f()
        self = other
        self.f()
"""})
        self.expect("u.py", "f", "resolved", ("u.py", "f", 1))
        self.expect("u.py", "self.f", "unresolved")

    def test_star_ambiguity(self):
        self.scan(**{"a.js": "export function f() {}",
                     "b.js": "export function f() {}",
                     "api.js": "export * from './a'; export * from './b'",
                     "use.js": "import {f} from './api'; f()"})
        self.expect("use.js", "f", "candidate", ("a.js", "f", 1), ("b.js", "f", 1))

    def test_dotted_import(self):
        self.scan(**{"pkg/lib.py": "def f(): pass",
                     "use.py": "import pkg.lib\npkg.lib.f()\npkg.f()"})
        self.expect("use.py", "pkg.lib.f", "resolved", ("pkg/lib.py", "f", 1))
        self.expect("use.py", "pkg.f", "unresolved")
