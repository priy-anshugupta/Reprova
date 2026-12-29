"""Offline paired study accounting from verified evidence and independent reviews."""

import json
import random
from collections import Counter, defaultdict
from typing import Literal

from pydantic import Field

from . import engine
from .domain import Blocked, Strict


class Assignment(Strict):
    issue: str = Field(min_length=1)
    arm: Literal["S0", "S1", "S2", "S3", "S4", "S5"]
    patch: str = Field(pattern="^[a-f0-9]{64}$")
    baseline_passed: bool
    baseline_evidence: str = Field(min_length=1)
    reviewers: dict[str, Literal["correct", "incorrect", "unsure"]]
    run_id: str | None = None
    replay: str | None = None
    confirmed_checks: list[str] = Field(default_factory=list)
    note: str = ""


def read(token):
    return json.loads((engine.stored(token) / "result.json").read_bytes())


def classify(a):
    labels = set(a.reviewers.values())
    if (
        len(a.reviewers) != 2
        or len({k.strip().casefold() for k in a.reviewers if k.strip()}) != 2
        or len(labels) != 1
        or "unsure" in labels
    ):
        return "unscored"
    if not a.baseline_passed:
        return "ineligible"
    return next(iter(labels))


def observation(a):
    row = dict(
        issue=a.issue,
        arm=a.arm,
        patch=a.patch,
        run_id=a.run_id,
        label=classify(a),
        decision="BLOCKED",
        replayed=False,
        relevant=False,
        note=a.note,
    )
    if not a.run_id:
        return row
    try:
        result = read(a.run_id)
        if result["patch"] != a.patch or result["backend"]["kind"] != "docker":
            raise Blocked("Wrong patch or environment")
        row.update(decision=result["decision"], seal=result["seal"], base=result["base"])
        if result["decision"] == "CHANGES_REQUIRED":
            actual = {r["id"] for r in result["rows"] if r["finding"]}
            row["relevant"] = bool(actual.intersection(a.confirmed_checks))
            if a.replay:
                replay = read(a.replay)
                row["replayed"] = replay["parent"] == a.run_id and all(
                    result[k] == replay[k] for k in ("seal", "patch", "rows", "decision")
                )
    except (ValueError, Blocked, OSError, KeyError):
        row["evidence_error"] = True
    return row


def metric(rows, key):
    if not rows:
        return dict(count=0, total=0, rate=None, interval=None)
    groups = defaultdict(list)
    for r in rows:
        groups[r["issue"]].append(int(key(r)))
    count = sum(sum(v) for v in groups.values())
    interval = None
    if len(groups) > 1:
        rng = random.Random(42)
        values = list(groups.values())
        samples = []
        for _ in range(1000):
            sample = rng.choices(values, k=len(values))
            samples.append(sum(map(sum, sample)) / sum(map(len, sample)))
        samples.sort()
        interval = [samples[24], samples[974]]
    return dict(count=count, total=len(rows), rate=count / len(rows), interval=interval)


def analyze(assignments):
    if not assignments:
        raise ValueError("Empty assignment log")
    seen = set()
    labels = {}
    groups = defaultdict(set)
    seals = defaultdict(set)
    rows = []
    for a in assignments:
        pair = (a.issue, a.arm)
        if (*pair, a.patch) in seen:
            raise ValueError("Duplicate assignment")
        seen.add((*pair, a.patch))
        row = observation(a)
        if labels.setdefault((a.issue, a.patch), row["label"]) != row["label"]:
            raise ValueError("Inconsistent ground truth between arms")
        groups[pair].add(row["label"])
        if row.get("seal") and a.arm in ("S2", "S3"):
            seals[pair].add(row["seal"])
        rows.append(row)
    if any(len(v) > 1 for v in seals.values()):
        raise ValueError("Blind suite differs between candidate patches")
    for row in rows:
        row["paired"] = {"correct", "incorrect"} <= groups[row["issue"], row["arm"]]
    scores = {}
    for arm in sorted({a.arm for a in assignments}):
        cohort = [
            r
            for r in rows
            if r["arm"] == arm and r["paired"] and r["label"] in ("correct", "incorrect")
        ]
        good = [r for r in cohort if r["label"] == "correct"]
        bad = [r for r in cohort if r["label"] == "incorrect"]

        def accepted(r):
            return r["decision"] == "VERIFIED_FOR_SCOPE"

        def rejected(r):
            return r["decision"] == "CHANGES_REQUIRED"

        def abstained(r):
            return not accepted(r) and not rejected(r)

        scores[arm] = dict(
            issues=len({r["issue"] for r in cohort}),
            correct_acceptance=metric(good, accepted),
            correct_rejection=metric(good, rejected),
            incorrect_acceptance=metric(bad, accepted),
            detection=metric(bad, lambda r: rejected(r) and r["relevant"]),
            confirmed_detection=metric(
                bad, lambda r: rejected(r) and r["relevant"] and r["replayed"]
            ),
            unconfirmed_rejections=metric(bad, lambda r: rejected(r) and not r["relevant"]),
            abstained_correct=metric(good, abstained),
            abstained_incorrect=metric(bad, abstained),
            replay=metric([r for r in cohort if rejected(r)], lambda r: r["replayed"]),
        )
    return dict(
        assigned=len(rows), labels=dict(Counter(r["label"] for r in rows)), scores=scores, rows=rows
    )


def study(path):
    return analyze(
        [
            Assignment.model_validate_json(line)
            for line in path.read_text(encoding="utf8").splitlines()
            if line.strip()
        ]
    )
