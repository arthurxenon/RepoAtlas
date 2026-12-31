import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from repotrellis.analyzer import analyze, analyze_symbols


class SymbolTests(unittest.TestCase):
    def scan(self, **files):
        with TemporaryDirectory() as directory:
            for path, source in files.items():
                f = Path(directory, path)
                f.parent.mkdir(exist_ok=True)
                f.write_text(source, encoding="utf8")
            report = analyze_symbols(directory)
            self.index = report.pop("symbol_index")
            self.report = report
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
        for uid in r["targets"]:
            symbol = self.symbols[uid]
            self.assertTrue(uid.startswith(f"{symbol['file']}#{symbol['line']}:{symbol['column']}:"))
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


class ReleaseResolution(unittest.TestCase):
    scan = SymbolTests.scan
    expect = SymbolTests.expect

    def test_member_names(self):
        for path in ("x.js", "x.ts"):
            for source in ("function main(){ const obj = { hidden() {} }; hidden(); }",
                           "const obj = { hidden() {} }; hidden();",
                           "class C { hidden() {} field = hidden(); }"):
                with self.subTest(path=path, source=source):
                    self.scan(**{path: "function hidden() {}\n" + source})
                    self.expect(path, "hidden", "resolved", (path, "hidden", 1))

    def test_inner_class(self):
        for path in ("x.js", "x.ts"):
            with self.subTest(path=path):
                self.scan(**{path: "function Inner() {}\nconst C = class Inner {"
                             " method(){ return new Inner() } };\nInner();"})
                self.expect(path, "Inner", "resolved", (path, "C", 2), kind="new")
                self.expect(path, "Inner", "resolved", (path, "Inner", 1))

    def test_barrels(self):
        for clause, targets in [
            ("type *", []), ("type { f }", []), ("{ type f }", []),
            ("*", [("a.ts", "f", 1)]), ("{ f, type T }", [("a.ts", "f", 1)]),
            ("type * from './a'; export *", [("b.ts", "f", 1)]),
            ("* from './a'; export *", [("a.ts", "f", 1), ("b.ts", "f", 1)])]:
            with self.subTest(clause=clause):
                module = "b" if ";" in clause else "a"
                self.scan(**{"a.ts": "export function f(){} export interface T {}",
                             "b.ts": "export function f(){}",
                             "mid.ts": f"export {clause} from './{module}';",
                             "bar.ts": "export * from './mid';",
                             "use.ts": "import { f } from './bar'; f();"})
                self.expect("use.ts", "f", ["unresolved", "resolved", "candidate"][len(targets)], *targets)

    def test_default(self):
        for expr, name in [("()=>1", None), ("((()=>1))", None), ("function named(){}", "named")]:
            with self.subTest(expr=expr):
                self.scan(**{"a.ts": "export default " + expr + ";",
                             "use.ts": "import run from './a'; run();"})
                symbol, = [s for s in self.symbols.values() if s["file"] == "a.ts"]
                self.expect("use.ts", "run", "resolved", ("a.ts", name or symbol["qualified"], 1))

    def test_root_package(self):
        self.scan(**{"__init__.py": "", "lib.py": "def f(): pass",
                     "use.py": "from .lib import f\nf()\nfrom ..lib import f as g\ng()"})
        self.expect("use.py", "f", "resolved", ("lib.py", "f", 1))
        self.expect("use.py", "g", "unresolved")

    def test_explicit_submodule(self):
        self.scan(**{"pkg/__init__.py": "def f(): pass", "pkg/f.py": "def g(): pass",
                     "use.py": "import pkg.f as mod\nmod.g()\nfrom pkg import f\nf()\nf.g()"})
        self.expect("use.py", "mod.g", "resolved", ("pkg/f.py", "g", 1))
        self.expect("use.py", "f", "unresolved")
        self.expect("use.py", "f.g", "unresolved")

    def test_collision(self):
        for init, target in [("def f(): pass", "pkg/__init__.py"),
                             ("from .lib import f", "pkg/lib.py"), ("", None),
                             ("if flag: from .lib import f", "dynamic"),
                             ("def __getattr__(name): return lambda: None", "dynamic")]:
            with self.subTest(init=init):
                self.scan(**{"pkg/__init__.py": init, "pkg/f.py": "def g(): pass",
                             "pkg/lib.py": "def f(): pass", "use.py": "from pkg import f\nf()\nf.g()"})
                if target and target != "dynamic":
                    self.expect("use.py", "f", "resolved", (target, "f", 1))
                    node = next(n for n in self.report["nodes"] if n["id"] == "use.py")
                    self.assertEqual(node["imports"][0]["target"], "pkg/__init__.py")
                    self.assertEqual([c["target"] for c in node["calls"]],
                                     [{"file": target, "symbol": "f"}, None])
                if target:
                    self.expect("use.py", "f.g", "unresolved")
                else:
                    self.expect("use.py", "f.g", "resolved", ("pkg/f.py", "g", 1))

    def test_initializer_self_import_order(self):
        package, child = "pkg/__init__.py", "pkg/f.py"
        for source, target in [
            ("def f(): pass\nfrom . import f\nf()", package),
            ("from . import f\nf.g()", child),
            ("from . import f\ndef f(): pass", child),
            ("if flag:\n    def f(): pass\nfrom . import f", None),
        ]:
            with self.subTest(source=source):
                self.scan(**{package: source, child: "def g(): pass"})
                node = next(n for n in self.report["nodes"] if n["id"] == package)
                edges = [(e["source"], e["target"]) for e in self.report["edges"]]
                self.assertEqual(edges, [(package, child)] if target == child else [])
                self.assertEqual(node["imports"][0]["target"], target)
                if target == package:
                    self.assertEqual(node["calls"][0]["target"], {"file": package, "symbol": "f"})
                elif source.endswith("f.g()"):
                    self.expect(package, "f.g", "resolved", (child, "g", 1))
