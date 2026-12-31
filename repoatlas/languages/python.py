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


def _absolute_module(item, source_module, package, root_package=False):
    if not item.level:
        return item.module
    parts = source_module.split(".") if source_module else []
    if not package and parts:
        parts.pop()
    up = item.level - 1
    if up > len(parts) or (up == len(parts) and not root_package):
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
    syntax = Syntax(visitor.symbols, visitor.imports, visitor.calls, tree=tree if keep_tree else None)
    if Path(path).stem == "__init__":
        # Include conditional bindings as possible shadows, without descending
        # into function or class locals.
        stack = [(node, True) for node in reversed(tree.body)]
        while stack:
            node, direct = stack.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = [node.name]
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.ImportFrom) and node.level == 1 and not node.module:
                    # Capture the attribute before the import itself binds the name.
                    known = syntax.package_names
                    for alias in node.names:
                        name = alias.name
                        if name in known or "*" in known or "__getattr__" in known:
                            syntax.prior_package_names[node.lineno, name] = (
                                known.get(name, False) and "*" not in known
                            )
                names = [a.asname or a.name.split(".")[0] for a in node.names]
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if node.value is None:
                    continue
                names = [t.id for t in targets if isinstance(t, ast.Name)]
                stack.extend((t, False) for t in targets if not isinstance(t, ast.Name))
            elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                names = [node.id]
            else:
                stack.extend((child, False) for child in reversed(list(ast.iter_child_nodes(node))))
                continue
            for name in names:
                syntax.package_names[name] = direct and name not in syntax.package_names
    return syntax


class PythonResolver:
    def __init__(self, files, diagnostics):
        candidates = defaultdict(list)
        self.files = files
        self.root_package = "__init__.py" in files
        self.symbols = {}
        for path, file in files.items():
            if file.language != "Python":
                continue
            self.symbols[path] = {symbol.qualified for symbol in file.syntax.symbols}
            if file.module or path == "__init__.py":
                candidates[file.module].append(path)
        self.modules = {key: paths[0] for key, paths in candidates.items() if len(paths) == 1}
        self.roots = {key.split(".")[0] for key in candidates}
        for module, paths in sorted(candidates.items()):
            if len(paths) > 1:
                diagnostics.append(Diagnostic(
                    paths[0], f"Ambiguous Python module {module}: {', '.join(paths)}",
                ))

    def _attribute_target(self, parent, name):
        if name in self.symbols[parent]:
            return Target(parent, name)
        package = self.files[parent]
        for ref in package.syntax.imports:
            if ref.global_scope and ref.name and (ref.alias or ref.name) == name:
                base = _absolute_module(ref, package.module, True, self.root_package)
                source = self.modules.get(base)
                if source and ref.name in self.symbols[source]:
                    return Target(source, ref.name)
        return None

    def resolve(self, file: SourceFile) -> Resolution:
        result = Resolution()
        aliases = {}
        loaded = set()
        attributes = {}
        package = Path(file.path).stem == "__init__"
        for item in file.syntax.imports:
            base = _absolute_module(item, file.module, package, self.root_package)
            name = item.name
            full = f"{base}.{name}" if base and name else (name or base)
            target = None
            if base is not None:
                parent = self.modules.get(base)
                child = self.modules.get(full)
                target = child or parent
                if not name:
                    loaded.add(base)
                elif (parent == file.path and child and child != parent
                      and item.level == 1 and not item.module and item.global_scope):
                    prior = file.syntax.prior_package_names.get((item.line, name))
                    if prior is not None:
                        target = parent if prior and full not in loaded else None
                        attributes[item.alias or name] = self._attribute_target(parent, name) if target else None
                elif parent and parent != file.path and child and parent != child:
                    names = self.files[parent].syntax.package_names
                    if name in names or "*" in names or "__getattr__" in names:
                        # A prior submodule load may have overwritten the attribute.
                        local = item.alias or name
                        if full in loaded or not names.get(name) or "*" in names:
                            target = None
                            attributes[local] = None
                        else:
                            target = parent
                            attributes[local] = self._attribute_target(parent, name)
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
            head = call.name.split(".")[0]
            if head in attributes:
                target = attributes[head] if head == call.name else None
            else:
                target = resolve_call(call, file.path, aliases, self.modules, self.symbols)
            if target:
                result.targets[call] = target
        return result


PYTHON = Analyzer(
    "Python", (".py", ".pyi"), frozenset({"symbols", "imports", "calls", "complexity"}),
    parse, PythonResolver, _python_module, decode,
)
