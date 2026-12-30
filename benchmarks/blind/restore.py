"""Restore only the published PR pins into a fresh ignored benchmark directory."""

import json
import re
from pathlib import Path

from collect import PROJECTS, ROOT, run

from reprova.domain import digest

EVIDENCE = Path(__file__).with_name("evidence")
COHORT = "157c903865871d20c91ef39b1aa2eece19a0bad5604ae8f5e5a4dbbc15250bfd"


def restore():
    data = (EVIDENCE / "frozen.json").read_bytes()
    if digest(data) != COHORT:
        raise ValueError("Changed cohort")
    rows = json.loads(data)
    ROOT.mkdir(parents=True, exist_ok=True)
    if (ROOT / "frozen.json").exists() or list(ROOT.glob("*.result")):
        raise ValueError("Use a fresh checkout for a clean rerun")
    for project, package in PROJECTS.items():
        subset = [r for r in rows if r["project"] == project]
        refs = sorted({r[field] for r in subset for field in ("base", "head", "target")})
        if len(subset) != 22 or not all(re.fullmatch("[0-9a-f]{40}", ref) for ref in refs):
            raise ValueError("Invalid pins")
        path = ROOT / package.split("/")[-1]
        run("git", "init", "--bare", str(path))
        run(
            "git",
            "-C",
            str(path),
            "fetch",
            "--no-tags",
            "--no-recurse-submodules",
            f"https://github.com/{project}.git",
            *refs,
        )
        for item in subset:
            actual = run(
                "git", "-C", str(path), "merge-base", "--all", item["target"], item["head"]
            )
            if actual != item["base"]:
                raise ValueError("Fork point mismatch")
    with (ROOT / "frozen.json").open("xb") as f:
        f.write(data)


if __name__ == "__main__":
    restore()
