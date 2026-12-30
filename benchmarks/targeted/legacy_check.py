"""Secondary runtime diagnostic. Never replace the predeclared Python 3.12 scores."""

import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from collect import HERE, ROOT
from run import run_one
from score import score_arm, validate

from reprova.domain import canonical, digest
from reprova.runner import runtime


def main():
    inputs = (ROOT / "frozen.json").read_bytes()
    study = json.loads((HERE / "cohort.json").read_bytes())
    if digest(inputs) != study["cohort"]:
        raise ValueError("Wrong cohort")
    backend = runtime(
        SimpleNamespace(language="python", runner_image="reprova-round2-legacy:local"), False
    )
    pins = [
        r for r in json.loads(inputs) if r["package"] == "markdown" and r["number"] in {1193, 1188}
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = []
        for item, result in zip(
            pins, pool.map(lambda row: run_one(row, backend), pins), strict=True
        ):
            validate(item, result)
            if digest(canonical(item)) != result["key"]:
                raise ValueError("Input mismatch")
            row = dict(
                number=item["number"],
                fixed=score_arm(item["baseline"], result),
                issue=score_arm(item["baseline"][:1] + item["generated"], result),
            )
            print(row, result.get("error"))
            rows.append(dict(**row, receipt=result))
    (HERE / "legacy.json").write_bytes(canonical(dict(backend=backend, rows=rows)))


if __name__ == "__main__":
    main()
