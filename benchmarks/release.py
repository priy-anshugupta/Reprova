"""Execute all deterministic comparisons, then independently rerun every rejection."""

import argparse
import json
import tempfile
import time
from pathlib import Path

from reprova import engine
from reprova.demo import fixture
from reprova.trees import materialize

EXPECTED = {
    "coupons": {
        "correct": {},
        "alternative": {},
        "first-only": {"distinct": "REGRESSION", "separated": "PARTIAL_FIX"},
        "adjacent": {"separated": "PARTIAL_FIX"},
        "unfixed": {"duplicate": "STILL_FAILING"},
    },
    "defaults": {
        "correct": {},
        "reset": {"seeded": "PARTIAL_FIX"},
        "shallow": {"empty": "STILL_FAILING"},
    },
}


def release(local):
    results = []
    for name, labels in EXPECTED.items():
        case, files, variants = fixture(name)
        assert variants.keys() == labels.keys()
        with tempfile.TemporaryDirectory() as tmp:
            materialize(Path(tmp), files)
            for variant, expected in labels.items():
                start = time.monotonic()
                row = dict(case=name, change=variant, passed=False, expected=expected)
                try:
                    patch = variants[variant]
                    result = engine.run(case, files, local=local, patch=patch, label=variant)
                    findings = {r["id"]: r["finding"] for r in result["rows"] if r["finding"]}
                    row.update(
                        run_id=result["run_id"],
                        decision=result["decision"],
                        findings=findings,
                        seal=result["seal"],
                    )
                    if result["decision"] == "CHANGES_REQUIRED":
                        replay = engine.rerun(
                            engine.stored(result["run_id"]), Path(tmp), patch, local
                        )
                        row["replay"] = replay["run_id"]
                    wanted = "CHANGES_REQUIRED" if expected else "VERIFIED_FOR_SCOPE"
                    row["passed"] = (
                        result["decision"] == wanted and expected.items() <= findings.items()
                    )
                except Exception as exc:
                    row["error"] = type(exc).__name__
                row["seconds"] = round(time.monotonic() - start, 2)
                results.append(row)
                yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trusted-local", action="store_true")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    ok = True
    with args.out.open("x", encoding="utf8") as stream:
        for row in release(args.trusted_local):
            print(
                json.dumps(dict(row, runner="local" if args.trusted_local else "docker")),
                file=stream,
                flush=True,
            )
            print(row["case"], row["change"], row["passed"], flush=True)
            ok &= row["passed"]
    raise SystemExit(0 if ok else 1)
