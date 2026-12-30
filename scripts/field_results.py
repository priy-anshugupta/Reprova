"""Summarize anonymous, consented usability observations locally. No network access."""

import json
import re
import statistics
import sys
from pathlib import Path

from reprova.domain import parse_json

FIELDS = {
    "id",
    "commit",
    "installed",
    "finished",
    "decision",
    "minutes",
    "kept_test",
    "reused",
    "consent",
}


def summarize(records):
    seen = set()
    durations = []
    for record in records:
        if type(record) is not dict or set(record) != FIELDS or record["consent"] is not True:
            raise ValueError("Use the exact anonymous schema with explicit consent")
        if not re.fullmatch("[a-f0-9]{12}", record["id"]) or record["id"] in seen:
            raise ValueError("Use a unique anonymous trial ID")
        seen.add(record["id"])
        if not re.fullmatch("[a-f0-9]{40}", record["commit"]):
            raise ValueError("Include the full Git revision")
        if any(
            type(record[k]) is not bool for k in ("installed", "finished", "kept_test", "reused")
        ):
            raise ValueError("Expected boolean outcomes")
        if record["decision"] not in {"merge", "request_changes", "unsure", "no_decision"}:
            raise ValueError("Unexpected decision")
        minutes = record["minutes"]
        if type(minutes) is not int or not 0 <= minutes <= 1440:
            raise ValueError("Use minutes within one day")
        if record["finished"]:
            if not record["installed"] or record["decision"] == "no_decision":
                raise ValueError("Missing completed-task data")
            durations.append(minutes)
        elif record["decision"] != "no_decision":
            raise ValueError("An incomplete trial cannot include a decision")
    return dict(
        participants=len(seen),
        installations=sum(r["installed"] for r in records),
        finished=len(durations),
        median_minutes_finished=statistics.median(durations) if durations else None,
        requested_changes=sum(r["decision"] == "request_changes" for r in records),
        kept_test=sum(r["kept_test"] for r in records),
        actual_reuse=sum(r["reused"] for r in records),
    )


if __name__ == "__main__":
    records = [
        parse_json(line) for line in Path(sys.argv[1]).read_bytes().splitlines() if line.strip()
    ]
    print(json.dumps(summarize(records), indent=2))
