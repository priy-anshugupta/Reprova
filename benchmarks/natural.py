"""Replay historical PR revisions with green CI, without applying any synthetic changes."""

import argparse
import json
import subprocess
from pathlib import Path

from reprova import review
from reprova.domain import Case, Check
from reprova.trees import git, read_files

ROOT = Path(".reprova/field")
REPO = ROOT / "packaging.git"
PROJECT = "pypa/packaging"
WORKFLOWS = {"Test", "Performance Benchmarks", "Documentation", "Linting", "CodeQL"}
# Use src.packaging to avoid the interpreter's installed packaging used by pytest.
CASES = {
    1555: dict(
        base="f91ea7931fa551eb498ca2cdf5644dbbf20bcbc6",
        earlier="62929f50269e6cc3bcb2d5de3dcab4c7fcf7e215",
        later="ae1487b6ef0b24cf468f78444c84dbe08d9875c1",
        file="tags.py",
        issue="Free-threaded targets should not advertise the GIL-only abi3.",
        adapter="""from src.packaging.tags import cpython_tags

def probe(abis):
    tags = cpython_tags((3, 16), abis, ["platform"])
    return any(tag.abi == "abi3" for tag in tags)
""",
        checks=[
            ("primary", "Generic marker before threaded ABI", ["none", "cp316t"], False),
            ("control", "Regular interpreter still supports abi3", ["cp316"], True),
            ("companion", "Standalone free-threaded marker", ["abi3t"], False),
        ],
        observed=True,
    ),
    1504: dict(
        base="713d0d78924ab2686c513dde058ce6aafc63e766",
        earlier="44e3a65b0757bbe19ea8fe2d4b0440e7fa2fad9e",
        later="500765619f4dec70449550b4a381e9493b4120e8",
        file="ranges.py",
        issue="Copying a version range should preserve the range and subclass state.",
        adapter="""from copy import copy
from src.packaging.ranges import VersionRange

class Labelled(VersionRange):
    __slots__ = ("label",)

def probe(mode):
    cls = Labelled if mode == "slot" else VersionRange
    original = cls.from_bounds("1", "2")
    if mode == "control":
        return "1.5" in original
    if mode == "slot":
        original.label = "stable"
    try:
        clone = copy(original)
    except TypeError as err:
        if "cannot create 'VersionRange'" not in str(err):
            raise
        return "constructor rejected copy"
    if type(clone) is not cls or clone != original:
        return "different range"
    if mode == "slot":
        return getattr(clone, "label", "missing label")
    return "equal"
""",
        checks=[
            ("primary", "Copy a plain version range", "plain", "equal"),
            ("control", "Membership inside the bounds", "control", True),
            ("companion", "Copy the subclass slot", "slot", "stable"),
        ],
        observed="constructor rejected copy",
    ),
}


def api(path):
    raw = subprocess.check_output(["gh", "api", f"repos/{PROJECT}/{path}"], timeout=60)
    return json.loads(raw)


def green_pr(sha):
    data = api(f"actions/runs?head_sha={sha}&per_page=100")
    runs = [r for r in data["workflow_runs"] if r["event"] == "pull_request"]
    if data["total_count"] != len(data["workflow_runs"]) or {r["name"] for r in runs} != WORKFLOWS:
        raise ValueError("Unexpected PR workflow inventory")
    receipts = []
    for run in runs:
        if run["head_sha"] != sha or run["status"] != "completed" or run["conclusion"] != "success":
            raise ValueError("No fully green CI record on this revision")
        receipt = {
            k: run[k]
            for k in ("name", "html_url", "head_sha", "run_attempt", "conclusion", "created_at")
        }
        if run["name"] == "Test":
            jobs = api(f"actions/runs/{run['id']}/jobs?per_page=100")
            if (
                not jobs["jobs"]
                or jobs["total_count"] != len(jobs["jobs"])
                or any(j["conclusion"] != "success" or j["head_sha"] != sha for j in jobs["jobs"])
            ):
                raise ValueError("Incomplete or nonpassing test job inventory")
            receipt["jobs"] = [j["name"] for j in jobs["jobs"]]
        receipts.append(receipt)
    return receipts


def prepare(n):
    entry = CASES[n]
    base = entry["base"]
    names = (
        git(REPO, "ls-tree", "-r", "--name-only", base, "--", "src/packaging").decode().splitlines()
    )
    files = read_files(REPO, base, [k for k in names if k.endswith(".py")])
    files["sample_api.py"] = entry["adapter"].encode()
    checks = [
        Check(
            id=role,
            role=role,
            rule=rule,
            call="sample_api.probe",
            args=[arg],
            expected=expected,
            **({"observed": entry["observed"]} if role == "primary" else {}),
        )
        for role, rule, arg, expected in entry["checks"]
    ]
    case = Case(
        id=f"packaging_{n}",
        issue=entry["issue"],
        base_sha=base,
        files=sorted(files),
        source=["src/packaging/" + entry["file"]],
        checks=checks,
        timeout=100,
    )
    return case, files


def compare(n):
    entry = CASES[n]
    case, files = prepare(n)
    outputs = {}
    for stage in ("earlier", "later"):
        head = entry[stage]
        if review.merge_base(REPO, case.base_sha, head) != case.base_sha:
            raise ValueError("Unexpected ancestry")
        result = review.run(case, REPO, head, case.base_sha, files=files)
        print(
            n,
            stage,
            result["decision"],
            [(r["id"], r["before"], r["actual"]) for r in result["rows"]],
            flush=True,
        )
        outputs[stage] = {
            k: result[k]
            for k in (
                "decision",
                "reproduction",
                "run_id",
                "seal",
                "patch",
                "rows",
                "backend",
                "attempts",
                "review",
                "order",
                "timing",
            )
        }
    if outputs["earlier"]["seal"] != outputs["later"]["seal"]:
        raise ValueError("Checks changed within the comparison")
    return outputs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--ci", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    ROOT.mkdir(exist_ok=True, parents=True)
    if args.fetch:
        refs = [c[k] for c in CASES.values() for k in ("base", "earlier", "later")]
        subprocess.run(["git", "init", "--bare", "-q", str(REPO)], check=True)
        git(REPO, "fetch", "--no-tags", "--depth=8", f"https://github.com/{PROJECT}.git", *refs)
    for n, entry in CASES.items():
        if args.ci:
            rows = green_pr(entry["earlier"])
            (ROOT / f"{n}-ci.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf8")
        if args.execute:
            rows = compare(n)
            (ROOT / f"{n}-cases.json").write_text(
                json.dumps(rows, indent=2) + "\n", encoding="utf8"
            )


if __name__ == "__main__":
    main()
