"""Run frozen probes, precomputing the bounded candidate pool for retrospective replay."""

import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from collect import HERE, ROOT, location, public

from reprova.bootstrap import ensure
from reprova.domain import Blocked, canonical, digest
from reprova.guidance import gaps, generate
from reprova.library_probes import prepare
from reprova.reach import changed_lines
from reprova.screen import execute, package_tree, paired
from reprova.trees import hashes


def plan(item):
    issue = item["issue"]
    report = issue["title"] + "\n\n" + (issue["body"] or "") if issue else ""
    checks, adapters = prepare(item["package"], item["paths"], report)
    return checks, adapters


def freeze(rows):
    frozen = []
    for item in rows:
        checks, adapters = plan(item)
        frozen.append(
            dict(
                pin=digest(canonical(public(item))),
                test=digest(canonical([c.model_dump(exclude_unset=True) for c in checks])),
                adapters=hashes(adapters),
            )
        )
    return frozen


def compact(result):
    evidence = {}
    for key, r in result["checks"].items():
        row = dict(status=r["status"], hits=r["hits"])
        if "actual" in r:
            row["actual_hash"] = digest(canonical(r["actual"]))
        if "error" in r:
            row["error"] = r["error"]
        evidence[key] = row
    return dict(result, checks=evidence)


def run(item, lock, backend):
    key = digest(canonical([lock, backend]))
    cache = ROOT / (key + ".observed")
    if cache.exists():
        return json.loads(cache.read_bytes())
    repo = location(item["project"])
    package = item["package"]
    root = "src" if package.startswith("src/") and package != "src/packaging" else "."
    report = dict(key=key, pr=item["project"] + "#" + str(item["number"]))
    started = time.monotonic()
    try:
        checks, adapters = plan(item)
        original = package_tree(repo, item["base"], package)
        if package == "src/attr":
            original.update(package_tree(repo, item["base"], "src/attrs"))
        scopes = changed_lines(repo, item["base"], item["head"], item["paths"])
        # Precompute the pool on original code. Score only variations actually
        # selected using the initial observations, with no candidate values.
        pool = generate(original, checks, gaps([], scopes))
        combined = checks + pool
        candidate = package_tree(repo, item["head"], package)
        if package == "src/attr":
            candidate.update(package_tree(repo, item["head"], "src/attrs"))
        if original == candidate:
            raise Blocked("No production delta")
        trees = [{**original, **adapters}, {**candidate, **adapters}]

        def compare(order):
            return [
                execute(tree, order, root, backend, targets=t)
                for tree, t in zip(trees, scopes, strict=True)
            ]

        pair = compare(combined)
        initial = paired(*pair, checks)
        selected = generate(original, checks, gaps(initial, scopes))
        if not {c.id for c in selected} <= {c.id for c in pool}:
            raise ValueError("Unexpected feedback choice")
        scored = checks + selected
        rows = paired(*pair, scored)
        report.update(
            pair=list(map(compact, pair)),
            scope=scopes,
            initial=[c.id for c in checks],
            guided=[c.id for c in selected],
        )
        if any(r["finding"] in {"NEW_MISMATCH", "NOW_MATCHES", "BEHAVIOR_CHANGED"} for r in rows):
            report["reverse"] = list(map(compact, compare(combined[::-1])))
    except (ValueError, Blocked, OSError, subprocess.SubprocessError) as exc:
        report["error"] = str(exc)[:250]
    report["seconds"] = round(time.monotonic() - started, 3)
    cache.write_bytes(canonical(report))
    return report


def main():
    import sys

    pins = (ROOT / "pins.json").read_bytes()
    rows = json.loads(pins)
    metadata = json.loads((HERE / "pins.json").read_bytes())
    if digest(pins) != metadata["cohort"] or [public(r) for r in rows] != metadata["items"]:
        raise ValueError("Cohort changed")
    locks = freeze(rows)
    path = HERE / "plans.json"
    if "--freeze" in sys.argv:
        with path.open("x", encoding="utf8") as f:
            json.dump(locks, f, indent=2)
        return
    if locks != json.loads(path.read_bytes()):
        raise ValueError("Probes changed")
    backend = ensure()
    backend.pop("built")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = []
        for i, r in enumerate(pool.map(lambda item, lock: run(item, lock, backend), rows, locks)):
            results.append(r)
            print(i + 1, r["pr"], r.get("error", "ok")[:110], flush=True)
    (ROOT / "measured.json").write_bytes(canonical(dict(backend=backend, rows=results)))


if __name__ == "__main__":
    main()
