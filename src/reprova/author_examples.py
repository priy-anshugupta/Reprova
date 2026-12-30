"""Project literal examples from tests as author evidence. Never run the test files."""

import ast
import textwrap

from .discover import is_test, literal, parse
from .domain import Blocked, Check, canonical
from .screen import inventory
from .trees import read_files

EXTENSIONS = frozenset(
    "abbr admonition attr_list def_list extra fenced_code footnotes md_in_html meta nl2br sane_lists smarty tables toc wikilinks".split()
)
FORMAT = frozenset(
    "keyword_case identifier_case strip_comments strip_whitespace reindent use_space_around_operators".split()
)


def value(expr, names):
    if isinstance(expr, ast.Name):
        return names[expr.id]
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Attribute)
        and isinstance(expr.func.value, ast.Name)
    ):
        if (
            expr.func.value.id == "sqlparse"
            and expr.func.attr in ("format", "split")
            and len(expr.args) == 1
        ):
            text = value(expr.args[0], names)
            kwargs = {kw.arg: literal(kw.value) for kw in expr.keywords}
            if (
                isinstance(text, str)
                and kwargs.keys() <= FORMAT
                and all(
                    type(v) is bool or v in ("upper", "lower", "capitalize")
                    for v in kwargs.values()
                )
            ):
                return ("sqlparse." + expr.func.attr, text, kwargs)
    return literal(expr)


def statements(fn, defaults):
    names = {}
    for stmt in fn.body:
        try:
            if (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                key = stmt.targets[0].id
                names.pop(key, None)
                names[key] = value(stmt.value, names)
            elif isinstance(stmt, ast.Assert):
                test = stmt.test
                if (
                    isinstance(test, ast.Compare)
                    and len(test.ops) == 1
                    and isinstance(test.ops[0], ast.Eq)
                ):
                    a, b = value(test.left, names), value(test.comparators[0], names)
                    if isinstance(b, tuple):
                        a, b = b, a
                    if isinstance(a, tuple) and type(b) in (str, list):
                        yield (*a, b)
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call = stmt.value
                if not (
                    isinstance(call.func, ast.Attribute)
                    and call.func.attr == "assertMarkdownRenders"
                    and len(call.args) == 2
                    and defaults is not None
                ):
                    continue
                text, html = (value(x, names) for x in call.args)
                options = {**defaults, **{kw.arg: literal(kw.value) for kw in call.keywords}}
                extensions = options.get("extensions", [])
                if (
                    not options.keys() <= {"extensions"}
                    or not isinstance(extensions, list)
                    or not all(isinstance(s, str) and s in EXTENSIONS for s in extensions)
                    or not isinstance(text, str)
                    or not isinstance(html, str)
                ):
                    continue
                yield (
                    "markdown.markdown",
                    textwrap.dedent(text).strip("\n"),
                    {"extensions": ["markdown.extensions." + s for s in extensions]},
                    textwrap.dedent(html).strip("\n"),
                )
        except (KeyError, TypeError, ValueError, RecursionError, OverflowError):
            continue


def extract(files, package):
    cases = {}
    for path, raw in files.items():
        tree = parse(raw)
        if tree is None:
            continue
        for parent in [tree, *[n for n in tree.body if isinstance(n, ast.ClassDef)]]:
            defaults = {}
            for stmt in parent.body:
                if isinstance(stmt, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "default_kwargs" for t in stmt.targets
                ):
                    try:
                        defaults = literal(stmt.value)
                    except (ValueError, TypeError, RecursionError, OverflowError):
                        defaults = None
            for fn in parent.body:
                if not (isinstance(fn, ast.FunctionDef) and fn.name.startswith("test")):
                    continue
                for spec in statements(fn, defaults):
                    if spec[0].startswith(package + "."):
                        cases[canonical(spec)] = (spec, path, fn.name)
    return cases


def added(repo, base, head, paths, package):
    if package not in ("sqlparse", "markdown"):
        return []
    changed = {p for p in paths if p.endswith(".py") and is_test(p)}
    if not changed:
        return []
    if len(changed) > 40:
        raise Blocked("Too many changed test files for example projection.")

    def at(rev):
        names = sorted(changed.intersection(inventory(repo, rev)))
        return extract(read_files(repo, rev, names, tree_limit=4000000), package) if names else {}

    previous = at(base)
    current = at(head)
    checks = []
    for key, ((call, arg, kwargs, want), path, fn) in current.items():
        if key in previous:
            continue
        checks.append(
            Check(
                id=f"author_{len(checks) + 1}",
                role="preserve",
                rule=f"{path}::{fn}"[:490],
                call=call,
                args=[arg],
                kwargs=kwargs,
                expected=want,
            )
        )
        if len(checks) == 12:
            break
    return checks
