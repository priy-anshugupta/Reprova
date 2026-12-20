"""Shared native syntax trees for mutations, public calls and local retrieval."""

from functools import lru_cache
from importlib import import_module
from pathlib import PurePosixPath

from tree_sitter import Language, Parser

from .domain import Blocked, digest

GRAMMARS = {
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".go": "go",
    ".java": "java",
}
SWAPS = {
    b"+": b"-",
    b"-": b"+",
    b"*": b"/",
    b"<": b"<=",
    b">": b">=",
    b"<=": b"<",
    b">=": b">",
    b"==": b"!=",
    b"!=": b"==",
    b"===": b"!==",
    b"!==": b"===",
    b"&&": b"||",
    b"||": b"&&",
}


@lru_cache(maxsize=4)
def grammar(language):
    module = import_module("tree_sitter_" + language)
    return Language(module.language_typescript() if language == "typescript" else module.language())


def parse(path, raw):
    language = GRAMMARS[PurePosixPath(path).suffix]
    return Parser(grammar(language)).parse(raw).root_node


def walk(root):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.named_children))


def evidence(path, raw, names, test):
    """Find operations in a named function or direct invocations in test source."""
    root = parse(path, raw)
    if root.has_error:
        return
    for node in walk(root):
        if test:
            if node.type not in ("call_expression", "method_invocation"):
                continue
            target = node.child_by_field_name("function") or node.child_by_field_name("name")
            if target is None:
                continue
            symbol = target.text.decode().split(".")[-1]
            if symbol in names:
                yield symbol, node.start_point.row + 1
        elif node.type in (
            "function_declaration",
            "method_declaration",
            "arrow_function",
            "function_expression",
        ):
            parent = node.parent if node.type in ("arrow_function", "function_expression") else node
            name = parent.child_by_field_name("name")
            if not name or name.text.decode() not in names:
                continue
            body = node.child_by_field_name("body")
            if body is None:
                continue
            for op in walk(body):
                if op.type in (
                    "return_statement",
                    "binary_expression",
                    "assignment_expression",
                    "assignment_statement",
                    "throw_statement",
                    "if_statement",
                ):
                    yield name.text.decode(), op.start_point.row + 1
                    break


def mutants(path, raw):
    root = parse(path, raw)
    if root.has_error:
        raise Blocked(f"Cannot safely identify mutation sites in {path}")
    for node in walk(root):
        if node.type != "binary_expression":
            continue
        op = node.child_by_field_name("operator")
        if op is None or op.text not in SWAPS:
            continue
        # Subtraction is not a useful replacement for literal concatenation.
        if op.text == b"+" and any(
            child.type
            in {
                "string",
                "string_literal",
                "template_string",
                "interpreted_string_literal",
                "raw_string_literal",
            }
            for child in node.named_children
        ):
            continue
        replacement = SWAPS[op.text]
        body = raw[: op.start_byte] + replacement + raw[op.end_byte :]
        yield (
            dict(
                line=op.start_point.row + 1,
                column=op.start_point.column + 1,
                operator=op.text.decode(),
                replacement=replacement.decode(),
                digest=digest(body),
            ),
            body,
        )


def declarations(path, raw):
    """Only unambiguous, fixed-arity exported functions and public static methods."""
    root = parse(path, raw)
    if root.has_error:
        return
    language = GRAMMARS[PurePosixPath(path).suffix]
    module = path.rsplit(".", 1)[0].replace("/", ".")
    if language in ("java", "go"):
        package = next(
            (
                n.named_children[0].text.decode()
                for n in root.named_children
                if n.type in ("package_declaration", "package_clause") and n.named_children
            ),
            "",
        )
        if language == "go":
            if "/" in path or not package:
                return
            module = package
        elif package:
            module = package + "." + module.split(".")[-1]
        else:
            module = module.split(".")[-1]
    for n in root.named_children:
        if language == "java":
            if (
                n.type != "class_declaration"
                or n.child_by_field_name("name").text.decode() != module.split(".")[-1]
            ):
                continue
            for method in n.child_by_field_name("body").named_children:
                if method.type != "method_declaration":
                    continue
                modifiers = {
                    v.type for x in method.children if x.type == "modifiers" for v in x.children
                }
                if not {"public", "static"} <= modifiers:
                    continue
                params = method.child_by_field_name("parameters").named_children
                if all(x.type == "formal_parameter" for x in params):
                    yield (
                        module + "." + method.child_by_field_name("name").text.decode(),
                        len(params),
                    )
        elif language == "go":
            if n.type != "function_declaration":
                continue
            name = n.child_by_field_name("name").text.decode()
            params = n.child_by_field_name("parameters").named_children
            if name[0].isupper() and all(x.type == "parameter_declaration" for x in params):
                yield (
                    module + "." + name,
                    sum(max(1, len(x.children_by_field_name("name"))) for x in params),
                )
        elif n.type == "export_statement" and not any(x.type == "default" for x in n.children):
            decl = n.child_by_field_name("declaration")
            if decl is None:
                continue
            for item in decl.named_children if decl.type == "lexical_declaration" else [decl]:
                name = item.child_by_field_name("name")
                fn = (
                    item.child_by_field_name("value")
                    if item.type == "variable_declarator"
                    else item
                )
                if (
                    name is None
                    or fn is None
                    or fn.type
                    not in ("function_declaration", "arrow_function", "function_expression")
                ):
                    continue
                args = fn.child_by_field_name("parameters")
                if args is None:
                    if fn.child_by_field_name("parameter") is not None:
                        yield module + "." + name.text.decode(), 1
                    continue
                if all(
                    x.type in ("identifier", "required_parameter")
                    and x.child_by_field_name("value") is None
                    and not x.text.startswith(b"...")
                    for x in args.named_children
                ):
                    yield module + "." + name.text.decode(), len(args.named_children)
