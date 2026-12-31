"""Snapshot-local lexical tables and deferred reference resolution."""
from collections import defaultdict


# CommonJS exports.default is a property, distinct from the module value.
CJS_DEFAULT_PROPERTY = "<exports.default>"


class Scope:
    def __init__(self, unit, kind="module", parent=None, owner=None):
        self.unit, self.kind, self.parent, self.owner = unit, kind, parent, owner
        self.id = f"{unit.path}#s{len(unit.scopes)}"
        unit.scopes.append(self)
        self.names = defaultdict(list)
        self.members = defaultdict(list) if kind == "class" and not unit.python else self.names
        self.directives = {}
        self.mutable = set()
        self.changed_attributes = set()
        self.receiver = None
        self.wildcard = False
        self.prefix = parent.prefix if parent else ""
        if owner:
            self.prefix = unit.symbols[owner]["qualified"] + "."
            unit.bodies[owner] = self

    def declare(self, name, kind, pos, *, bind=True, exported=False):
        uid = f"{self.unit.path}#{pos[0]}:{pos[1]}:{len(self.unit.symbols)}"
        self.unit.symbols[uid] = dict(id=uid, file=self.unit.path, scope=self.id,
            qualified=self.prefix + name, name=name, kind=kind, line=pos[0], column=pos[1],
            exports=[])
        if bind:
            self.members[name].append(uid)
        if exported:
            public = exported if isinstance(exported, str) else name
            if (None, name) not in self.unit.exports[public]:
                self.unit.exports[public].append((None, name))
        return uid

    def ref(self, name, pos, kind="read", dynamic=False, subject=None):
        self.unit.refs.append((self, name, pos, kind, dynamic, subject))

    def enclosing(self):
        scope = self.parent
        while self.unit.python and scope and scope.kind in ("class", "interface"):
            scope = scope.parent
        return scope

    def lookup(self, name):
        scope = self
        while scope:
            if scope.directives.get(name) == "global":
                return self.unit.root
            if name not in scope.directives and (name in scope.names or scope.wildcard):
                return scope
            scope = scope.enclosing()
            if self.directives.get(name) == "nonlocal" and scope and scope.kind == "module":
                return None
        return None

    def record(self):
        return dict(id=self.id, kind=self.kind, file=self.unit.path,
                    parent=self.parent.id if self.parent else None, owner=self.owner,
                    directives=self.directives, **({"position": self.position} if hasattr(self, "position") else {}))


class Unit:
    def __init__(self, file):
        self.attribute_writes = []
        self.path = file.path
        self.python = file.language == "Python"
        self.scopes, self.refs, self.writes = [], [], []
        self.symbols, self.bodies, self.links, self.dependencies = {}, {}, {}, {}
        self.exports = defaultdict(list)
        self.stars = []
        self.modules = set()
        self.package_paths = {}
        self.cjs = set()
        self.root = Scope(self)

    def link(self, result, sources):
        for dep in result.dependencies:
            if dep.ambiguous:
                continue
            r = dep.ref
            if self.python:
                key = (r.line, r.module, r.name, r.alias, r.level)
                self.dependencies[key] = dep.target
                if r.name and sources[dep.target].module.split(".")[-1] == r.name:
                    from ..languages.python import _absolute_module
                    source = sources[self.path]
                    base = _absolute_module(r, source.module, self.path.endswith("__init__.py"),
                                            "__init__.py" in sources)
                    if sources[dep.target].module != base:
                        self.modules.add(key)
            else:
                self.dependencies[(r.line, r.column)] = dep.target
        for scope in self.scopes:
            for name in scope.directives:
                ids = scope.names.pop(name, [])
                target = scope.lookup(name)
                if ids and target:
                    target.mutable.add(name)
                    target.names[name].extend(ids)
                    for uid in ids:
                        self.symbols[uid].update(scope=target.id, qualified=target.prefix + name)
        for scope, name in self.attribute_writes:
            if target := scope.lookup(name.split(".", 1)[0]):
                target.changed_attributes.add(name)
        for scope, name in self.writes:
            if target := scope.lookup(name):
                target.mutable.add(name)
        if self.python:
            for name in self.root.names:
                self.exports[name].append((None, name))
        for public, entries in self.exports.items():
            for key, name in entries:
                if key is None:
                    for uid in self.root.names.get(name, ()):
                        self.symbols[uid]["exports"].append("default" if public == CJS_DEFAULT_PROPERTY else public)


