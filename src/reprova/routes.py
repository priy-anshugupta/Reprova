"""Find runnable public entry points without importing the repository or trusting test code."""

import ast
import itertools
from collections import defaultdict
from pathlib import Path

from . import fixture_plans
from .call_graph import Graph, dotted, imports
from .discover import boundaries, is_test, literal, neighbors, parse
from .domain import Blocked, Check, canonical, digest, safe
from .trees import git, read_files

ADAPTER = "rv_discovered.py"
EMPTY = ([], {})
BAD = (ValueError, TypeError, OverflowError, RecursionError, SyntaxError)


def test_sources(repo, base, paths, *, fixtures=False):
    """Read a bounded sample of base test blobs. A large file cannot crowd out the others."""
    raw = git(repo, "ls-tree", "-rlz", base, "--", ".")
    stems = {Path(p).stem for p in paths}
    candidates = []
    for record in raw.split(b"\0"):
        if not record:
            continue
        meta, _, name = record.partition(b"\t")
        if not name.endswith(b".py") or not meta.startswith((b"100644 blob ", b"100755 blob ")):
            continue
        try:
            path = safe(name.decode())
        except ValueError:
            continue
        if is_test(path) or (fixtures and path == "conftest.py"):
            size = int(meta.split()[-1])
            if size <= 250000:
                stem = Path(path).stem.removeprefix("test_").removesuffix("_test")
                candidates.append((stem not in stems, path, size))
    names = []
    left = 4000000
    for _, path, size in sorted(candidates):
        if size <= left:
            names.append(path)
            left -= size
        if len(names) == 80:
            break
    return read_files(repo, base, names, tree_limit=4000000) if names else {}


def arguments(call, values):
    def value(node):
        if isinstance(node, ast.Name) and node.id in values:
            return values[node.id]
        return literal(node)

    if len(call.args) + len(call.keywords) > 10 or any(not k.arg for k in call.keywords):
        raise ValueError("Unbounded arguments")
    return [value(n) for n in call.args], {k.arg: value(k.value) for k in call.keywords}


def parameters(fn):
    for deco in fn.decorator_list:
        if (
            isinstance(deco, ast.Call)
            and dotted(deco.func).endswith(".parametrize")
            and len(deco.args) >= 2
        ):
            try:
                keys = literal(deco.args[0])
                if isinstance(keys, str):
                    keys = [k.strip() for k in keys.split(",")]
                if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
                    continue
                for row in (
                    deco.args[1].elts[:8] if isinstance(deco.args[1], (ast.List, ast.Tuple)) else []
                ):
                    nodes = (
                        row.elts
                        if len(keys) > 1 and isinstance(row, (ast.Tuple, ast.List))
                        else [row]
                    )
                    if len(nodes) == len(keys):
                        yield {key: literal(node) for key, node in zip(keys, nodes, strict=True)}
            except BAD:
                continue


def mine(graph, trees, routes):
    found = defaultdict(list)
    constructors = defaultdict(list)

    def resolve(expr, names):
        first, _, rest = dotted(expr).partition(".")
        if first not in names:
            return ""
        raw = names[first] + ("." + rest if rest else "")
        return graph.resolve(raw) or graph.resolve("src." + raw)

    for path, tree in trees.items():
        aliases = imports(tree)
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith("test"):
                continue
            names = {**aliases, **imports(fn)}
            for values in list(parameters(fn)) or [{}]:
                objects = {}
                for stmt in fn.body:
                    for call in ast.walk(stmt):
                        if not isinstance(call, ast.Call):
                            continue
                        try:
                            args = arguments(call, values)
                            target = resolve(call.func, names)
                            ctor = EMPTY
                            if isinstance(call.func, ast.Attribute):
                                obj = call.func.value
                                instance = objects.get(dotted(obj))
                                if isinstance(obj, ast.Call):
                                    instance = (resolve(obj.func, names), arguments(obj, values))
                                if instance:
                                    cls, ctor = instance
                                    target = cls + "." + call.func.attr
                            if target in graph.defs and graph.defs[target].kind == "constructor":
                                if len(constructors[target]) < 12:
                                    constructors[target].append(args)
                            if target in routes and len(found[target]) < 24:
                                found[target].append((ctor, args, path))
                        except BAD:
                            continue
                    if (
                        isinstance(stmt, ast.Assign)
                        and len(stmt.targets) == 1
                        and isinstance(stmt.targets[0], ast.Name)
                    ):
                        key = stmt.targets[0].id
                        objects.pop(key, None)
                        values.pop(key, None)
                        try:
                            if isinstance(stmt.value, ast.Call):
                                cls = resolve(stmt.value.func, names)
                                if cls in graph.defs and graph.defs[cls].kind == "constructor":
                                    objects[key] = (cls, arguments(stmt.value, values))
                            else:
                                values[key] = literal(stmt.value)
                        except BAD:
                            pass
    return found, constructors


