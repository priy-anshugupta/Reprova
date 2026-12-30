"""Offline paired scoring from typed result digests and validated per-probe hits."""

import json
from collections import Counter
from pathlib import Path

from reprova.domain import canonical, digest
from reprova.reach import validate_hits

HERE = Path(__file__).parent


def score_arm(ids, result):
    # Keep failed or empty arms in the full denominator.
    report = dict(
        probes=len(ids),
        invalid=0,
        unstable=0,
        uncovered_changes=0,
        signals=[],
        base_lines=0,
        head_lines=0,
        either=False,
        both=False,
        head=False,
        detected=False,
        head_detected=False,
        both_detected=False,
    )
    if "error" in result:
        report["invalid"] = len(ids)
        return report
    before, after = result["pair"]
    reached = [set(), set()]
    for key in ids:
        pair = [before["checks"][key], after["checks"][key]]
        if any(r["status"] not in {"PASS", "FAIL"} for r in pair):
            report["invalid"] += 1
            continue
        differs = pair[0]["value"] != pair[1]["value"]
        locations = [{(p, n) for p, ns in r["hits"].items() for n in ns} for r in pair]
        if differs:
            if "repeat" not in result:
                raise ValueError("Missing reverse-order run")
            repeated = [run["checks"][key] for run in result["repeat"]]
            if any(
                a.get("value") != b.get("value") or a["status"] != b["status"]
                for a, b in zip(pair, repeated, strict=True)
            ):
                report["unstable"] += 1
                continue
            for lines, r in zip(locations, repeated, strict=True):
                lines.intersection_update({(p, n) for p, ns in r["hits"].items() for n in ns})
        for found, lines in zip(reached, locations, strict=True):
            found.update(lines)
        if differs:
            if not any(locations):
                report["uncovered_changes"] += 1
                continue
            report["signals"].append(key)
            report["head_detected"] |= bool(locations[1])
            report["both_detected"] |= all(locations)
    report.update(
        base_lines=len(reached[0]),
        head_lines=len(reached[1]),
        either=any(reached),
        both=all(reached),
        head=bool(reached[1]),
        detected=bool(report["signals"]),
    )
    return report


def validate(row, result):
    if "error" in result:
        return
    ids = set(row["baseline"] + row["generated"])
    if (
        len(ids) != len(row["baseline"]) + len(row["generated"])
        or len(row["baseline"]) != 20
        or len(row["generated"]) > 19
    ):
        raise ValueError("Unexpected arm inventory")
    for pair in [result["pair"]] + ([result["repeat"]] if "repeat" in result else []):
        if pair[0]["tree"] == pair[1]["tree"] or pair[0]["test"] != pair[1]["test"]:
            raise ValueError("Invalid comparison")
        for original, trial in zip(result["pair"], pair, strict=True):
            if (
                trial["tree"] != original["tree"]
                or trial["targets"] != original["targets"]
                or set(trial["checks"]) != ids
                or not set(trial["targets"]) <= set(row["paths"])
            ):
                raise ValueError("Changed inventory")
            for record in trial["checks"].values():
                validate_hits(record["hits"], trial["targets"])


def totals(rows):
    result = dict(prs=len(rows), errors=sum("error" in r for r in rows))
    for group in ["fixed", "issue", "generated_only", "combined"]:
        arms = [r[group] for r in rows]
        result[group] = {key: sum(a[key] for a in arms) for key in arms[0] if key != "signals"}
        result[group]["signals"] = sum(len(a["signals"]) for a in arms)
    for field in ("detected", "head_detected", "either", "head"):
        result["paired_" + field] = dict(
            Counter(
                ("both" if r["fixed"][field] else "issue_only")
                if r["issue"][field]
                else ("fixed_only" if r["fixed"][field] else "neither")
                for r in rows
            )
        )
    return result


def score(lock, evidence):
    if (
        lock["cohort"] != evidence["cohort"]
        or len(lock["items"]) != 54
        or len({r["head"] for r in lock["items"]}) != 54
        or len({(r["project"], r["number"]) for r in lock["items"]}) != 54
    ):
        raise ValueError("Wrong study")
    rows = []
    for item, result in zip(lock["items"], evidence["results"], strict=True):
        if item["reported"] >= item["createdAt"] or (
            item["edited"] and item["edited"] >= item["createdAt"]
        ):
            raise ValueError("Issue text is too recent")
        if result["binding"] != digest(canonical([item, result["key"]])):
            raise ValueError("PR binding mismatch")
        validate(item, result)
        fixed, generated = item["baseline"], item["generated"]
        row = dict(
            pr=item["project"] + "#" + str(item["number"]),
            project=item["package"],
            issue_number=item["issue"],
            fixed=score_arm(fixed, result),
            issue=score_arm(fixed[:1] + generated if generated else [], result),
            generated_only=score_arm(generated, result),
            combined=score_arm(fixed + generated, result),
        )
        if "error" in result:
            row["error"] = result["error"]
        rows.append(row)
    return dict(
        summary=totals(rows),
        projects={
            p: totals([r for r in rows if r["project"] == p]) for p in ("sqlparse", "markdown")
        },
        rows=rows,
    )


if __name__ == "__main__":
    data = score(
        json.loads((HERE / "cohort.json").read_bytes()),
        json.loads((HERE / "measured.json").read_bytes()),
    )
    print(json.dumps(data["summary"], indent=2))
    (HERE / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