class Index:
    def __init__(self):
        self.units = {}

    def add(self, file, tree):
        from . import python, javascript
        unit = Unit(file)
        try:
            if unit.python:
                python.collect(unit, tree)
            else:
                unit.require_sites = {(r.line, r.column) for r in file.syntax.imports if r.kind == "require"}
                javascript.collect(unit, tree.root_node)
        except RecursionError:
            # The existing iterative JS parser can still provide a file report.
            return
        self.units[file.path] = unit

    def exported(self, unit, parts, seen):
        if not unit or not parts or len(seen) >= 64:
            return set(), True
        name, *rest = parts
        token = (unit.path, tuple(parts))
        if token in seen:
            return set(), True
        seen.add(token)  # bound work even on diamonds of star re-exports
        entries = unit.exports.get(name, ())
        if not entries and name != "default":
            entries = [(key, name) for key in unit.stars]
        ids = set()
        uncertain = len(entries) != 1
        for key, local in entries:
            if key is None:
                found, weak = self.bound(unit.root, local, rest, seen)
            else:
                other = self.units.get(unit.dependencies.get(key))
                found, weak = self.exported(other, [local, *rest], seen)
            ids.update(found)
            uncertain |= weak
        return ids, uncertain

    def bound(self, scope, name, rest, seen, *, member=False):
        if not scope or len(rest) > 64:
            return set(), True
        unit = scope.unit
        bindings = (scope.members if member else scope.names).get(name, ())
        weak = len(bindings) != 1 or name in scope.mutable or scope.wildcard
        ids = set()
        for uid in bindings:
            if uid in unit.links:
                key, remote, typed = unit.links[uid]
                if typed:
                    weak = True
                    continue
                other = self.units.get(unit.dependencies.get(key))
                if key in unit.modules:
                    remote = None
                prefix = unit.package_paths.get(uid, [])
                if rest[:len(prefix)] != prefix:
                    continue
                if uid in unit.cjs and not rest:
                    parts = ["default"]
                else:
                    parts = ([remote] if remote else []) + rest[len(prefix):]
                if uid in unit.cjs and rest and rest[0] == "default":
                    parts[0] = CJS_DEFAULT_PROPERTY
                found, uncertain = self.exported(other, parts, seen)
                ids.update(found)
                weak |= uncertain
            elif not rest:
                ids.add(uid)
            elif unit.symbols[uid]["kind"] == "class":
                found, _ = self.bound(unit.bodies.get(uid), rest[0], rest[1:], seen, member=True)
                ids.update(found)
                weak = True
        return ids, weak

    def resolve(self, scope, name, pos, kind, dynamic, subject):
        head, *rest = name.split(".")
        base = scope.lookup(head)
        ids, weak = set(), True
        if not dynamic:
            if rest and base and base.receiver and head == base.receiver[0]:
                if head not in base.mutable and len(base.names[head]) == 1:
                    ids, _ = self.bound(base.receiver[1], rest[0], rest[1:], set(), member=True)
            elif head != "this":
                ids, weak = self.bound(base, head, rest, set())
                if base and name in base.changed_attributes:
                    weak = True
        if kind in ("call", "new", "inherits", "extends_type", "implements"):
            for uid in tuple(ids):
                symbol = self.units[uid.rsplit("#", 1)[0]].symbols[uid]
                if (symbol["kind"] in ("parameter", "variable", "enum")
                        or kind not in ("extends_type", "implements") and symbol["kind"] in ("interface", "type")
                        or kind == "call" and symbol["kind"] == "class"
                        and not self.units[symbol["file"]].python
                        or kind == "new" and symbol["kind"] in ("arrow", "method")
                        or kind == "inherits" and self.units[symbol["file"]].python
                        and symbol["kind"] != "class"):
                    ids.remove(uid)
        status = "unresolved" if not ids else "candidate" if weak or len(ids) > 1 else "resolved"
        return dict(**({"subject": subject} if subject else {}),
                    file=scope.unit.path, scope=scope.id, name=name, line=pos[0],
                    column=pos[1], kind=kind, status=status, targets=sorted(ids))

    def finish(self, sources, resolved):
        for path, unit in self.units.items():
            unit.link(resolved[path], sources)
        units = self.units.values()
        return dict(version=1, skipped=sorted(sources.keys() - self.units.keys()),
                    scopes=[s.record() for u in units for s in u.scopes],
                    symbols=[s for u in units for s in u.symbols.values()],
                    references=[self.resolve(*r) for u in units for r in u.refs])
