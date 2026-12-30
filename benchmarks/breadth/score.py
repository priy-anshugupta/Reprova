"""Score retained, value-redacted observations without GitHub, Docker or Ollama."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from reprova.domain import canonical, digest
from reprova.reach import validate_hits

HERE = Path(__file__).parent


def score(row):
    totals = Counter(attempted=1)
    if "error" in row:
        totals["blocked"] = 1
        return totals
    pair = row["pair"]
    a, b = pair
    if a["test"] != b["test"] or a["tree"] == b["tree"] or a["checks"].keys() != b["checks"].keys():
        raise ValueError("Unpaired evidence")
    reverse = row.get("reverse")
    repeated = bool(
        reverse
        and reverse[0]["test"] == reverse[1]["test"]
        and all(
            (x["tree"], x["checks"]) == (y["tree"], y["checks"])
            for x, y in zip(pair, reverse, strict=True)
        )
    )
    totals["repeated"] = int(repeated)
    totals["unstable"] = int(bool(reverse) and not repeated)
    totals["guided_prs"] = int(bool(row["guided"]))
    for group, ids in (("initial", row["initial"]), ("combined", row["initial"] + row["guided"])):
        lines = [set(), set()]
        signals = set()
        valid = 0
        for name in ids:
            left, right = [x["checks"][name] for x in pair]
            if {left["status"], right["status"]} - {"PASS", "FAIL"}:
                continue
            valid += 1
            for j, item in enumerate([left, right]):
                hits = validate_hits(item["hits"], row["scope"][j])
                lines[j].update((path, n) for path, ns in hits.items() for n in ns)
            changed = left["status"] != right["status"]
            if name.startswith("observe_") and left["status"] == right["status"] == "FAIL":
                changed = left["actual_hash"] != right["actual_hash"]
            if changed and repeated and (left["hits"] or right["hits"]):
                signals.add(name)
        totals.update(
            {
                group + "_" + key: int(v)
                for key, v in dict(
                    prs_with_valid_pair=valid > 0,
                    valid_pairs=valid,
                    invalid_pairs=len(ids) - valid,
                    reach=any(lines),
                    head_reach=bool(lines[1]),
                    head_lines=len(lines[1]),
                    base_lines=len(lines[0]),
                    confirmed_changes=bool(signals),
                    changed_pairs=len(signals),
                ).items()
            }
        )
    totals["improved_head"] = int(totals["combined_head_lines"] > totals["initial_head_lines"])
    totals["new_reach"] = totals["combined_reach"] - totals["initial_reach"]
    return totals


def evaluate(data):
    items = json.loads((HERE / "pins.json").read_bytes())["items"]
    plans = json.loads((HERE / "plans.json").read_bytes())
    projects = defaultdict(Counter)
    overall = Counter()
    seen = set()
    for item, lock, row in zip(items, plans, data["rows"], strict=True):
        if (
            item["head"] in seen
            or row["key"] != digest(canonical([lock, data["backend"]]))
            or lock["pin"] != digest(canonical(item))
            or row["pr"] != item["project"] + "#" + str(item["number"])
        ):
            raise ValueError("Cohort, plan or backend mismatch")
        seen.add(item["head"])
        counts = score(row)
        counts["prior_issues"] = int(item["issue"] is not None)
        counts["with_issue_probes"] = int(any("_issue_" in k for k in row.get("initial", [])))
        overall.update(counts)
        projects[item["project"]].update(counts)
    return dict(overall=overall, projects=projects)


if __name__ == "__main__":
    result = evaluate(json.loads((HERE / "measured.json").read_bytes()))
    (HERE / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    print(dict(result["overall"]))
    for p, v in result["projects"].items():
        print(
            p,
            v["combined_prs_with_valid_pair"],
            v["initial_reach"],
            v["combined_reach"],
            v["combined_confirmed_changes"],
        )
