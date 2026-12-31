"""JS/TS engine selection and lexical fallback."""
import re

from . import Analyzer
from .jsresolve import JSResolver
from ..ir import ImportRef, Symbol, Syntax


JS_IDENT = re.compile(r"[A-Za-z_$][\w$]*")


# A conservative token scan, not a complete ECMAScript parser. Strings and
# comments are consumed whole, so ordinary strings/comments cannot create imports.
JS_TOKEN = re.compile(r"//[^\n]*|/\*[\s\S]*?\*/|'(?:\\[\s\S]|[^'\\])*'|\"(?:\\[\s\S]|[^\"\\])*\"|`(?:\\[\s\S]|[^`\\])*`|[A-Za-z_$][\w$]*|=>|[^\s]", re.MULTILINE)


def _js_token(tokens, index):
    return tokens[index][0] if 0 <= index < len(tokens) else None


def _js_is_ident(token):
    return bool(token and JS_IDENT.fullmatch(token))


def _js_categories(tokens, keyword_index, from_index):
    """True when an import/export clause cannot create a runtime module dependency."""
    start = keyword_index + 1
    if _js_token(tokens, start) == "type":
        following = _js_token(tokens, start + 1)
        if following in {"{", "*"} or (_js_is_ident(following) and following not in {"from", "as"}):
            return True, False
    saw_type = saw_value = False
    index = start
    while index < from_index:
        current = _js_token(tokens, index)
        if current == "{":
            index += 1
            while index < from_index and _js_token(tokens, index) != "}":
                if _js_token(tokens, index) == ",":
                    index += 1
                    continue
                type_specifier = _js_token(tokens, index) == "type" and _js_is_ident(_js_token(tokens, index + 1)) and _js_token(tokens, index + 1) != "as"
                if type_specifier:
                    index += 1
                if _js_token(tokens, index) in {None, ",", "}"}:
                    break
                if type_specifier:
                    saw_type = True
                else:
                    saw_value = True
                index += 1
                if _js_token(tokens, index) == "as":
                    index += 2
            index += 1
            continue
        if current == "*":
            saw_value = True
        elif current != "," and _js_is_ident(current) and current != "as" and _js_token(tokens, index - 1) != "as":
            saw_value = True
        index += 1
    return saw_type and not saw_value, saw_type and saw_value


def lexical(source: str, path: str) -> Syntax:
    tokens = []
    line, previous = 1, 0
    for match in JS_TOKEN.finditer(source):
        line += source.count("\n", previous, match.start())
        value = match.group()
        if not value.startswith(("//", "/*")):
            tokens.append((value, line))
        line += value.count("\n")
        previous = match.end()
    imports, symbols = [], []
    # Without scopes, decline require edges if the loader may be rebound.
    suspect_loader = any(value == "require" and _js_token(tokens, i - 1) != "."
                         and (_js_token(tokens, i + 1) != "(" or
                              _js_token(tokens, i - 1) in ("function", "*"))
                         for i, (value, _) in enumerate(tokens))

    def string_at(i):
        if i < len(tokens):
            value = tokens[i][0]
            if len(value) > 1 and value[0] in "\"'" and value[-1] == value[0]:
                return value[1:-1]
        return None

    for i, (value, lineno) in enumerate(tokens):
        if value in {"import", "export", "require"} and (i == 0 or tokens[i - 1][0] != "."):
            target = None
            type_only = mixed = False
            kind = value
            if i + 1 < len(tokens):
                following = tokens[i + 1][0]
                if following == "(" and value in {"import", "require"}:
                    if _js_token(tokens, i + 3) in {")", ","}:
                        target = string_at(i + 2)
                    kind = "dynamic import" if value == "import" else "require"
                elif value == "import" and (target := string_at(i + 1)) is not None:
                    pass
                elif value in {"import", "export"} and following not in {".", "(", "=", "default", "function", "class", "const", "let", "var", "async", "interface"}:
                    for j in range(i + 1, len(tokens)):
                        token = tokens[j][0]
                        if token == "from" and string_at(j + 1) is not None:
                            target = string_at(j + 1)
                            type_only, mixed = _js_categories(tokens, i, j)
                            break
                        if token in {";", "import", "export", "="}:
                            break
            if target and not (kind == "require" and suspect_loader):
                imports.append(ImportRef(target, kind, lineno, type_only, mixed=mixed))
        if value in {"function", "class", "interface", "enum"} and i + 1 < len(tokens):
            name = tokens[i + 1][0]
            if name == "*" and i + 2 < len(tokens):
                name = tokens[i + 2][0]
            if re.fullmatch(r"[A-Za-z_$][\w$]*", name):
                symbols.append(Symbol(name, name, value, lineno))
    return Syntax(symbols, imports)


def parse(source, path, *, keep_tree=False):
    from .trees import parse_tree
    try:
        return parse_tree(source, path, keep_tree=keep_tree)
    except (ImportError, OSError, AttributeError, ValueError, TypeError, RuntimeError) as exc:
        result = lexical(source, path)
        result.parser = "lexical"
        result.fallback = f"{type(exc).__name__}: {exc}"
        return result


CAPABILITIES = frozenset({"imports", "symbols", "reexports", "dynamic_imports"})
JAVASCRIPT = Analyzer("JavaScript", (".js", ".mjs", ".cjs", ".jsx"), CAPABILITIES, parse, JSResolver)
TYPESCRIPT = Analyzer("TypeScript", (".ts", ".tsx", ".mts", ".cts"),
                      CAPABILITIES | {"type_only"}, parse, JSResolver)
