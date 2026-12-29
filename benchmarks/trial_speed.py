"""Compare sequential and concurrent trials against one pinned, complete package snapshot."""

import json
import os
import time

from natural import CASES, REPO, ROOT, prepare

from reprova import review
from reprova.domain import canonical, digest


def benchmark():
    rows = []
    case, files = prepare(1504)
    ref = CASES[1504]
    previous = os.environ.get("REPROVA_JOBS")
    try:
        for jobs in (1, 3, 3, 1):
            os.environ["REPROVA_JOBS"] = str(jobs)
            started = time.monotonic()
            result = review.run(case, REPO, ref["earlier"], ref["base"], files=files)
            elapsed = round(time.monotonic() - started, 3)
            fields = ("seal", "patch", "rows", "decision", "reproduction", "order", "attempts")
            identity = digest(canonical({key: result[key] for key in fields}))
            if result["decision"] != "CHANGES_REQUIRED" or (
                rows and identity != rows[0]["identity"]
            ):
                raise ValueError("Different evidence across schedules")
            rows.append(
                dict(
                    jobs=jobs,
                    run_id=result["run_id"],
                    identity=identity,
                    seconds=elapsed,
                    files=len(files),
                    bytes=sum(map(len, files.values())),
                    head=ref["earlier"],
                )
            )
            print(rows[-1], flush=True)
    finally:
        if previous is None:
            os.environ.pop("REPROVA_JOBS", None)
        else:
            os.environ["REPROVA_JOBS"] = previous
    (ROOT / "speed.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    benchmark()
