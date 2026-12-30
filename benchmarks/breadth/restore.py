"""Recover frozen public inputs without checking out or running candidate code."""

import json
import re
import sys
from collections import defaultdict

from collect import HERE, ROOT, command, location

from reprova.domain import canonical, digest

QUERY = """query($owner:String!,$name:String!,$number:Int!){
repository(owner:$owner,name:$name){
issue(number:$number){number title body createdAt lastEditedAt repository{nameWithOwner}}}}"""


def main():
    holdout = "--holdout" in sys.argv
    source = HERE.parent / "routes" / "holdout" if holdout else HERE
    target = ROOT / "routes" if holdout else ROOT
    lock = json.loads((source / "pins.json").read_bytes())
    groups = defaultdict(set)
    raw = []
    for pin in lock["items"]:
        item = pin.copy()
        project = item["project"]
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", project):
            raise ValueError("Bad repository")
        for k in ("base", "head", "target"):
            if not re.fullmatch("[0-9a-f]{40}", item[k]):
                raise ValueError("Bad revision")
            groups[project].add(item[k])
        if item["issue"]:
            owner, name = project.split("/")
            record = json.loads(
                command(
                    "gh",
                    "api",
                    "graphql",
                    "-f",
                    "query=" + QUERY,
                    "-f",
                    "owner=" + owner,
                    "-f",
                    "name=" + name,
                    "-F",
                    "number=" + str(item["issue"]),
                )
            )
            item["issue"] = record["data"]["repository"]["issue"]
        if digest(canonical(item["issue"])) != item.pop("issue_hash"):
            raise ValueError(f"Prior report changed in {project}. Keep the original lock.")
        raw.append(item)
    if digest(canonical(raw)) != lock["cohort"]:
        raise ValueError("Cohort mismatch")
    for project, commits in groups.items():
        folder = location(project)
        folder.mkdir(parents=True, exist_ok=True)
        if not (folder / "HEAD").exists():
            command("git", "-C", str(folder), "init", "--bare")
        command(
            "git",
            "-C",
            str(folder),
            "fetch",
            "-q",
            "--no-tags",
            "--no-recurse-submodules",
            f"https://github.com/{project}.git",
            *sorted(commits),
        )
    target.mkdir(exist_ok=True, parents=True)
    (target / "pins.json").write_bytes(canonical(raw))


if __name__ == "__main__":
    main()
