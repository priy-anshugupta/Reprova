"""Run the advisory CLI path on two previously labeled natural PR histories."""

import json
import runpy
from pathlib import Path

from reprova.automatic import verify

HERE = Path(__file__).resolve().parent


def main():
    historical = runpy.run_path(str(HERE.parent / "natural.py"))
    records = []
    for number, case in historical["CASES"].items():
        reference = json.loads((HERE.parent / "natural" / f"{number}-cases.json").read_bytes())
        for stage in ("earlier", "later"):
            # No existing case, adapter, expected value or test is sent to the screen.
            result = verify(
                historical["REPO"], base=case["base"], head=case[stage], library="src/packaging"
            )
            rows = [
                {k: r[k] for k in ("id", "base", "head", "finding", "hits", "origin", "call")}
                for r in result["rows"]
            ]
            record = {
                k: result[k]
                for k in (
                    "base",
                    "head",
                    "decision",
                    "profile",
                    "coverage",
                    "discovery",
                    "fingerprint",
                    "trials_per_revision",
                    "image",
                    "worker",
                )
            }
            record.update(
                pr=number, revision=stage, reviewed=reference[stage]["decision"], rows=rows
            )
            records.append(record)
            print(number, stage, record["decision"], record["discovery"], flush=True)
    (HERE / "historical.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
