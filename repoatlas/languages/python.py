"""AST extraction and repository-local Python name resolution."""
import ast
import io
import tokenize
from collections import defaultdict
from pathlib import Path

from . import Analyzer
from ..ir import (Call, Dependency, Diagnostic, ImportRef, Missing, Resolution,
                  SourceFile, Symbol, Syntax, Target)


def decode(raw: bytes) -> str:
    encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
    return raw.decode(encoding)


def _python_module(path: str) -> str:
    parts = list(Path(path).with_suffix("").parts)
    if parts and parts[0] == "src":
        parts.pop(0)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and (base := _dotted(node.value)):
        return f"{base}.{node.attr}"
    return None


def _complexity(node):
    """Approximate cyclomatic complexity excluding nested scopes."""
    score = 1
    stack = list(ast.iter_child_nodes(node))
    while stack:
        item = stack.pop()
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(item, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.Assert)):
            score += 1
        elif isinstance(item, ast.BoolOp):
            score += len(item.values) - 1
        elif isinstance(item, ast.comprehension):
            score += 1 + len(item.ifs)
        elif isinstance(item, ast.Match):
            score += sum(not (isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None and case.guard is None) for case in item.cases)
        stack.extend(ast.iter_child_nodes(item))
    return score


class PythonVisitor(ast.NodeVisitor):
    def __init__(self):
        self.scopes = []
        self.symbols = []
        self.imports = []
        self.calls = []

    def _definition(self, node, kind):
        qualified = ".".join([*self.scopes, node.name])
        self.symbols.append(Symbol(
            node.name, qualified, kind, node.lineno, node.end_lineno,
            _complexity(node) if kind != "class" else None,
        ))
        self.scopes.append(node.name)
        self.generic_visit(node)
        self.scopes.pop()

    def visit_FunctionDef(self, node):
        self._definition(node, "function")

    def visit_AsyncFunctionDef(self, node):
        self._definition(node, "async function")

    def visit_ClassDef(self, node):
        self._definition(node, "class")

    def visit_Import(self, node):
        for alias in node.names:
            self.imports.append(ImportRef(
                alias.name, "import", node.lineno, alias=alias.asname, global_scope=not self.scopes,
            ))

    def visit_ImportFrom(self, node):
        for alias in node.names:
            self.imports.append(ImportRef(
                node.module or "", "from import", node.lineno, name=alias.name,
                alias=alias.asname, level=node.level, global_scope=not self.scopes,
            ))

    def visit_Call(self, node):
        if name := _dotted(node.func):
            self.calls.append(Call(".".join(self.scopes) or "<module>", name, node.lineno))
        self.generic_visit(node)


def _absolute_module(item, source_module, package):
    if not item.level:
        return item.module
    parts = source_module.split(".") if source_module else []
    if not package and parts:
        parts.pop()
    up = item.level - 1
    if up > len(parts) or not parts:
        return None
    if up:
        parts = parts[:-up]
    return ".".join([*parts, *([item.module] if item.module else [])])


def resolve_call(call: Call, ident, aliases, modules, symbol_sets) -> Target | None:
    name = call.name
    bits = name.split(".")
    scope = call.caller.split(".")
    if bits[0] in {"self", "cls"} and len(scope) > 1:
        candidate = ".".join([*scope[:-1], *bits[1:]])
        if candidate in symbol_sets[ident]:
            return Target(ident, candidate)
    if bits[0] in aliases:
        qualified = ".".join([aliases[bits[0]], *bits[1:]])
        parts = qualified.split(".")
        for i in range(len(parts) - 1, 0, -1):
            target = modules.get(".".join(parts[:i]))
            symbol = ".".join(parts[i:])
            if target and symbol in symbol_sets[target]:
                return Target(target, symbol)
    if name in symbol_sets[ident]:
        return Target(ident, name)
    return None


def parse(source: str, path: str, *, keep_tree=False) -> Syntax:
    visitor = PythonVisitor()
    tree = ast.parse(source, filename=path)
    visitor.visit(tree)
    return Syntax(visitor.symbols, visitor.imports, visitor.calls, tree=tree if keep_tree else None)


class PythonResolver:
    def __init__(self, files, diagnostics):
        candidates = defaultdict(list)
        self.symbols = {}
        for path, file in files.items():
            if file.language != "Python":
                continue
            self.symbols[path] = {symbol.qualified for symbol in file.syntax.symbols}
            if file.module:
                candidates[file.module].append(path)
        self.modules = {key: paths[0] for key, paths in candidates.items() if len(paths) == 1}
        self.roots = {key.split(".")[0] for key in candidates}
        for module, paths in sorted(candidates.items()):
            if len(paths) > 1:
                diagnostics.append(Diagnostic(
                    paths[0], f"Ambiguous Python module {module}: {', '.join(paths)}",
                ))

    def resolve(self, file: SourceFile) -> Resolution:
        result = Resolution()
        aliases = {}
        package = Path(file.path).stem == "__init__"
        for item in file.syntax.imports:
            base = _absolute_module(item, file.module, package)
            name = item.name
            full = f"{base}.{name}" if base and name else (name or base)
            target = None
            if base is not None:
                target = self.modules.get(full) or self.modules.get(base)
            if target:
                result.dependencies.append(Dependency(file.path, target, item))
            elif item.level or (base and base.split(".")[0] in self.roots):
                spelling = "." * item.level + item.module + (f":{name}" if name else "")
                result.missing.append(Missing(item, spelling))
            else:
                result.missing.append(Missing(item, base or item.module, external=True))
            if item.global_scope and base is not None and name != "*":
                if name:
                    aliases[item.alias or name] = full
                elif item.alias:
                    aliases[item.alias] = base
                else:
                    aliases[base.split(".")[0]] = base.split(".")[0]

        for call in file.syntax.calls:
            target = resolve_call(call, file.path, aliases, self.modules, self.symbols)
            if target:
                result.targets[call] = target
        return result


PYTHON = Analyzer(
    "Python", (".py", ".pyi"), frozenset({"symbols", "imports", "calls", "complexity"}),
    parse, PythonResolver, _python_module, decode,
)
