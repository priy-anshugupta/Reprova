"""Reverify the 21 decisions and optionally replay each counterexample."""

import argparse
import json
import time
from pathlib import Path

from codeatlas_cases import CASES

from reprova import engine, gallery
from reprova.domain import digest


def report(folder, out, replay=False):
    raw = [json.loads(line) for line in (folder / "results.jsonl").read_text().splitlines()]
    expected = {(case.key, v) for case in CASES for v in ("reference", "partial", "regression")}
    if len(raw) != 21 or {(r["scenario"], r["variant"]) for r in raw} != expected:
        raise ValueError("Missing or duplicated assignment")
    groups = {}
    for row in raw:
        key = row["scenario"]
        variant = row["variant"]
        item = json.loads((engine.stored(row["run_id"]) / "result.json").read_bytes())
        patch = (folder / key / (variant + ".diff")).read_bytes()
        if (
            digest(patch) != item["patch"]
            or item["case"] != "atlas-" + key
            or item["backend"]["kind"] != "docker"
        ):
            raise ValueError("Mismatched evidence")
        if groups.setdefault(key, item["seal"]) != item["seal"]:
            raise ValueError("Changed test suite")
        findings = {r["id"]: r["finding"] for r in item["rows"] if r["finding"]}
        wanted = {
            "reference": {},
            "partial": {"companion": "PARTIAL_FIX"},
            "regression": {"preserve": "REGRESSION"},
        }[variant]
        if (
            len(item["rows"]) != 11
            or item["reproduction"] != "REPRODUCED"
            or findings != wanted
            or not all(r["base"] == r["candidate"] == "PASS" for r in item["rows"][3:])
            or item["decision"] != ("CHANGES_REQUIRED" if wanted else "VERIFIED_FOR_SCOPE")
        ):
            raise ValueError(f"Unexpected outcome for {key}/{variant}")
        row.update(
            passed=True,
            upstream_passed=True,
            findings=findings,
            patch=item["patch"],
            seal=item["seal"],
            decision=item["decision"],
        )
        if replay and findings:
            start = time.monotonic()
            result = engine.rerun(engine.stored(row["run_id"]), folder / key, patch, False)
            row["replay"] = result["run_id"]
            row["replay_seconds"] = round(time.monotonic() - start, 2)
            print(key, variant, result["run_id"], flush=True)
        yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False, parents=True)
    ids = []
    with (args.out / "decisions.jsonl").open("x", encoding="utf8") as stream:
        for row in report(args.folder, args.out, args.replay):
            print(json.dumps(row), file=stream, flush=True)
            ids.append(row["run_id"])
    body = gallery.render(
        ids,
        "CodeAtlas parser review",
        "Seven observed behaviors at commit 44b5800. Each group compares a proposed fix with two deliberately faulty changes. All eight original parser tests passed on every variant. Three additional checks per group distinguish the outcomes.",
    )
    (args.out / "index.html").write_text(body, encoding="utf8")
