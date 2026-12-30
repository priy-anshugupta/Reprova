"""Score pinned verdict transitions. Never credit a crash as a detected bug."""

import json
import re
from collections import Counter
from pathlib import Path

from freeze import ROOT, pool_id

from reprova.domain import canonical, digest
from reprova.screen import paired, profile

FIX = re.compile(
    r"\b(?:fix(?:es|ed|ing)?|bug(?:fix)?|regression|incorrect|wrong|fails?|broken|crash)\b", re.I
)
TRANSITIONS = {"NEW_MISMATCH", "NOW_MATCHES"}


def score(row, result):
    checks, _ = profile(row["package"])
    selection = row["choice"]
    ids = {c.id for c in checks}
    if row["pool"] != pool_id(checks) or not all(
        len(set(p)) == 2 and set(p) <= ids for p in [selection["rule"], selection["selected"]]
    ):
        raise ValueError("Changed options or invalid choice")
    outcome = dict(
        pr=f"{row['project']}#{row['number']}",
        fix_title=bool(FIX.search(row["title"])),
        model_seconds=selection["seconds"],
        fallback="fallback" in selection,
        tokens=selection.get("tokens", 0),
    )
    if "error" in result:
        return dict(outcome, error=result["error"])
    observations = paired(result["base"], result["head"], checks)
    changes = [r for r in observations if r["finding"] in TRANSITIONS]
    if changes:
        repeat = result.get("repeat", {})
        if not all(
            k in repeat and canonical(result[k]) == canonical(repeat[k]) for k in ("base", "head")
        ):
            return dict(outcome, error="Unconfirmed transition")
    invalid = {r["id"] for r in observations if r["finding"] == "INCONCLUSIVE"}
    if invalid == ids:
        return dict(outcome, error="No comparable checks")
    outcome.update(
        counts=dict(Counter(r["finding"] for r in observations)),
        changes=changes,
        rule_hit=any(r["id"] in selection["rule"] for r in changes),
        agent_hit=any(r["id"] in selection["selected"] for r in changes),
        rule_invalid=len(invalid.intersection(selection["rule"])),
        agent_invalid=len(invalid.intersection(selection["selected"])),
    )
    return outcome


def aggregate(rows):
    valid = [r for r in rows if "error" not in r]
    return dict(
        total=len(rows),
        comparable=len(valid),
        incomplete=sum(bool(r["counts"].get("INCONCLUSIVE")) for r in valid),
        transitions=sum(bool(r["changes"]) for r in valid),
        counts=dict(sum((Counter(r["counts"]) for r in valid), Counter())),
        rule=sum(r["rule_hit"] for r in valid),
        agent=sum(r["agent_hit"] for r in valid),
        rule_only=sum(r["rule_hit"] and not r["agent_hit"] for r in valid),
        agent_only=sum(r["agent_hit"] and not r["rule_hit"] for r in valid),
        ties=sum(r["agent_hit"] == r["rule_hit"] for r in valid),
        rule_invalid=sum(r["rule_invalid"] for r in valid),
        agent_invalid=sum(r["agent_invalid"] for r in valid),
        fallbacks=sum(r["fallback"] for r in rows),
        seconds=round(sum(r["model_seconds"] for r in rows), 3),
        tokens=sum(r["tokens"] for r in rows),
    )


def report(folder):
    frozen = (folder / "frozen.json").read_bytes()
    pins = json.loads(frozen)
    raw = json.loads((folder / "raw.json").read_bytes())
    if (
        digest(frozen) != raw["frozen"]
        or len(pins) != 66
        or len({(r["project"], r["number"]) for r in pins}) != 66
    ):
        raise ValueError("Invalid cohort")
    for pin, result in zip(pins, raw["results"], strict=True):
        if "error" in result:
            continue
        if result["base"]["tree"] == result["head"]["tree"]:
            raise ValueError("No package change at pinned revisions")
        ids = {c.id for c in profile(pin["package"])[0]}
        if any(set(result[rev]["checks"]) != ids for rev in ("base", "head")):
            raise ValueError("Missing or unexpected checks")
    rows = [score(pin, result) for pin, result in zip(pins, raw["results"], strict=True)]
    groups = {
        project: aggregate([r for r in rows if r["pr"].startswith(project + "#")])
        for project in sorted({row["project"] for row in pins})
    }
    summary = dict(
        all=aggregate(rows),
        fix_titles=aggregate([r for r in rows if r["fix_title"]]),
        projects=groups,
    )
    print(json.dumps(summary, indent=2))
    return dict(summary=summary, rows=rows)


if __name__ == "__main__":
    import sys

    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    results = report(folder)
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
