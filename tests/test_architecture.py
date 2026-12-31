"""Contracts independent of the end-to-end fixture assertions."""
import inspect
import json
import tempfile
import unittest
from pathlib import Path

from repotrellis import __version__, analyzer
from repotrellis.graph import build_graph, strongly_connected
from repotrellis.ir import (Call, Dependency, ImportRef, Missing, Resolution,
                          SourceFile, Symbol, Syntax, Target)
from repotrellis.languages import Analyzer, registry
from repotrellis.languages.javascript import JAVASCRIPT, TYPESCRIPT
from repotrellis.languages.python import PYTHON


def parse_links(source, path):
    # The artificial format has one root-relative target per line.
    return Syntax(imports=[
        ImportRef(line, "import", number)
        for number, line in enumerate(source.splitlines(), 1) if line
    ])


class LinkResolver:
    def __init__(self, files, diagnostics):
        self.files = files

    def resolve(self, file):
        result = Resolution()
        for ref in file.syntax.imports:
            if ref.module in self.files:
                result.dependencies.append(Dependency(file.path, ref.module, ref))
            else:
                result.missing.append(Missing(ref, ref.module))
        return result


LINKS = Analyzer("Links", (".links",), frozenset({"imports"}), parse_links, LinkResolver)


class ArchitectureTests(unittest.TestCase):
    def test_python_ir_and_binding(self):
        syntax = PYTHON.parse("from .lib import run as go\ngo()\nunknown()", "pkg/app.py")
        self.assertEqual(syntax.calls, [Call("<module>", "go", 2), Call("<module>", "unknown", 3)])
        ref, = syntax.imports
        self.assertEqual(ref, ImportRef("lib", "from import", 1, name="run", alias="go", level=1))
        app = SourceFile("pkg/app.py", "Python", "pkg.app", syntax=syntax)
        lib = SourceFile("pkg/lib.py", "Python", "pkg.lib",
                         syntax=PYTHON.parse("def run(): pass", "pkg/lib.py"))
        self.assertEqual(lib.syntax.symbols, [Symbol("run", "run", "function", 1, 1, 1)])
        result = PYTHON.resolver({app.path: app, lib.path: lib}, []).resolve(app)
        self.assertEqual(result.dependencies, [Dependency(app.path, lib.path, ref)])
        self.assertEqual(result.targets, {syntax.calls[0]: Target(lib.path, "run")})
        self.assertIs(result.dependencies[0].ref, ref)

    def test_ts_reference_categories(self):
        syntax = TYPESCRIPT.parse("export type {X} from './x';\nimport 'ext';", "a.ts")
        self.assertEqual(syntax.imports[0], ImportRef("./x", "export", 1, type_only=True))
        file = SourceFile("a.ts", "TypeScript", "a.ts", syntax=syntax)
        result = TYPESCRIPT.resolver({file.path: file}, []).resolve(file)
        self.assertEqual(result.missing, [Missing(syntax.imports[0], "./x"),
                                          Missing(syntax.imports[1], "ext", external=True)])
        self.assertEqual(syntax.calls, [])

    def test_registry(self):
        engines = registry(analyzer.BUILTINS)
        self.assertIn("calls", engines[".py"].capabilities)
        self.assertNotIn("calls", JAVASCRIPT.capabilities)
        self.assertIn("type_only", engines[".tsx"].capabilities)
        with self.assertRaisesRegex(ValueError, "Duplicate extension"):
            registry((LINKS, LINKS))

    def test_test_only_analyzer(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "a.links").write_text("b.links\nmissing.links")
            Path(root, "b.links").write_text("a.links")
            Path(root, "c.py").write_text("pass")
            report = analyzer.run_analysis(root, 10, (*analyzer.BUILTINS, LINKS))
            self.assertEqual(report["runtime_cycles"], [["a.links", "b.links"]])
            self.assertEqual(report["nodes"][0]["unresolved"], ["missing.links"])
            self.assertEqual(report["stats"]["languages"], {"Links": 2, "Python": 1})
            self.assertEqual(analyzer.analyze(root)["stats"]["files"], 1)

    def test_graph_without_parser(self):
        typed = ImportRef("b", "export", 1, True)
        value = ImportRef("b", "import", 2)
        graph = build_graph("abc", [
            Dependency("a", "b", typed), Dependency("a", "b", value),
            Dependency("b", "a", ImportRef("a", "import", 1)),
            Dependency("b", "c", ImportRef("c", "import", 2, True)),
            Dependency("c", "b", value), Dependency("c", "c", value),
        ])
        self.assertEqual(graph.cycles, [["a", "b", "c"]])
        self.assertEqual(graph.runtime_cycles, [["a", "b"]])
        self.assertEqual(graph.vertices["a"].outgoing, 1)
        self.assertEqual(graph.vertices["b"].incoming, 2)
        self.assertEqual(graph.edges["a", "b"].count, 2)
        self.assertFalse(graph.edges["a", "b"].type_only)
        self.assertIsNone(graph.vertices["c"].runtime_cycle)
        self.assertEqual(strongly_connected(["x"], [("x", "x")]), [["x"]])

    def test_public_api(self):
        params = inspect.signature(analyzer.analyze).parameters
        self.assertEqual(list(params), ["root", "max_files"])
        self.assertEqual(params["max_files"].default, 3000)
        self.assertIs(analyzer.strongly_connected, strongly_connected)
        self.assertEqual(analyzer.classify_file("tests/foo.py"), (True, False))
        with self.assertRaises(ValueError):
            analyzer.analyze(".", max_files=0)

    def test_v012_reports(self):
        # Generated by the unmodified v0.1.2 CLI. Only root and version vary.
        base = Path(__file__).resolve().parent
        for name in ("broken", "js", "plain", "relative", "roles", "scc", "ts"):
            with self.subTest(project=name):
                root = base / "fixtures" / name
                expected = json.loads((base / "expected" / (name + ".json")).read_text(encoding="utf-8"))
                expected.update(root=str(root.resolve()), version=__version__)
                actual = analyzer.analyze(str(root))
                # Compare all legacy fields, allowing newly populated JS end ranges.
                for node in actual["nodes"]:
                    parser = node.pop("parser")
                    node.pop("imports")
                    for symbol in node["symbols"]:
                        symbol.pop("column")
                        symbol.pop("end_column")
                        if parser == "tree-sitter":
                            self.assertGreaterEqual(symbol["end_line"], symbol["line"])
                            symbol["end_line"] = None
                for edge in actual["edges"]:
                    edge.pop("mixed")
                actual["diagnostics"] = [d for d in actual["diagnostics"]
                                         if not d["message"].startswith("Tree-sitter unavailable")]
                self.assertEqual(actual, expected)