def samples(fn, param):
    label = param.arg.lower()
    annotation = dotted(param.annotation).split(".")[-1]
    if annotation == "bool":
        return [False, True]
    if annotation == "str" or label in {
        "s",
        "text",
        "name",
        "value_str",
        "string",
        "sep",
        "filename",
        "key",
        "version",
        "pattern",
    }:
        return ["a", "", " abc ", "1.2.3", "hello world"]
    if annotation in {"list", "Iterable", "Sequence"} or label in {
        "seq",
        "data",
        "iterable",
        "items",
        "values",
        "numbers",
        "args",
        "collection",
    }:
        return [[1, 2, 3], [], [1, 1, 2], "abc"]
    cutoffs = [n for n in itertools.islice(boundaries(fn, param.arg), 6) if abs(n) <= 1000]
    if (
        cutoffs
        or annotation in {"int", "float"}
        or label
        in {
            "n",
            "x",
            "y",
            "i",
            "limit",
            "size",
            "length",
            "index",
            "count",
            "offset",
            "start",
            "end",
            "k",
            "width",
            "major",
            "minor",
            "patch",
        }
    ):
        return [*cutoffs, 2, 1, 0, -1]
    return ["abc", 1, [1, 2, 3], 0, ""]


def synthetic(fn, skip=False):
    if not fn:
        yield EMPTY
        return
    args = [*fn.args.posonlyargs, *fn.args.args][int(skip) :]
    required = args[: len(args) - len(fn.args.defaults)]
    keywords = [
        a for a, b in zip(fn.args.kwonlyargs, fn.args.kw_defaults, strict=True) if b is None
    ]
    if len(required) + len(keywords) > 5:
        return
    if not required and not keywords:
        yield EMPTY
        if args:
            required = args[:1]
        else:
            return
    options = [samples(fn, p) for p in required + keywords]
    for i in range(6):
        row = [v[i % len(v)] for v in options]
        yield (
            row[: len(required)],
            {p.arg: v for p, v in zip(keywords, row[len(required) :], strict=True)},
        )


def inputs(graph, name, found, constructors):
    d = graph.defs[name]
    yield from found[name]
    owner = d.module + "." + d.owner
    init = graph.defs.get((name if d.kind == "constructor" else owner) + ".__init__")
    if d.kind in {"instance", "property"}:
        ctors = constructors[owner] or list(synthetic(init.node if init else None, True))
    else:
        ctors = [EMPTY]
    if d.kind == "constructor":
        calls = synthetic(init.node if init else None, True)
    elif d.kind == "property":
        calls = [EMPTY]
    else:
        calls = synthetic(
            d.node,
            d.kind == "instance" or any(dotted(a) == "classmethod" for a in d.node.decorator_list),
        )
    for i, args in enumerate(calls):
        if ctors:
            yield ctors[i % len(ctors)], args, "signature"
    for ctor, (args, kwargs), _ in found[name][:4]:
        for i, arg in enumerate(args):
            for v in neighbors(arg):
                yield ctor, ([*args[:i], v, *args[i + 1 :]], kwargs), "neighbor"


def accepts(fn, arguments, skip=False):
    """Reject impossible bindings and primitive type mismatches before Docker."""
    if fn is None:
        return True
    args, kwargs = arguments
    spec = fn.args
    pos = [*spec.posonlyargs, *spec.args][int(skip) :]
    if len(args) > len(pos) and not spec.vararg:
        return False
    bound = {p.arg: v for p, v in zip(pos, args, strict=False)}
    legal = {p.arg for p in [*spec.args, *spec.kwonlyargs]}
    if bound.keys() & kwargs.keys() or (not spec.kwarg and kwargs.keys() - legal):
        return False
    bound.update(kwargs)
    required = pos[: max(0, len(pos) - len(spec.defaults))]
    required.extend(p for p, v in zip(spec.kwonlyargs, spec.kw_defaults, strict=True) if v is None)
    if any(p.arg not in bound for p in required):
        return False
    types = {
        "bool": (bool,),
        "int": (int,),
        "float": (float, int),
        "str": (str,),
        "list": (list,),
        "dict": (dict,),
        "bytes": (bytes,),
    }
    for p in [*pos, *spec.kwonlyargs]:
        if p.arg not in bound:
            continue
        hint = p.annotation
        if isinstance(hint, ast.Subscript):
            if dotted(hint.value).split(".")[-1] == "Literal":
                choices = hint.slice.elts if isinstance(hint.slice, ast.Tuple) else [hint.slice]
                if all(isinstance(v, ast.Constant) for v in choices) and not any(
                    type(v.value) is type(bound[p.arg]) and v.value == bound[p.arg] for v in choices
                ):
                    return False
            hint = hint.value
        typ = dotted(hint)
        if typ in types and type(bound[p.arg]) not in types[typ]:
            return False
    return True


