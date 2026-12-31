"""Tree-sitter adapter. Positions use one-based UTF-8 byte columns."""
from functools import lru_cache

from ..ir import ImportRef, Symbol, Syntax

KINDS = {
    "class_declaration": "class", "class": "class", "abstract_class_declaration": "class",
    "interface_declaration": "interface", "enum_declaration": "enum",
    "type_alias_declaration": "type", "method_definition": "method",
    "method_signature": "method", "abstract_method_signature": "method",
    "arrow_function": "arrow", "function_declaration": "function",
    "function_expression": "function", "generator_function": "function",
    "generator_function_declaration": "function", "function_signature": "function",
}


@lru_cache(maxsize=3)
def language(dialect):
    from tree_sitter import Language
    if dialect == "js":
        import tree_sitter_javascript as grammar
        return Language(grammar.language())
    import tree_sitter_typescript as grammar
    return Language(grammar.language_tsx() if dialect == "tsx" else grammar.language_typescript())


def type_star_error(node):
    # Grammar 0.23 recovers TS export type * as an ERROR on the modifier.
    return (node.is_error and node.text == b"type" and node.parent.type == "export_statement"
            and node.next_sibling is not None and node.next_sibling.type in ("*", "namespace_export")
            and node.parent.child_by_field_name("source") is not None)


def categories(node):
    if any(c.type == "type" or type_star_error(c) for c in node.children):
        return True, False
    flags = []
    stack = list(node.named_children)
    while stack:
        child = stack.pop()
        if child.type in ("import_clause", "named_imports", "export_clause"):
            stack.extend(child.named_children)
        elif child.type in ("import_specifier", "export_specifier"):
            flags.append(any(t.type == "type" for t in child.children))
        elif child.type in ("identifier", "namespace_import", "namespace_export"):
            flags.append(False)
    return bool(flags) and all(flags), any(flags) and not all(flags)


def reference(node, in_type):
    kind = node.type
    typed = mixed = False
    if kind in ("import_statement", "export_statement"):
        source = node.child_by_field_name("source")
        if not source:
            clause = next((c for c in node.named_children if c.type == "import_require_clause"), None)
            if not clause:
                return
            source = clause.child_by_field_name("source")
            kind = "require"
        else:
            kind = kind.split("_")[0]
        typed, mixed = categories(node)
    elif kind == "call_expression":
        fn = node.child_by_field_name("function")
        args = node.child_by_field_name("arguments")
        if not fn or not args or fn.type not in ("identifier", "import") or fn.text not in (b"require", b"import"):
            return
        kind = "require" if fn.text == b"require" else "dynamic import"
        typed = in_type and kind == "dynamic import"
        source = next((c for c in args.named_children if c.type != "comment"), None)
    else:
        return
    if not source or source.type not in ("string", "template_string") or source.has_error:
        return
    if any(c.type == "template_substitution" for c in source.named_children):
        return
    return ImportRef(source.text[1:-1].decode(), kind, node.start_point.row + 1, typed,
                     column=node.start_point.column + 1, end_line=node.end_point.row + 1,
                     end_column=node.end_point.column + 1, mixed=mixed)


FUNCTIONS = {"function_expression", "function_declaration", "generator_function",
             "generator_function_declaration", "method_definition", "arrow_function"}
BLOCKS = {"program", "statement_block", "catch_clause", "for_statement",
          "for_in_statement", "switch_body", "class", "class_declaration", "class_static_block"}


def enclosing_scope(node, function=False):
    while node.type not in FUNCTIONS and node.type not in ("program", "class_static_block"):
        if not function and node.type in BLOCKS:
            break
        node = node.parent
    return node


