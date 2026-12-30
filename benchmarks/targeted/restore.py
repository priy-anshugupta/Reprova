"""Rebuild the exact round from issue and commit pins, fail if upstream text changed."""

import json
import re

from collect import HERE, PROJECTS, ROOT, command
from freeze import freeze, manifest

from reprova.domain import canonical, digest

COHORT = "9c62ad4941bfb058df4ccca9b97faf8b901426ff6362bde4767845b670f79467"


def rebuild(lock, load):
    rows = []
    for pin in lock["items"]:
        project = pin["project"]
        if PROJECTS[project] != pin["package"] or type(pin["issue"]) is not int:
            raise ValueError("Unexpected issue reference")
        source = load(project, pin["issue"])
        issue = dict(
            number=pin["issue"],
            createdAt=pin["reported"],
            lastEditedAt=pin["edited"],
            title=source["title"],
            body=source["body"],
        )
        metadata = {
            k: pin[k]
            for k in (
                "project",
                "package",
                "number",
                "target",
                "base",
                "head",
                "createdAt",
                "paths",
            )
        }
        row = freeze(dict(metadata, issue=issue))
        if row["report_sha"] != pin["report_sha"]:
            raise ValueError(f"Report changed: {project}#{pin['issue']}")
        rows.append(row)
    if (
        manifest(rows) != lock["items"]
        or digest(canonical(rows)) != COHORT
        or lock["cohort"] != COHORT
    ):
        raise ValueError("Original calls cannot be regenerated")
    return rows


def restore():
    if (ROOT / "frozen.json").exists() or list(ROOT.glob("*.measured")):
        raise ValueError("Use a fresh checkout to repeat this round")
    lock = json.loads((HERE / "cohort.json").read_bytes())
    rows = rebuild(
        lock, lambda project, num: json.loads(command("gh", "api", f"repos/{project}/issues/{num}"))
    )
    ROOT.mkdir(parents=True, exist_ok=True)
    for project, package in PROJECTS.items():
        subset = [r for r in rows if r["project"] == project]
        refs = sorted({r[field] for r in subset for field in ("base", "head", "target")})
        if not all(re.fullmatch("[0-9a-f]{40}", ref) for ref in refs):
            raise ValueError("Expected pinned Git object IDs")
        path = ROOT / package
        command("git", "init", "--bare", str(path))
        command(
            "git",
            "-C",
            str(path),
            "fetch",
            "-q",
            "--no-tags",
            "--no-recurse-submodules",
            f"https://github.com/{project}.git",
            *refs,
        )
        for item in subset:
            actual = command(
                "git", "-C", str(path), "merge-base", "--all", item["target"], item["head"]
            )
            if actual != item["base"]:
                raise ValueError("Fork point mismatch")
    with (ROOT / "frozen.json").open("xb") as f:
        f.write(canonical(rows))


if __name__ == "__main__":
    restore()
