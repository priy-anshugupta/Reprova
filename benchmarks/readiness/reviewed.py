"""Known-case regression and local agent calibration. No upstream test source is executed."""

import json
import runpy
from pathlib import Path

from reprova.automatic import verify
from reprova.requirements import propose

HERE = Path(__file__).resolve().parent


def main():
    cases = runpy.run_path(str(HERE.parent / "natural.py"))
    records = []
    for number, rule in [(1555, "abi_compatibility"), (1504, "copy_preserves_state")]:
        case = cases["CASES"][number]
        for stage in ("earlier", "later"):
            result = verify(cases["REPO"], base=case["base"], head=case[stage], rule=rule)
            record = {
                k: result[k]
                for k in (
                    "base",
                    "head",
                    "decision",
                    "rows",
                    "fingerprint",
                    "requirement",
                    "trials_per_revision",
                )
            }
            records.append(dict(pr=number, stage=stage, **record))
            print(
                number,
                stage,
                result["decision"],
                [(r["args"], r["finding"], bool(r["hits"]["head"])) for r in result["rows"]],
                flush=True,
            )
    (HERE / "reviewed.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf8")
    old = json.loads((HERE.parent / "breadth" / "holdout.json").read_bytes())
    outcomes = []
    for row in old["rows"]:
        result = propose(row["report"], model="qwen3:1.7b")
        outcomes.append(
            dict(
                label=row["label"],
                previous=row["agent"]["rule"],
                **{k: v for k, v in result.items() if k not in {"examples", "cases", "compatible"}},
            )
        )
    summary = dict(
        correct=sum(r["rule"] == r["label"] and bool(r["rule"]) for r in outcomes),
        wrong=sum(r["rule"] != r["label"] and bool(r["rule"]) for r in outcomes),
        abstained=sum(not r["rule"] for r in outcomes),
        errors=sum("error" in r for r in outcomes),
    )
    print(summary)
    (HERE / "agent.json").write_text(
        json.dumps(dict(summary=summary, rows=outcomes), indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
