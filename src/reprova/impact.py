"""Advisory test discovery on both sides of an already sealed comparison."""

import ast
import json
import posixpath
import re
import subprocess
from collections import defaultdict, deque
from pathlib import PurePosixPath

from . import engine
from .domain import Blocked, Case, digest
from .draft import atlas_index
from .retrieval import StaleIndex
from .trees import apply, hashes, snapshot


def graph(files, root):
    modules = {}
    reverse = defaultdict(set)
    missing = []
    for name in files:
        path = name.removeprefix(root + "/") if root != "." else name
        modules[name] = path[:-3].replace("/", ".").removesuffix(".__init__")
    known = {module: path for path, module in modules.items()}
    for name, source in files.items():
        try:
            tree = ast.parse(source)
        except (ValueError, SyntaxError, RecursionError):
            missing.append(name)
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                deps = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                prefix = node.module or ""
                if node.level:
                    package = modules[name].split(".")
                    remove = node.level - int(name.endswith("/__init__.py"))
                    base = package[:-remove] if remove else package
                    prefix = ".".join([*base, prefix]).strip(".")
                deps = [prefix, *[(prefix + "." + alias.name).strip(".") for alias in node.names]]
            else:
                continue
            for dep in deps:
                if dep in known:
                    reverse[known[dep]].add(name)
    return reverse, missing


def native_graph(files):
    """Conservative import hints, never used to decide a verdict."""
    reverse = defaultdict(set)
    for path, raw in files.items():
        text = raw.decode("utf8", errors="replace")
        if path.endswith((".ts", ".js", ".mjs", ".cjs")):
            for spec in re.findall(
                r"""(?:from\s*|require\s*\(\s*|import\s*(?:\(\s*)?)['"](\.[^'"]+)['"]""", text
            ):
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
                stem = target.removesuffix(".js")
                for base in (stem, stem + "/index"):
                    for ext in ("", ".ts", ".js", ".mjs", ".cjs"):
                        if base + ext in files:
                            reverse[base + ext].add(path)
        elif path.endswith(".java"):
            for name in set(re.findall(r"\b[A-Z]\w*", text)):
                reverse[name].add(path)
        elif path.endswith("_test.go"):
            reverse[posixpath.dirname(path)].add(path)
    for path in files:
        if path.endswith(".java"):
            reverse[path].update(reverse[PurePosixPath(path).stem])
        if path.endswith(".go"):
            reverse[path].update(reverse[posixpath.dirname(path)])
    return reverse, []


def nearby(files, root, changed, tests, language="python"):
    edges, missing = graph(files, root) if language == "python" else native_graph(files)
    queue = deque((path, [path]) for path in sorted(changed))
    seen = set(changed)
    links = {}
    while queue:
        path, chain = queue.popleft()
        for child in sorted(edges[path] - seen):
            seen.add(child)
            route = [*chain, child]
            if child in tests:
                links[child] = route
            if len(route) < 4:
                queue.append((child, route))
    return links, missing


def atlas_links(files, changed, tests):
    result = set()
    if len(changed) > 5:
        raise Blocked("CodeAtlas impact supports at most five changed files")
    for attempt in range(2):
        try:
            with atlas_index(files) as (_, call):
                for path in sorted(changed):
                    data = call("impact", path, "--depth", "2", "--json")
                    if data["target"]["file"] != path or not isinstance(data["tests"], list):
                        raise Blocked("Unexpected impact target or test inventory")
                    for name in data["tests"]:
                        if not isinstance(name, str) or name not in files:
                            raise Blocked("Unregistered test in CodeAtlas result")
                        if name in tests:
                            result.add(name)
            break
        except StaleIndex:
            if attempt:
                raise
            result.clear()
    return result


def plan(run_id, repo, patch, strategy="builtin", fallback=False):
    requested = strategy
    if strategy not in ("builtin", "atlas"):
        raise ValueError("Use builtin or atlas")
    folder = engine.stored(run_id)
    result = json.loads((folder / "result.json").read_bytes())
    seal = json.loads((folder / "seal.json").read_bytes())
    if result["patch"] != digest(patch):
        raise Blocked("Use the patch from this review")
    case = Case.model_validate(seal["case"])
    base = snapshot(case, repo)
    if hashes(base) != seal["source"]:
        raise Blocked("Source differs from reviewed snapshot")
    candidate = apply(base, patch, case.source)
    changed = {k for k in base if base[k] != candidate[k]}
    mandatory = {c.node.split("::")[0] for c in case.checks if c.node}
    tests = mandatory | {p for p in set(base) - set(case.source) if case.adapter.is_test(p)}
    ranked = {}
    notes = []
    trees = [("base", base), ("candidate", candidate)]
    for side, tree in trees:
        paths, missing = nearby(tree, case.import_root, changed, tests, case.language)
        for name, route in paths.items():
            ranked.setdefault(name, {})[side] = route
        if missing:
            notes.append(f"{side} could not parse {len(missing)} files")
    if strategy == "atlas":
        try:
            links = {side: atlas_links(tree, changed, tests) for side, tree in trees}
        except (
            Blocked,
            OSError,
            subprocess.TimeoutExpired,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:
            if not fallback:
                raise Blocked("Atlas impact unavailable") from exc
            notes.append("CodeAtlas failed. Using built-in links only.")
            strategy = "builtin"
        else:
            for side, linked in links.items():
                for path in linked:
                    ranked.setdefault(path, {}).setdefault("atlas", []).append(side)

    def distance(name):
        return min(
            (len(ranked[name][s]) - 1 for s in ("base", "candidate") if s in ranked[name]),
            default=4,
        )

    order = sorted(ranked, key=lambda p: (distance(p), p))
    return dict(
        run_id=run_id,
        requested=requested,
        strategy=strategy,
        advisory=True,
        warnings=notes,
        tests=[dict(path=p, links=ranked[p], has_required_node=p in mandatory) for p in order[:20]],
        omitted=max(0, len(order) - 20),
        unlinked=sorted(tests - set(order)),
    )
