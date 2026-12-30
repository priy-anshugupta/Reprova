"""Lock checks from pre-PR issues and production file names only."""

import json
from collections import Counter

from collect import HERE, ROOT

from reprova.batteries import current_battery
from reprova.domain import canonical, digest
from reprova.issue_probes import issue_checks


def freeze(row):
    issue = row["issue"]
    assert issue["createdAt"] < row["createdAt"]
    assert not issue["lastEditedAt"] or issue["lastEditedAt"] < row["createdAt"]
    report = issue["title"] + "\n\n" + issue["body"]
    fixed = current_battery(row["package"])
    new = issue_checks(report, row["package"], row["paths"], fixed)
    return dict(
        **{k: v for k, v in row.items() if k != "issue"},
        issue=issue["number"],
        reported=issue["createdAt"],
        edited=issue["lastEditedAt"],
        report_sha=digest(report.encode()),
        baseline=[c.id for c in fixed],
        generated=[c.id for c in new],
        probes=[c.model_dump(exclude_unset=True) for c in fixed + new],
    )


def manifest(items):
    return [
        {
            **{k: v for k, v in row.items() if k != "probes"},
            "probes_sha": digest(canonical(row["probes"])),
        }
        for row in items
    ]


if __name__ == "__main__":
    data = json.loads((ROOT / "reports.json").read_bytes())
    rows = [freeze(r) for r in data["rows"]]
    assert len(rows) == len({r["head"] for r in rows}) == 54
    assert len({(r["project"], r["issue"]) for r in rows}) == 54
    prior = json.loads((HERE.parent / "blind/evidence/frozen.json").read_bytes())
    assert not {r["head"] for r in prior}.intersection(r["head"] for r in rows)
    payload = canonical(rows)
    with (ROOT / "frozen.json").open("xb") as f:
        f.write(payload)
    lock = dict(cohort=digest(payload), excluded=data["exclusions"], items=manifest(rows))
    (HERE / "cohort.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf8")
    print(lock["cohort"], Counter(len(i["generated"]) for i in rows))
