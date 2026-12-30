"""Offline, paired scoring. No code from the evaluated PRs executes here."""

import json
import runpy
from collections import Counter, defaultdict
from pathlib import Path

from reprova.domain import canonical, digest

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "breadth"
paired_counts = runpy.run_path(str(PREVIOUS / "score.py"))["score"]


def read(path):
    return json.loads(path.read_bytes())


def metrics(lock, row, old):
    counts = Counter(attempted=1)
    routes = lock["routes"]
    counts["planned"] = int(bool(routes))
    if "error" in row:
        counts["blocked"] = 1
        return counts
    if (
        row["initial"] != lock["initial"]
        or set(row["guided"]) != set(routes)
        or len(row["guided"]) != len(routes)
        or digest(canonical(row["scope"])) != lock["scope"]
        or set(row["pair"][0]["checks"]) != set(row["initial"] + row["guided"])
    ):
        raise ValueError("Unexpected probes or targets")
    if old is not None:
        if (
            row["pr"] != old["pr"]
            or row["scope"] != old["scope"]
            or row["initial"] != old["initial"]
        ):
            raise ValueError("Original PR or profile differs")
        counts["shared_checks_match"] = int(
            all(
                x["checks"][k] == y["checks"][k]
                for k in row["initial"]
                for x, y in zip(old["pair"], row["pair"], strict=True)
            )
        )
    stats = paired_counts(row)
    counts.update({k: v for k, v in stats.items() if k not in {"attempted", "guided_prs"}})
    counts["gained_prs"] = counts["combined_head_reach"] - counts["initial_head_reach"]
    counts["more_head_lines"] = int(counts["combined_head_lines"] > counts["initial_head_lines"])
    counts["usable_routes"] = counts["combined_valid_pairs"] - counts["initial_valid_pairs"]
    counts["invalid_routes"] = len(routes) - counts["usable_routes"]
    counts["with_usable_route"] = int(counts["usable_routes"] > 0)
    indirect = False
    for key, info in routes.items():
        a, b = [side["checks"][key] for side in row["pair"]]
        if {a["status"], b["status"]} - {"PASS", "FAIL"}:
            continue
        if b["hits"]:
            counts["route_hits"] += 1
            indirect |= len(info["chain"]) > 1
    counts["indirect_entry_hit"] = int(indirect)
    return counts


def evaluate(root):
    is_replay = root == HERE
    items = read((PREVIOUS if is_replay else root) / "pins.json")["items"]
    locks = read(root / "plans.json")
    data = read(root / "measured.json")
    original = read(PREVIOUS / "measured.json") if is_replay else None
    if original and data["backend"] != original["backend"]:
        raise ValueError("Original runner differs")
    overall = Counter()
    groups = defaultdict(Counter)
    prs = {}
    for i, (item, lock, row) in enumerate(zip(items, locks, data["rows"], strict=True)):
        pr = item["project"] + "#" + str(item["number"])
        if (
            pr in prs
            or pr != lock["pr"]
            or pr != row["pr"]
            or any(item[k] != lock[k] for k in ("base", "head"))
            or digest(canonical([lock, data["backend"]])) != row["key"]
        ):
            raise ValueError("Pin or lock mismatch")
        result = metrics(lock, row, original["rows"][i] if original else None)
        overall.update(result)
        groups[item["project"]].update(result)
        prs[pr] = {
            k: result[k]
            for k in (
                "initial_head_lines",
                "combined_head_lines",
                "usable_routes",
                "invalid_routes",
                "combined_confirmed_changes",
                "unstable",
                "blocked",
            )
        }
    return dict(overall=overall, projects=groups, prs=prs)


if __name__ == "__main__":
    for directory in (HERE, HERE / "holdout"):
        metrics_by_pr = evaluate(directory)
        (directory / "results.json").write_text(
            json.dumps(metrics_by_pr, indent=2, sort_keys=True) + "\n", encoding="utf8"
        )
        print(directory.name, dict(metrics_by_pr["overall"]))
