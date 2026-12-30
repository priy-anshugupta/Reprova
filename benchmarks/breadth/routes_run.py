"""Freeze entry points using base-side hunk positions, then replay the original cohort."""

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from collect import HERE, PROJECTS, ROOT, draw, location, public
from run import compact, freeze, plan

from reprova.bootstrap import ensure
from reprova.domain import Blocked, canonical, digest
from reprova.reach import changed_lines
from reprova.routes import attach, discover_routes, test_sources
from reprova.screen import execute, package_tree, paired
from reprova.trees import hashes

HOLDOUT = "--holdout" in sys.argv
OUT = HERE.parent / "routes" / ("holdout" if HOLDOUT else ".")
CACHE = ROOT / "routes"


def snapshot(item, key):
    repo = location(item["project"])
    package = item["package"]
    tree = package_tree(repo, item[key], package)
    if package == "src/attr":
        tree.update(package_tree(repo, item[key], "src/attrs"))
    return tree


def stage(item):
    package = item["package"]
    root = "src" if package.startswith("src/") and package != "src/packaging" else "."
    repo = location(item["project"])
    initial, adapters = plan(item)
    original = snapshot(item, "base")
    insertions = {}
    scopes = changed_lines(repo, item["base"], item["head"], item["paths"], insertions)
    tests = test_sources(repo, item["base"], item["paths"])
    probes, details = discover_routes(
        original, root, scopes[0], insertions, tests, initial, fixtures=False
    )
    if probes:
        attach([adapters])
    lock = dict(
        pr=item["project"] + "#" + str(item["number"]),
        base=item["base"],
        head=item["head"],
        source=digest(canonical(hashes(original))),
        fixtures=digest(canonical(hashes(tests))),
        scope=digest(canonical(scopes)),
        adapters=hashes(adapters),
        checks=digest(canonical([c.model_dump() for c in initial + probes])),
        initial=[c.id for c in initial],
        routes=details,
    )
    return lock, root, scopes, initial + probes, adapters, original


def run(item, stage, backend):
    lock, root, scopes, checks, adapters, original = stage
    key = digest(canonical([lock, backend]))
    path = CACHE / (key + ".json")
    if path.exists():
        return json.loads(path.read_bytes())
    result = dict(
        key=key, pr=lock["pr"], scope=scopes, initial=lock["initial"], guided=list(lock["routes"])
    )
    try:
        trees = [original, snapshot(item, "head")]
        for tree in trees:
            if tree.keys() & adapters.keys():
                raise Blocked("Reserved adapter path")
            tree.update(adapters)

        def observe(order):
            return [
                execute(tree, order, root, backend, targets=scope)
                for tree, scope in zip(trees, scopes, strict=True)
            ]

        pair = observe(checks)
        result["pair"] = list(map(compact, pair))
        if any(
            r["finding"] in {"NEW_MISMATCH", "NOW_MATCHES", "BEHAVIOR_CHANGED"}
            for r in paired(*pair, checks)
        ):
            result["reverse"] = list(map(compact, observe(checks[::-1])))
    except (Blocked, ValueError, OSError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)[:200]
    path.write_bytes(canonical(result))
    return result


def fresh():
    OUT.mkdir(exist_ok=True)
    original = json.loads((HERE / "pins.json").read_bytes())["items"]
    if (OUT / "pins.json").exists():
        raw = (CACHE / "pins.json").read_bytes()
        pins = json.loads((OUT / "pins.json").read_bytes())
        items = json.loads(raw)
        if digest(raw) != pins["cohort"] or [public(item) for item in items] != pins["items"]:
            raise ValueError("Held-out inputs changed")
        return items

    def group(project):
        return draw(project, exclude=original, limit=2, cache_name="routes-selection.json")

    with ThreadPoolExecutor(max_workers=3) as pool:
        items = [r for rows in pool.map(group, PROJECTS) for r in rows]
    if len(items) != 26 or len({r["head"] for r in items}) != 26:
        raise ValueError("Incomplete held-out sample")
    raw = canonical(items)
    pins = dict(cohort=digest(raw), items=[public(item) for item in items])
    path = OUT / "pins.json"
    with path.open("x", encoding="utf8") as stream:
        json.dump(pins, stream, indent=2)
    (CACHE / "pins.json").write_bytes(raw)
    return items


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    raw = (ROOT / "pins.json").read_bytes()
    items = json.loads(raw)
    if digest(raw) != json.loads((HERE / "pins.json").read_bytes())["cohort"] or freeze(
        items
    ) != json.loads((HERE / "plans.json").read_bytes()):
        raise ValueError("Frozen cohort changed")
    if HOLDOUT:
        items = fresh()
    backend = ensure()
    backend.pop("built")
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=2 if HOLDOUT else 4) as pool:
        staged = []
        for i, data in enumerate(pool.map(stage, items), 1):
            staged.append(data)
            if i % 10 == 0:
                print("planned", i, sum(bool(x[0]["routes"]) for x in staged), flush=True)
        locks = [x[0] for x in staged]
        path = OUT / "plans.json"
        if path.exists():
            if json.loads(path.read_bytes()) != locks:
                raise ValueError("Discovery inputs changed")
        else:
            with path.open("x", encoding="utf8") as f:
                json.dump(locks, f, indent=2)
        print("frozen", len(locks), round(time.monotonic() - start), flush=True)
        results = []
        for i, row in enumerate(pool.map(lambda item, s: run(item, s, backend), items, staged), 1):
            results.append(row)
            print(i, row["pr"], len(row["guided"]), row.get("error", "ok"), flush=True)
    (OUT / "measured.json").write_bytes(canonical(dict(backend=backend, rows=results)))


if __name__ == "__main__":
    main()
