"""Run both arms together and retain compact, independently rescorable evidence."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

from collect import HERE, ROOT
from freeze import manifest

from reprova.bootstrap import ensure
from reprova.domain import Blocked, Check, canonical, digest
from reprova.issue_probes import SQL_ADAPTER
from reprova.reach import changed_lines
from reprova.screen import execute, package_tree


def compact(result, checks, targets):
    records = {}
    for c in checks:
        item = result["checks"][c.id]
        row = dict(status=item["status"], hits=item["hits"])
        if item["status"] in ("PASS", "FAIL"):
            row["value"] = digest(canonical(item.get("actual", c.expected)))
        else:
            row["error"] = item.get("error", "invalid")
        records[c.id] = row
    return dict(tree=result["tree"], test=result["test"], checks=records, targets=targets)


def changed(a, b):
    return "value" in a and "value" in b and a["value"] != b["value"]


def run_one(item, backend):
    package = item["package"]
    repo = ROOT / package
    probe_key = digest(canonical(item))
    cache = ROOT / (digest(canonical([probe_key, backend])) + ".measured")
    if cache.exists():
        return json.loads(cache.read_bytes())
    checks = [Check.model_validate(c) for c in item["probes"]]
    result = dict(key=probe_key)
    try:
        targets = changed_lines(repo, item["base"], item["head"], item["paths"])
        trees = [package_tree(repo, item[k], package) for k in ("base", "head")]
        if trees[0] == trees[1]:
            raise Blocked("Identical package snapshots")
        if package == "sqlparse":
            for files in trees:
                files["rv_sql.py"] = SQL_ADAPTER

        def compare(order):
            pair = [
                compact(execute(tree, order, ".", backend, targets=scope), order, scope)
                for tree, scope in zip(trees, targets, strict=True)
            ]
            if pair[0]["test"] != pair[1]["test"]:
                raise Blocked("Probe hash mismatch")
            return pair

        a, b = result["pair"] = compare(checks)
        if any(changed(a["checks"][c.id], b["checks"][c.id]) for c in checks):
            result["repeat"] = compare(checks[::-1])
    except (Blocked, ValueError, subprocess.SubprocessError, OSError) as exc:
        result["error"] = type(exc).__name__ + ": " + str(exc)[:250]
    cache.write_bytes(canonical(result))
    return result


def main():
    lock = json.loads((HERE / "cohort.json").read_bytes())
    raw = (ROOT / "frozen.json").read_bytes()
    items = json.loads(raw)
    if digest(raw) != lock["cohort"] or manifest(items) != lock["items"]:
        raise ValueError("Frozen input changed")
    backend = ensure()
    backend.pop("built")
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = []
        for i, result in enumerate(pool.map(lambda row: run_one(row, backend), items)):
            results.append(result)
            print(i + 1, result.get("error", "completed")[:100], flush=True)
    (ROOT / "measured.json").write_bytes(
        canonical(dict(cohort=lock["cohort"], backend=backend, results=results))
    )


if __name__ == "__main__":
    main()
