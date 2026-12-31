"""Tree-sitter JS/TS lexical declarations and expression references."""
from . import CJS_DEFAULT_PROPERTY, Scope
from ..languages.trees import KINDS, type_star_error


def pos(n):
    return n.start_point.row + 1, n.start_point.column + 1


def text(n):
    return n.text.decode()


def field(n, key):
    return n.child_by_field_name(key)


def token(n, key):
    return any(c.type == key for c in n.children)


def module_statement(s, n):
    key = pos(n) if field(n, "source") else None
    typed = token(n, "type") or any(type_star_error(c) for c in n.children)
    if n.type == "export_statement":
        decl = field(n, "declaration")
        if decl:
            walk(s, decl, "default" if token(n, "default") else True)
        elif token(n, "*") and not typed:
            s.unit.stars.append(key)
        elif (value := field(n, "value")):
            while value.type == "parenthesized_expression":
                value = next(c for c in value.named_children if c.type != "comment")
            if value.type == "identifier" and token(n, "default"):
                s.unit.exports["default"].append((None, text(value)))
            if token(n, "default") and value.type in KINDS:
                definition(s, value, KINDS[value.type], "default")
            else:
                walk(s, value)
        for clause in n.named_children:
            if clause.type == "export_clause" and not typed:
                for spec in clause.named_children:
                    if spec.type == "export_specifier" and not token(spec, "type"):
                        name = field(spec, "name")
                        public = field(spec, "alias") or name
                        s.unit.exports[text(public)].append((key, text(name)))
        return
    for clause in n.named_children:
        if clause.type != "import_clause":
            continue
        for item in clause.named_children:
            specs = item.named_children if item.type == "named_imports" else [item]
            for spec in specs:
                if spec.type == "namespace_import":
                    local, remote = spec.named_children[-1], None
                elif spec.type == "identifier":
                    local, remote = spec, "default"
                elif spec.type == "import_specifier":
                    local = field(spec, "alias") or field(spec, "name")
                    remote = text(field(spec, "name"))
                else:
                    continue
                uid = s.declare(text(local), "import", pos(local))
                s.unit.links[uid] = key, remote, typed or token(spec, "type")


def pattern(s, node, kind):
    if node.type in ("identifier", "shorthand_property_identifier_pattern"):
        s.declare(text(node), kind, pos(node))
    elif node.type in ("required_parameter", "optional_parameter", "assignment_pattern",
                       "pair_pattern", "object_assignment_pattern"):
        target = field(node, "pattern") or field(node, "left") or field(node, "value")
        if target:
            pattern(s, target, kind)
        default = field(node, "right") or field(node, "value")
        if default and default != target:
            walk(s, default)
    elif node.type in ("array_pattern", "object_pattern", "rest_pattern"):
        for child in node.named_children:
            pattern(s, child, kind)


def dotted(n):
    if n.type in ("identifier", "this", "type_identifier"):
        return text(n)
    if n.type == "member_expression" and (base := dotted(field(n, "object"))):
        return base + "." + text(field(n, "property"))


def expression(s, n, kind, subject=None):
    name = dotted(n)
    s.ref(name or "<dynamic>", pos(n), kind, not name, subject)
    if not name:
        if n.type == "member_expression":
            walk(s, field(n, "object"))
        else:
            walk(s, n)


def definition(s, n, kind, exported, label=None):
    name = label or field(n, "name")
    internal = label is None and n.type in ("function_expression", "generator_function", "class")
    if name and name.type == "computed_property_name":
        name = None
    spelling = text(name) if name else f"<anonymous@{pos(n)}>"
    object_method = kind == "method" and n.parent.type == "object"
    if kind == "method" and not object_method and spelling == "constructor":
        kind = "constructor"
    container = kind in ("class", "interface", "type", "enum")
    uid = s.declare(spelling, kind, pos(name or n), bind=bool(exported or (name and not internal))
                    and not object_method,
                    exported=exported)
    body = Scope(s.unit, kind if container else "function", s, uid)
    if internal and name:
        body.names[spelling].append(uid)
    if label and (inner := field(n, "name")):
        body.names[text(inner)].append(uid)
    if not object_method and kind in ("method", "constructor", "arrow") and s.kind == "class":
        body.receiver = "this", s
    if body.receiver or (kind != "arrow" and not container):
        body.names["this"].append(uid)
    params = field(n, "parameters")
    if params:
        for p in params.named_children:
            pattern(body, p, "parameter")
    if p := field(n, "parameter"):
        pattern(body, p, "parameter")
    for child in n.named_children:
        if child.type in ("class_heritage", "extends_type_clause"):
            for base in child.named_children:
                if base.type == "extends_clause":
                    base = field(base, "value")
                if base and base.type == "implements_clause":
                    for item in base.named_children:
                        expression(s, item, "implements", uid)
                elif base and base.type != "type_arguments":
                    relation = "extends_type" if kind == "interface" else "inherits"
                    expression(s, base, relation, uid)
    if n.parent.type == "assignment_expression" and field(n.parent, "right") == n:
        s.unit.export_expressions[pos(n)] = uid
    if block := field(n, "body"):
        walk(body, block)


