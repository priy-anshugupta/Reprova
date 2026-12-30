"""Conservative, bounded reverse call graph built entirely from base Python files."""

import ast
from bisect import bisect_left
from collections import defaultdict, deque
from dataclasses import dataclass
from importlib.util import resolve_name

from .discover import parse


def dotted(expr):
    parts = []
    while isinstance(expr, ast.Attribute):
        parts.append(expr.attr)
        expr = expr.value
    if isinstance(expr, ast.Name):
        return ".".join([expr.id, *reversed(parts)])
    return ""


def imports(tree, package=""):
    names = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for a in node.names:
                first = a.name.split(".")[0]
                names[a.asname or first] = a.name if a.asname else first
        elif isinstance(node, ast.ImportFrom):
            try:
                name = resolve_name("." * node.level + (node.module or ""), package)
            except (ImportError, ValueError):
                continue
            for a in node.names:
                if a.name != "*":
                    names[a.asname or a.name] = name + "." + a.name
    return names


@dataclass
class Definition:
    path: str
    module: str
    owner: str
    node: ast.FunctionDef | ast.ClassDef

    @property
    def kind(self):
        if isinstance(self.node, ast.ClassDef):
            return "constructor"
        if not self.owner:
            return "function"
        decorators = {dotted(d).rsplit(".", 1)[-1] for d in self.node.decorator_list}
        if decorators & {"staticmethod", "classmethod"}:
            return "static"
        if "property" in decorators:
            return "property"
        return "instance"

    @property
    def public(self):
        return (
            not self.node.name.startswith("_")
            and not self.owner.startswith("_")
            and self.node.name not in {"main", "cli"}
        )


class Graph:
    def __init__(self, files, root):
        self.defs = {}
        self.aliases = {}
        self.reverse = defaultdict(set)
        self.modules = set()
        for path, raw in sorted(files.items()):
            if not path.endswith(".py") or path.startswith("rv_"):
                continue
            module = (
                path.removeprefix(root + "/")
                .removesuffix(".py")
                .replace("/", ".")
                .removesuffix(".__init__")
            )
            if not all(
                p.isascii() and p.isidentifier() and not p.startswith("__")
                for p in module.split(".")
            ):
                continue
            tree = parse(raw)
            if not tree:
                continue
            package = module if path.endswith("/__init__.py") else module.rpartition(".")[0]
            self.modules.add(module)
            for name, target in imports(tree, package).items():
                self.aliases[module + "." + name] = target
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    full = module + "." + node.name
                    self.defs[full] = Definition(path, module, "", node)
                    if isinstance(node, ast.ClassDef):
                        for fn in node.body:
                            if isinstance(fn, ast.FunctionDef):
                                self.defs[full + "." + fn.name] = Definition(
                                    path, module, node.name, fn
                                )
        for name, definition in self.defs.items():
            self._edges(name, definition)

    def resolve(self, name):
        """Follow explicit re-exports and aliases. Bound cycles and skip unknown libraries."""
        for _ in range(6):
            if name in self.defs or name in self.modules:
                return name
            prefix = name
            while prefix and prefix not in self.aliases:
                prefix = prefix.rpartition(".")[0]
            if not prefix:
                break
            name = self.aliases[prefix] + name[len(prefix) :]
        return ""

    def _edges(self, name, d):
        if d.kind == "constructor":
            self.reverse[name + ".__init__"].add(name)
            return
        module = d.module + "."
        owner = module + d.owner
        # Calls in nested functions are approximate and still need a dynamic hit.
        for call in ast.walk(d.node):
            if not isinstance(call, ast.Call):
                continue
            fn = dotted(call.func)
            if fn.startswith(("self.", "cls.")) and d.owner:
                target = owner + "." + fn.partition(".")[2]
            elif fn:
                target = module + fn
            elif isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Call):
                ctor = self.resolve(module + dotted(call.func.value.func))
                target = ctor + "." + call.func.attr
            else:
                continue
            resolved = self.resolve(target)
            if resolved in self.defs and resolved != name:
                self.reverse[resolved].add(name)

    def routes(self, scope, insertions, depth=3):
        points = {
            p: sorted(set(scope.get(p, []) + insertions.get(p, [])))
            for p in scope.keys() | insertions.keys()
        }
        queue = deque()
        for name, d in self.defs.items():
            if d.kind == "constructor" or d.path not in points:
                continue
            lines = points[d.path]
            pos = bisect_left(lines, d.node.lineno)
            if pos < len(lines) and lines[pos] <= d.node.end_lineno:
                queue.append((name,))
        paths = {}
        while queue:
            chain = queue.popleft()
            name = chain[0]
            if name in paths:
                continue
            paths[name] = chain
            if len(chain) <= depth:
                queue.extend((caller, *chain) for caller in sorted(self.reverse[name]))
        return {name: chain for name, chain in paths.items() if self.defs[name].public}