def require_binding(node, declarations, writes):
    """Collect before deciding calls, including hoisted and destructured names."""
    parent = node.parent
    while parent and parent.type in ("object_pattern", "array_pattern", "rest_pattern",
                                    "required_parameter", "optional_parameter", "pair_pattern",
                                    "assignment_pattern", "object_assignment_pattern",
                                    "parenthesized_expression"):
        if (parent.child_by_field_name("right") == node or parent.child_by_field_name("key") == node
                or parent.type in ("required_parameter", "optional_parameter")
                and parent.child_by_field_name("value") == node):
            return
        node, parent = parent, parent.parent
    if not parent:
        return
    kind = parent.type
    if kind == "variable_declarator" and parent.child_by_field_name("name") == node:
        declarations.add(enclosing_scope(parent, parent.parent.type == "variable_declaration"))
    elif kind in ("formal_parameters", "catch_clause") or (
            kind == "arrow_function" and parent.child_by_field_name("parameter") == node):
        declarations.add(enclosing_scope(parent))
    elif kind in ("function_declaration", "generator_function_declaration", "class_declaration",
                  "function_expression", "generator_function", "class") and parent.child_by_field_name("name") == node:
        declarations.add(enclosing_scope(parent.parent if kind.endswith("_declaration") else parent))
    elif kind in ("import_clause", "namespace_import", "import_require_clause", "import_specifier"):
        if (parent.child_by_field_name("alias") or node) == node:
            declarations.add(enclosing_scope(parent))
    elif kind == "update_expression" or (kind in ("assignment_expression", "augmented_assignment_expression",
                                                  "for_in_statement") and parent.child_by_field_name("left") == node):
        if kind == "for_in_statement" and any(c.type in ("var", "let", "const") for c in parent.children):
            declarations.add(enclosing_scope(parent, any(c.type == "var" for c in parent.children)))
        else:
            writes.append(parent)


def shadowed(node, declarations):
    while node:
        if node in declarations:
            return True
        node = node.parent
    return False


def parse_tree(source, path, *, keep_tree=False):
    from tree_sitter import Parser
    ext = path.lower().rsplit(".", 1)[-1]
    dialect = "tsx" if ext == "tsx" else "ts" if ext in ("ts", "cts", "mts") else "js"
    tree = Parser(language(dialect)).parse(source.encode())
    syntax = Syntax(parser="tree-sitter", tree=tree if keep_tree else None)
    declarations, writes, calls = set(), [], {}
    stack = [(tree.root_node, "", False)]
    while stack:
        node, scope, in_type = stack.pop()
        line, column = node.start_point.row + 1, node.start_point.column + 1
        if dialect != "js" and type_star_error(node):
            continue
        if node.is_error or node.is_missing:
            reason = "Missing " + node.type if node.is_missing else "Unexpected syntax"
            syntax.issues.append(f"{reason} at {line}:{column} (partial tree, check grammar support)")
        if node.type in ("identifier", "type_identifier", "shorthand_property_identifier_pattern") and node.text == b"require":
            require_binding(node, declarations, writes)
        if ref := reference(node, in_type):
            syntax.imports.append(ref)
            if ref.kind == "require" and node.type == "call_expression":
                calls[len(syntax.imports) - 1] = node
        if node.is_named and (kind := KINDS.get(node.type)):
            name = node.child_by_field_name("name")
            parent = node.parent
            if not name and parent.type in ("variable_declarator", "pair", "public_field_definition", "field_definition", "assignment_expression"):
                name = (parent.child_by_field_name("name") or parent.child_by_field_name("key")
                        or parent.child_by_field_name("property") or parent.child_by_field_name("left"))
            label = name.text.decode() if name else f"<anonymous@{line}:{column}>"
            scope = f"{scope}.{label}" if scope else label
            if any(c.type == "async" for c in node.children):
                kind = "async " + kind
            syntax.symbols.append(Symbol(label, scope, kind, line, node.end_point.row + 1,
                                         column=column, end_column=node.end_point.column + 1))
        in_type |= node.type in ("type_annotation", "type_alias_declaration", "type_arguments", "type_query")
        stack.extend((c, scope, in_type) for c in reversed(node.children) if c.is_named or c.is_missing)
    if calls and (declarations or writes):
        # An unbound write can affect closures anywhere in the module.
        replaced = any(not shadowed(node, declarations) for node in writes)
        blocked = {i for i, node in calls.items() if replaced or shadowed(node, declarations)}
        syntax.imports = [ref for i, ref in enumerate(syntax.imports) if i not in blocked]
    return syntax
