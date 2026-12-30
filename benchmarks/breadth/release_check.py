"""One development comparison against the 130 previously measured revisions."""

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from collect import HERE, ROOT, location
from routes_run import plan, run, snapshot

from reprova.bootstrap import ensure
from reprova.domain import canonical, digest
from reprova.reach import changed_lines
from reprova.routes import attach, discover_routes, test_sources
from reprova.scenarios import contextual
from reprova.scenarios import plan as scenarios
from reprova.trees import hashes

OUT = HERE.parent / "readiness"


def stage(item):
    package = item["package"]
    root = "src" if package.startswith("src/") and package != "src/packaging" else "."
    repo = location(item["project"])
    initial, adapters = plan(item)
    extra, workers = scenarios(package, item["paths"])
    adapters.update(workers)
    original = snapshot(item, "base")
    hints = {}
    scope = changed_lines(repo, item["base"], item["head"], item["paths"], hints)
    tests = test_sources(repo, item["base"], item["paths"], fixtures=True)
    entries = set()
    probes, details = discover_routes(
        original, root, scope[0], hints, tests, initial + extra, entry_points=entries
    )
    other, workers = contextual(package, entries)
    extra.extend(other)
    adapters.update(workers)
    if probes:
        attach([adapters], fixtures=any("fixtures" in d for d in details.values()))
    checks = initial + extra + probes
    lock = dict(
        pr=item["project"] + "#" + str(item["number"]),
        base=item["base"],
        head=item["head"],
        trees=digest(canonical(hashes(original))),
        scope=digest(canonical(scope)),
        adapters=hashes(adapters),
        checks=digest(canonical([c.model_dump() for c in checks])),
        initial=[c.id for c in initial],
        routes=[c.id for c in extra + probes],
    )
    return lock, root, scope, checks, adapters, original


def hits(pair, ids):
    return {
        (path, n)
        for name in ids
        if all(side["checks"][name]["status"] in {"PASS", "FAIL"} for side in pair)
        for path, lines in pair[1]["checks"][name]["hits"].items()
        for n in lines
    }


def score(row):
    if "error" in row:
        return dict(blocked=True)
    pair = row["pair"]
    if pair[0]["test"] != pair[1]["test"]:
        raise ValueError("Test identity mismatch")
    extra = row["guided"]
    valid = sum(
        all(side["checks"][k]["status"] in {"PASS", "FAIL"} for side in pair) for k in extra
    )
    return dict(
        lines=len(hits(pair, row["initial"] + extra)), invalid=len(extra) - valid, valid=valid
    )


def main():
    previous = HERE.parent / "routes"
    old = json.loads((previous / "measured.json").read_bytes())
    raw = (ROOT / "pins.json").read_bytes()
    backend = ensure()
    backend.pop("built")
    if (
        backend != old["backend"]
        or digest(raw) != json.loads((HERE / "pins.json").read_bytes())["cohort"]
    ):
        raise ValueError("Cohort or worker changed")
    items = json.loads(raw)
    locks = json.loads((previous / "plans.json").read_bytes())

    def check(triple):
        item, prior, lock = triple
        prepared = stage(item)
        now, _, scope, checks, _, _ = prepared
        if (
            now["pr"] != prior["pr"]
            or now["initial"] != prior["initial"]
            or canonical(scope) != canonical(prior["scope"])
        ):
            raise ValueError("Evidence does not match")
        # Reuse historical evidence only on identical plans. Any edit to checks,
        # order or adapters requires a new isolated pair.
        same = (
            now["checks"] == lock["checks"]
            and now["adapters"] == lock["adapters"]
            and now["trees"] == lock["source"]
        )
        current = prior if same else run(item, prepared, backend)
        return dict(
            pr=now["pr"],
            reused=same,
            previous=score(prior),
            current=score(current),
            key=current["key"],
        )

    records = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, r in enumerate(pool.map(check, zip(items, old["rows"], locks, strict=True)), 1):
            records.append(r)
            if i % 10 == 0:
                print(i, sum(x["reused"] for x in records), flush=True)
    totals = {}
    for side in ("previous", "current"):
        counts = Counter()
        for r in records:
            counts.update(r[side])
            counts["reached"] += int(r[side].get("lines", 0) > 0)
        totals[side] = dict(counts)
    print(totals)
    OUT.mkdir(exist_ok=True)
    (OUT / "coverage.json").write_text(
        json.dumps(dict(totals=totals, records=records), indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
