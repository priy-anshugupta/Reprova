"""Mine literal calls from the base only. Never import a checkout in the CLI."""

import ast
import doctest
from pathlib import PurePosixPath

from .domain import Blocked, Check, canonical, safe
from .screen import inventory, production_path
from .trees import read_files

LIMIT = 24


def is_test(path):
    p = PurePosixPath(path)
    return (
        p.name.startswith("test_")
        or p.name.endswith("_test.py")
        or bool({"test", "tests"} & set(p.parts[:-1]))
    )


def parse(raw):
    try:
        return ast.parse(raw.decode("utf-8-sig")) if len(raw) <= 250_000 else None
    except (SyntaxError, ValueError, RecursionError):
        return None


def literal(node):
    value = ast.literal_eval(node)

    def valid(v):
        if type(v) is list:
            return all(valid(x) for x in v)
        if type(v) is dict:
            return all(type(k) is str and valid(x) for k, x in v.items())
        return v is None or type(v) in (int, str, bool, float)

    if not valid(value) or len(canonical(value)) > 512:
        raise ValueError("Expected a small JSON literal")
    return value


def call_example(node, expected, names):
    if not isinstance(node, ast.Call) or node.keywords:
        return
    fn = node.func
    if isinstance(fn, ast.Name):
        name = names.get(fn.id)
    elif isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in names:
        name = names[fn.value.id] + "." + fn.attr
    else:
        return
    if not name:
        return
    try:
        return name, [literal(x) for x in node.args], literal(expected)
    except (ValueError, TypeError, SyntaxError, RecursionError, OverflowError):
        return


def assertions(tree):
    names = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and not node.level and node.module:
            for item in node.names:
                names[item.asname or item.name] = node.module + "." + item.name
        elif isinstance(node, ast.Import):
            for item in node.names:
                names[item.asname or item.name.split(".")[0]] = (
                    item.name if item.asname else item.name.split(".")[0]
                )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        test = node.test
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq):
            yield call_example(test.left, test.comparators[0], names)


def examples(fn, full):
    doc = ast.get_docstring(fn) or ""
    try:
        for ex in doctest.DocTestParser().get_examples(doc):
            if not ex.want or ex.options:
                continue
            call = ast.parse(ex.source.strip(), mode="eval").body
            want = ast.parse(ex.want.strip(), mode="eval").body
            yield call_example(call, want, {fn.name: full})
    except (ValueError, SyntaxError, RecursionError):
        return


def neighbors(x):
    if type(x) is int:
        yield from (x - 1, x + 1, 0, 1, -1)
    elif type(x) is str:
        yield from ("", x.strip(), " " + x + " ", x.upper(), x + x)
    elif type(x) is list:
        yield from ([], x[:1], x + x[:1], x[::-1])
    elif type(x) is bool:
        yield not x


def boundaries(fn, parameter):
    """Exercise both sides of simple integer cutoffs without guessing the answer."""
    for node in ast.walk(fn):
        if not isinstance(node, ast.Compare):
            continue
        operands = [node.left, *node.comparators]
        for left, right in zip(operands, operands[1:], strict=False):
            for variable, expression in ((left, right), (right, left)):
                if not isinstance(variable, ast.Name) or variable.id != parameter:
                    continue
                try:
                    number = literal(expression)
                except (ValueError, TypeError, RecursionError, OverflowError):
                    continue
                if type(number) is int and abs(number) < 10**12:
                    yield from (number - 1, number, number + 1)


