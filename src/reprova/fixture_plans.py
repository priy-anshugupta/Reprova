"""Translate simple base-test setup into bounded data, never Python test source."""

import ast
from pathlib import PurePosixPath

from .call_graph import dotted, imports
from .discover import literal
from .domain import Check, canonical, digest

BAD = (ValueError, TypeError, RecursionError, OverflowError, SyntaxError)


def fixture_defs(path, tree):
    names = imports(tree)
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or len(fn.decorator_list) != 1:
            continue
        deco = fn.decorator_list[0]
        if isinstance(deco, ast.Call):
            if deco.args or deco.keywords:
                continue
            deco = deco.func
        name = dotted(deco)
        top, _, rest = name.partition(".")
        if names.get(top, top) + ("." + rest if rest else "") != "pytest.fixture":
            continue
        yield fn.name, (path, fn, names)


def target(graph, expr, names):
    first, _, rest = dotted(expr).partition(".")
    if first not in names:
        return ""
    symbol = names[first] + ("." + rest if rest else "")
    return graph.resolve(symbol) or graph.resolve("src." + symbol)


class Setup:
    def __init__(self, graph, fixtures):
        self.graph = graph
        self.fixtures = fixtures
        self.objects = []
        self.cache = {}
        self.sources = {}

    def load(self, name, depth=0):
        if name in self.cache:
            return self.cache[name]
        if (
            name not in self.fixtures
            or depth >= 5
            or len(self.sources) >= 8
            or name in self.sources
        ):
            raise ValueError("Unknown or cyclic fixture dependency")
        path, fn, names = self.fixtures[name]
        self.sources[name] = path
        body = fn.body
        if ast.get_docstring(fn) is not None:
            body = body[1:]
        if len(body) != 1 or not isinstance(body[0], ast.Return) or fn.args.vararg or fn.args.kwarg:
            raise ValueError("Only a direct fixture return is supported")
        values = {a.arg: self.load(a.arg, depth + 1) for a in [*fn.args.args, *fn.args.kwonlyargs]}
        self.cache[name] = self.value(body[0].value, names, values)
        return self.cache[name]

    def arguments(self, node, names, values, depth=0):
        if len(node.args) + len(node.keywords) > 10 or any(k.arg is None for k in node.keywords):
            raise ValueError("Unsupported fixture arguments")
        return [
            [self.value(x, names, values, depth) for x in node.args],
            {k.arg: self.value(k.value, names, values, depth) for k in node.keywords},
        ]

    def value(self, node, names, values, depth=0):
        if isinstance(node, ast.Name) and node.id in values:
            return values[node.id]
        if isinstance(node, ast.Call):
            name = target(self.graph, node.func, names)
            definition = self.graph.defs.get(name)
            if (
                depth >= 4
                or not definition
                or not definition.public
                or definition.kind != "constructor"
            ):
                raise ValueError("Only a known public base class can be constructed")
            args = self.arguments(node, names, values, depth + 1)
            if len(self.objects) >= 6:
                raise ValueError("Too many fixture objects")
            self.objects.append([definition.module, definition.path, definition.node.name, args])
            return {"$object": len(self.objects) - 1}
        value = literal(node)
        if isinstance(value, dict) and "$object" in value:
            raise ValueError("Reserved fixture marker")
        return value

    def plan(self, call, fn, names, routes, path):
        used = {n.id for n in ast.walk(call) if isinstance(n, ast.Name)}
        values = {
            a.arg: self.load(a.arg)
            for a in [*fn.args.args, *fn.args.kwonlyargs]
            if a.arg in used and a.arg in self.fixtures
        }
        name = target(self.graph, call.func, names)
        receiver = None
        ctor = [[], {}]
        if isinstance(call.func, ast.Attribute):
            obj = values.get(dotted(call.func.value))
            if isinstance(obj, dict) and "$object" in obj:
                receiver = obj["$object"]
                module, _, cls, ctor = self.objects[receiver]
                name = module + "." + cls + "." + call.func.attr
        if name not in routes:
            return
        d = self.graph.defs[name]
        if (receiver is None and d.kind not in {"function", "static", "constructor"}) or (
            receiver is not None and d.kind != "instance"
        ):
            return
        args = self.arguments(call, names, values)
        if not self.sources and not self.objects:
            return
        data = [d.module, d.path, d.owner, d.node.name, d.kind, ctor, args, self.objects, receiver]
        raw = canonical(data)
        if len(raw) > 1900:
            return
        ident = "observe_route_fixture_" + digest(raw)[:14]
        check = Check(
            id=ident,
            role="preserve",
            call="rv_fixtures.probe",
            args=data,
            expected=None,
            rule=("Base setup for " + name)[:490],
        )
        info = dict(
            chain=list(routes[name]),
            source=path,
            kind=d.kind,
            fixtures=self.sources,
            objects=self.objects,
            receiver=receiver,
        )
        return check, info


def proposals(graph, trees, routes):
    definitions = {p: dict(fixture_defs(p, t)) for p, t in trees.items()}
    for path, tree in trees.items():
        if PurePosixPath(path).name == "conftest.py":
            continue
        names = imports(tree)
        fixtures = {}
        for parent in reversed(PurePosixPath(path).parents):
            fixtures.update(definitions.get(str(parent / "conftest.py"), {}))
        fixtures.update(definitions[path])
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith("test"):
                continue
            aliases = {**names, **imports(fn)}
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                try:
                    result = Setup(graph, fixtures).plan(call, fn, aliases, routes, path)
                    if result:
                        yield result
                except BAD:
                    continue