def viable(graph, name, ctor, args, source, found):
    d = graph.defs[name]
    if d.kind in {"instance", "constructor", "property"}:
        cls = name if d.kind == "constructor" else name.rsplit(".", 1)[0]
        init = graph.defs.get(cls + ".__init__")
        if not accepts(
            init.node if init else None, args if d.kind == "constructor" else ctor, True
        ):
            return False
    if d.kind != "constructor":
        skip = d.kind in {"instance", "property"} or any(
            dotted(dec) == "classmethod" for dec in d.node.decorator_list
        )
        if not accepts(d.node, args, skip):
            return False
    if source != "signature":
        return True
    # Prefer concrete test examples for object-heavy APIs and decorated functions.
    if found[name] or d.module.split(".")[-1] in {"cli", "__main__"}:
        return False
    if d.kind == "constructor" and not any(
        k in graph.defs for k in (name + ".__str__", name + ".__iter__")
    ):
        return False
    if any(
        dotted(dec).split(".")[-1] in {"command", "group", "contextmanager"}
        for dec in d.node.decorator_list
    ):
        return False
    return True


def discover_routes(
    files,
    root,
    scope,
    insertions,
    tests,
    existing=(),
    budget=12,
    *,
    fixtures=True,
    entry_points=None,
):
    if not 1 <= budget <= 16:
        raise ValueError("Choose a discovery budget of 1–16")
    graph = Graph(files, root)
    routes = graph.routes(scope, insertions)
    if entry_points is not None:
        entry_points.update(routes)
    if not routes:
        return [], {}
    trees = {p: t for p, raw in tests.items() if (t := parse(raw)) is not None}
    found, ctors = mine(graph, trees, routes)

    def rank(name):
        d = graph.defs[name]
        return (not bool(found[name]), len(routes[name]), d.kind == "constructor", name)

    streams = {name: inputs(graph, name, found, ctors) for name in sorted(routes, key=rank)[:48]}
    seen = {canonical([c.call, c.args, c.kwargs]) for c in existing}
    probes = []
    details = {}
    guesses = defaultdict(int)
    if fixtures:
        for check, info in fixture_plans.proposals(graph, trees, routes):
            if check.id not in details:
                probes.append(check)
                details[check.id] = info
            if len(probes) >= min(6, budget):
                break
    while streams and len(probes) < budget:
        for name, stream in list(streams.items()):
            d = graph.defs[name]
            for ctor, args, source in stream:
                key = canonical([name, ctor, args])
                if key in seen or len(key) > 1900:
                    continue
                if d.kind == "function" and canonical([name, *args]) in seen:
                    continue
                if fixtures:
                    if not viable(graph, name, ctor, args, source, found):
                        continue
                    if source in {"signature", "neighbor"}:
                        if guesses[name] >= 3:
                            continue
                        guesses[name] += 1
                seen.add(key)
                ident = "observe_route_" + digest(key)[:14]
                probes.append(
                    Check(
                        id=ident,
                        call="rv_discovered.probe",
                        role="preserve",
                        args=[
                            d.module,
                            d.path,
                            d.owner,
                            d.node.name,
                            d.kind,
                            list(ctor),
                            list(args),
                        ],
                        expected=None,
                        rule=("Explore " + " -> ".join(routes[name]))[:490],
                    )
                )
                details[ident] = dict(chain=list(routes[name]), source=source, kind=d.kind)
                break
            else:
                del streams[name]
            if len(probes) == budget:
                break
    return probes, details


def attach(trees, *, fixtures=False):
    reserved = {
        ADAPTER,
        "src/" + ADAPTER,
        "rv_discovered/__init__.py",
        "src/rv_discovered/__init__.py",
    }
    if fixtures:
        reserved.update([p.replace("rv_discovered", "rv_fixtures") for p in reserved])
    if any(reserved.intersection(tree) for tree in trees):
        raise Blocked("Reserved discovery adapter path")
    adapter = Path(__file__).with_name("_route_worker.py").read_bytes()
    for tree in trees:
        tree[ADAPTER] = adapter
        if fixtures:
            tree["rv_fixtures.py"] = Path(__file__).with_name("_fixture_worker.py").read_bytes()