def walk(s, n, exported=False):
    t = n.type
    if t in ("import_statement", "export_statement"):
        return module_statement(s, n)
    if t in ("statement_block", "for_statement", "for_in_statement", "catch_clause", "switch_body"):
        s = Scope(s.unit, "block", s)
        if t == "catch_clause" and (param := field(n, "parameter")):
            pattern(s, param, "parameter")
            return walk(s, field(n, "body"))
    if t == "for_in_statement":
        left = field(n, "left")
        if left:
            target = s
            if token(n, "var"):
                while target.kind == "block":
                    target = target.parent
            if any(token(n, k) for k in ("var", "let", "const")):
                pattern(target, left, "variable")
            elif left.type == "identifier":
                s.unit.writes.append((s, text(left)))
        for key in ("right", "body"):
            if child := field(n, key):
                walk(s, child)
        return
    if t in ("lexical_declaration", "variable_declaration"):
        for child in n.named_children:
            if child.type == "variable_declarator":
                walk(s, child, exported)
        return
    if t == "variable_declarator":
        name, value = field(n, "name"), field(n, "value")
        target = s
        if n.parent.type == "variable_declaration":
            while target.kind == "block":
                target = target.parent
        if value and bind_require_declaration(target, name, value):
            return
        if name.type == "identifier":
            if value and value.type in ("arrow_function", "function_expression", "generator_function", "class"):
                return definition(target, value, KINDS[value.type], exported, name)
            target.declare(text(name), "variable", pos(name), exported=exported)
        else:
            pattern(target, name, "variable")
        if value:
            walk(s, value)
        return
    if t in ("public_field_definition", "field_definition"):
        name = field(n, "name") or field(n, "property")
        value = field(n, "value")
        if name and name.type != "computed_property_name":
            if value and value.type == "arrow_function":
                return definition(s, value, "arrow", False, name)
            s.declare(text(name), "variable", pos(name))
        if value:
            walk(s, value)
        return
    if t in KINDS:
        return definition(s, n, KINDS[t], exported)
    if t in ("call_expression", "new_expression"):
        fn = field(n, "function") or field(n, "constructor")
        if fn:
            expression(s, fn, "call" if t == "call_expression" else "new")
        if args := field(n, "arguments"):
            walk(s, args)
        return
    if t in ("assignment_expression", "augmented_assignment_expression", "update_expression"):
        left = field(n, "left") or field(n, "argument")
        if left and left.type == "identifier":
            s.unit.writes.append((s, text(left)))
            s.ref(text(left), pos(left), "write")
        elif left and left.type in ("array_pattern", "object_pattern"):
            stack = [left]
            while stack:
                item = stack.pop()
                if item.type in ("identifier", "shorthand_property_identifier_pattern"):
                    s.unit.writes.append((s, text(item)))
                else:
                    stack.extend(item.named_children)
        right = field(n, "right")
        if right:
            walk(s, right)
        s.unit.export_writes.append((s, n, left, right))
        return
    if t == "unary_expression" and token(n, "delete"):
        s.unit.export_writes.append((s, n, field(n, "argument"), None))
    if t == "member_expression":
        return expression(s, n, "read")
    if t in ("identifier", "shorthand_property_identifier"):
        s.ref(text(n), pos(n))
        return
    for child in n.named_children:
        walk(s, child)


def shadowed(scope, name):
    found = scope.lookup(name)
    return bool(found and found.names.get(name))