def discover(files, changed, tests, root, report="", *, allow_sparse=False):
    functions = {}
    seeds = []
    for path in sorted(changed):
        if path not in files or not (tree := parse(files[path])):
            continue
        module = (
            path.removeprefix(root + "/")
            .removesuffix(".py")
            .replace("/", ".")
            .removesuffix(".__init__")
        )
        if not all(
            k.isascii() and k.isidentifier() and not k.startswith("__") for k in module.split(".")
        ):
            continue
        for fn in tree.body:
            if (
                not isinstance(fn, ast.FunctionDef)
                or fn.name.startswith("_")
                or not fn.name.isascii()
            ):
                continue
            full = module + "." + fn.name
            functions[full] = fn
            seeds.extend(examples(fn, full))
    for raw in tests.values():
        if tree := parse(raw):
            seeds.extend(assertions(tree))
    seen = {}
    probes = []

    def add(call, args, want, observe=False):
        key = canonical([call, args])
        if key in seen:
            if not observe and canonical(want) != seen[key]:
                raise Blocked(
                    "Conflicting base examples. Use reprova init to specify the intended behavior."
                )
            return
        if len(probes) >= LIMIT:
            return
        seen[key] = canonical(want)
        name = ("observe_" if observe else "example_") + str(len(probes) + 1)
        probes.append(
            Check(
                id=name,
                role="preserve" if probes else "control",
                call=call,
                rule=("Compare returned value of " if observe else "Base example for ") + call,
                args=args,
                expected=want,
            )
        )

    for example in seeds:
        if example and example[0] in functions:
            add(*example)
    anchors = list(probes)
    # An integer/string annotation with one required positional argument also
    # permits exploratory inputs. No expected value is inferred for these.
    for call, fn in functions.items():
        args = [*fn.args.posonlyargs, *fn.args.args]
        if len(args) != 1 or fn.args.kwonlyargs or fn.args.vararg or fn.args.kwarg:
            continue
        for x in boundaries(fn, args[0].arg):
            add(call, [x], None, True)
        if not isinstance(args[0].annotation, ast.Name):
            continue
        samples = {"int": [0, -1, 1], "str": ["", "a", " a "], "bool": [False, True]}
        for x in samples.get(args[0].annotation.id, ()):
            add(call, [x], None, True)
    for anchor in anchors:
        for i, value in enumerate(anchor.args):
            for v in neighbors(value):
                args = list(anchor.args)
                args[i] = v
                add(anchor.call, args, None, True)
    if report:
        from .issue_probes import blocks, snippets

        # An unannotated base function can be selected by a literal report
        # even if there are no tests or doctests. Resolve only unique names.
        for source in [report, *[s for s, _, _ in list(blocks(report))[:30]]]:
            for name, args, _ in snippets(source, positional_only=True):
                matches = [
                    (call, fn)
                    for call, fn in functions.items()
                    if call.split(".")[-1] == name
                    and len(fn.args.args) + len(fn.args.posonlyargs) == len(args)
                ]
                if len(matches) != 1 or not args:
                    continue
                call = matches[0][0]
                if not any(c.call == call and len(c.args) == len(args) for c in probes):
                    for i, x in enumerate(args):
                        other = next(neighbors(x), None)
                        if other is not None and other != x:
                            add(call, [*args[:i], other, *args[i + 1 :]], None, True)
                            break
    if not allow_sparse and len(probes) < (1 if report else 2):
        raise Blocked(
            "NEEDS_INFO: No usable pair of base examples or typed inputs. Run reprova init --auto."
        )
    return probes


def production(repo, revision, root, *, paths=None):
    names = [
        p
        for p in (inventory(repo, revision, root) if paths is None else paths)
        if production_path(p)
        and not p.startswith(".")
        and p.split("/")[-1] not in {"conftest.py", "setup.py"}
    ]
    if not names:
        raise Blocked("NEEDS_INFO: No Python package at this revision. Run reprova init.")
    return read_files(repo, revision, names)


def generic(repo, base, changed, report="", route_tests=None):
    paths = [safe(p) for p in changed if p.endswith(".py") and not is_test(p)]
    if not paths:
        raise Blocked("NEEDS_INFO: No Python production changes. Use a reviewed case.")
    root = "src" if all(p.startswith("src/") for p in paths) else "."
    candidates = inventory(repo, base)
    files = production(
        repo,
        base,
        root,
        paths=candidates if root == "." else [p for p in candidates if p.startswith("src/")],
    )
    names = [p for p in candidates if is_test(p) and not p.startswith(".")][:100]
    tests = read_files(repo, base, names, tree_limit=8_000_000) if names else {}
    if route_tests is not None:
        route_tests.update(tests)
        if "conftest.py" in candidates:
            route_tests.update(read_files(repo, base, ["conftest.py"]))
    return (
        discover(files, paths, tests, root, report, allow_sparse=route_tests is not None),
        root,
        files,
    )
