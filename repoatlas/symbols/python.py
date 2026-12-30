"""Python bindings. Function bodies skip intervening class namespaces."""
import ast

from . import Scope
from ..languages.python import _dotted


def pos(node):
    return node.lineno, node.col_offset + 1


def collect(unit, tree):
    Visitor(unit.root).visit(tree)


class Visitor(ast.NodeVisitor):
    def __init__(self, scope):
        self.scope = scope

    def visit_Global(self, node):
        self.scope.directives.update(dict.fromkeys(node.names, "global"))

    def visit_Nonlocal(self, node):
        self.scope.directives.update(dict.fromkeys(node.names, "nonlocal"))

    def visit_Import(self, node):
        for a in node.names:
            direct = isinstance(node, ast.Import)
            module = a.name if direct else node.module or ""
            remote = None if direct else a.name
            if remote == "*":
                self.scope.wildcard = True
                continue
            local = a.asname or a.name.split(".")[0]
            uid = self.scope.declare(local, "import", pos(a))
            key = (node.lineno, module, remote, a.asname, getattr(node, "level", 0))
            if direct and not a.asname and "." in module:
                self.scope.unit.package_paths[uid] = module.split(".")[1:]
            self.scope.unit.links[uid] = key, remote, False

    visit_ImportFrom = visit_Import

    def definition(self, node, kind):
        uid = self.scope.declare(node.name, kind, pos(node))
        if node.decorator_list:
            self.scope.mutable.add(node.name)
        for decorator in node.decorator_list:
            self.visit(decorator)
        return Scope(self.scope.unit, "class" if kind == "class" else "function", self.scope, uid)

    def visit_ClassDef(self, node):
        child = Visitor(self.definition(node, "class"))
        for base in node.bases:
            self.expression(base, "inherits", child.scope.owner)
        for keyword in node.keywords:
            self.visit(keyword)
        for item in node.body:
            child.visit(item)

    def visit_FunctionDef(self, node):
        kind = "function"
        if self.scope.kind == "class":
            kind = "constructor" if node.name == "__init__" else "method"
        body = self.definition(node, kind)
        self.parameters(node.args, body, kind != "function" and not node.decorator_list)
        if node.returns:
            self.visit(node.returns)
        child = Visitor(body)
        for item in node.body:
            child.visit(item)

    visit_AsyncFunctionDef = visit_FunctionDef

    def parameters(self, args, body, method=False):
        positional = args.posonlyargs + args.args
        for arg in positional + args.kwonlyargs + [args.vararg, args.kwarg]:
            if arg:
                body.declare(arg.arg, "parameter", pos(arg))
                if arg.annotation:
                    self.visit(arg.annotation)
        if method and positional:
            body.receiver = positional[0].arg, self.scope
        for value in args.defaults + args.kw_defaults:
            if value:
                self.visit(value)

    def visit_Lambda(self, node):
        body = Scope(self.scope.unit, "function", self.scope)
        body.position = pos(node)
        self.parameters(node.args, body)
        Visitor(body).visit(node.body)

    def visit_ListComp(self, node):
        child = Visitor(Scope(self.scope.unit, "comprehension", self.scope))
        for i, gen in enumerate(node.generators):
            (child if i else self).visit(gen.iter)
            child.visit(gen.target)
            for test in gen.ifs:
                child.visit(test)
        if isinstance(node, ast.DictComp):
            child.visit(node.key)
            child.visit(node.value)
        else:
            child.visit(node.elt)

    visit_DictComp = visit_GeneratorExp = visit_SetComp = visit_ListComp

    def visit_ExceptHandler(self, node):
        if node.name:
            self.scope.declare(node.name, "variable", pos(node))
        self.generic_visit(node)

    def visit_MatchAs(self, node):
        if node.name:
            self.scope.declare(node.name, "variable", pos(node))
        self.generic_visit(node)

    visit_MatchStar = visit_MatchAs

    def visit_MatchMapping(self, node):
        if node.rest:
            self.scope.declare(node.rest, "variable", pos(node))
        self.generic_visit(node)

    def visit_NamedExpr(self, node):
        scope = self.scope
        while scope.kind == "comprehension":
            scope = scope.parent
        Visitor(scope).visit(node.target)
        self.visit(node.value)

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load):
            self.scope.ref(node.id, pos(node))
        elif isinstance(node.ctx, ast.Store):
            self.scope.declare(node.id, "variable", pos(node))
        else:
            self.scope.unit.writes.append((self.scope, node.id))

    def visit_Attribute(self, node):
        if isinstance(node.ctx, ast.Load):
            self.expression(node, "read")
        else:
            if name := _dotted(node):
                self.scope.unit.attribute_writes.append((self.scope, name))
            self.visit(node.value)

    def expression(self, node, kind, subject=None):
        name = _dotted(node)
        self.scope.ref(name or "<dynamic>", pos(node), kind, not name, subject)
        if not name:
            if isinstance(node, ast.Attribute):
                self.visit(node.value)
            else:
                self.visit(node)

    def visit_Call(self, node):
        self.expression(node.func, "call")
        for arg in node.args + node.keywords:
            self.visit(arg)