def require_call(scope, node):
    if node is None or node.type != "call_expression":
        return None
    fn, args = field(node, "function"), field(node, "arguments")
    if not fn or fn.type != "identifier" or text(fn) != "require" or not args:
        return None
    if pos(node) not in scope.unit.require_sites:
        return None
    source = next((c for c in args.named_children if c.type != "comment"), None)
    if not source or source.type != "string" or source.has_error:
        return None
    return node


def record_require(scope, name_node, remote, call, namespace=False):
    uid = scope.declare(text(name_node), "import", pos(name_node))
    scope.unit.links[uid] = pos(call), property_name(remote), False
    if namespace:
        scope.unit.cjs.add(uid)
    return uid


def property_name(name):
    return CJS_DEFAULT_PROPERTY if name == "default" else name


def object_exports(obj, entries):
    for child in obj.named_children:
        if child.type == "comment":
            continue
        if child.type == "shorthand_property_identifier":
            entries[property_name(text(child))] = None, text(child)
        elif child.type == "pair" and field(child, "key").type == "property_identifier":
            name, value = property_name(text(field(child, "key"))), field(child, "value")
            entries.pop(name, None)
            if value.type == "identifier":
                entries[name] = None, text(value)
        else:
            # Spread or computed keys can overwrite any preceding property.
            entries.clear()


def commonjs_exports(unit):
    # Defer until declarations in all scopes are known. Keep ESM entries separate.
    # None means an alias may still point at the public object.
    entries, star, attached = {}, None, True
    for scope, node, left, right in unit.export_writes:
        if not left:
            continue
        while left.type == "parenthesized_expression":
            left = left.named_children[0]
        computed = left.type == "subscript_expression"
        spelling = dotted(field(left, "object") if computed else left)
        if not spelling:
            continue
        base, *parts = spelling.split(".")
        if base not in ("module", "exports") or shadowed(scope, base):
            continue
        if base == "module" and parts and parts[0] != "exports":
            continue
        # A nested function may run after any later top-level assignment.
        if scope.prefix:
            return
        direct = (node.type == "assignment_expression" and node.parent.type == "expression_statement"
                  and node.parent.parent.type == "program")
        if base == "exports":
            if not parts and not computed:
                if direct and right.type in ("object", "function_expression", "arrow_function"):
                    attached = False
                else:
                    attached = None
                continue
            if attached is False:
                continue
            if attached is None:
                direct = False
        elif parts:
            parts = parts[1:]
        elif not computed:
            # Rebinding module itself removes the known public target.
            return
        if computed or not direct:
            entries.clear()
            star = None
            if not parts and base == "module":
                attached = None
            continue
        if len(parts) > 1:
            continue
        if not parts:
            entries.clear()
            attached = False if right.type in ("object", "function_expression", "arrow_function",
                                                "generator_function", "class") else None
            star = None
            if require_call(scope, right):
                star = pos(right)
                entries["default"] = star, "default"
                continue
            if right.type == "object":
                object_exports(right, entries)
                continue
        public = property_name(parts[0]) if parts else "default"
        entries.pop(public, None)
        if right.type == "identifier":
            entries[public] = None, text(right)
        elif right.type in ("function_expression", "generator_function", "arrow_function", "class"):
            if uid := unit.export_expressions.get(pos(right)):
                # Named expressions bind their name only inside the function.
                local = f"<export@{pos(right)}>"
                unit.root.names[local].append(uid)
                entries[public] = None, local
        elif star:
            star = None
    if star:
        unit.stars.append(star)
    for public, entry in entries.items():
        unit.exports[public].append(entry)


def bind_require_declaration(scope, name, value):
    call = require_call(scope, value)
    if not call or name is None:
        return False
    if name.type == "identifier":
        record_require(scope, name, None, call, namespace=True)
        return True
    if name.type == "object_pattern":
        for child in name.named_children:
            if child.type == "shorthand_property_identifier_pattern":
                record_require(scope, child, text(child), call)
            elif child.type == "pair_pattern":
                key = field(child, "key")
                target = field(child, "value")
                if key and key.type in ("property_identifier", "identifier") and target and target.type == "identifier":
                    record_require(scope, target, text(key), call)
        return True
    return False


def collect(unit, root):
    if (unit.path.endswith((".js", ".jsx", ".ts", ".tsx"))
            and not any(c.type in ("import_statement", "export_statement") for c in root.named_children)):
        unit.root.kind = "global"
    unit.export_expressions = {}
    unit.export_writes = []
    walk(unit.root, root)
    commonjs_exports(unit)
    del unit.export_writes, unit.export_expressions
