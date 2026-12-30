"""Dated original reports only. Deliberately never request PR bodies, titles or patches."""

import json
import re
import subprocess
import time
from collections import Counter
from pathlib import Path

ROOT = Path(".reprova/targeted")
HERE = Path(__file__).parent
PROJECTS = {"andialbrecht/sqlparse": "sqlparse", "Python-Markdown/markdown": "markdown"}
QUERY = """query($owner:String!, $name:String!, $cursor:String){
repository(owner:$owner,name:$name){
pullRequests(first:40,after:$cursor,states:MERGED,orderBy:{field:CREATED_AT,direction:DESC}){
pageInfo{hasNextPage endCursor}
nodes{number createdAt target:baseRefOid head:headRefOid
issues:closingIssuesReferences(first:5){nodes{number title body createdAt lastEditedAt repository{nameWithOwner}}}}
}}}"""
EXCLUDE = re.compile(
    r"\b(cve|vulnerabilit\w*|security|denial of service|redos|dos|xss|performance|slow|quadratic|exponential|catastrophic|hangs?|infinite|exhaustion|recursion|malicious|overflow)\b",
    re.I,
)


def command(*args):
    return (
        subprocess.run(args, check=True, capture_output=True, timeout=240)
        .stdout.decode("utf8")
        .strip()
    )


def draw(project, package, limit):
    folder = ROOT / package
    folder.mkdir(parents=True, exist_ok=True)

    def git(*args):
        return command("git", "-C", str(folder), *args)

    url = "https://github.com/" + project + ".git"
    if not (folder / "HEAD").exists():
        git("init", "--bare")
        git("fetch", "-q", "--no-tags", url, "HEAD:refs/heads/trunk")
    previous = json.loads((HERE.parent / "blind/evidence/frozen.json").read_bytes())
    ids = {r["number"] for r in previous if r["project"] == project}
    if package == "markdown":
        ids.add(1771)
    heads = {r["head"] for r in previous}
    used = set()
    accepted = []
    excluded = Counter()
    cursor = None
    for page in range(50):
        cache = ROOT / f"{package}-{page}.json"
        if not cache.exists():
            args = [
                "gh",
                "api",
                "graphql",
                "-f",
                "query=" + QUERY,
                "-f",
                "owner=" + project.split("/")[0],
                "-f",
                "name=" + package,
            ]
            if cursor:
                args.extend(["-f", "cursor=" + cursor])
            for attempt in range(3):
                try:
                    result = json.loads(command(*args))["data"]["repository"]["pullRequests"]
                    break
                except subprocess.CalledProcessError:
                    if attempt == 2:
                        raise
                    time.sleep(2)
            cache.write_text(json.dumps(result), encoding="utf8")
        data = json.loads(cache.read_bytes())
        batch = []
        for pr in data["nodes"]:
            if pr["createdAt"] < "2019":
                break
            if pr["number"] in ids or pr["head"] in heads:
                excluded["prior"] += 1
                continue
            issues = [
                i
                for i in pr["issues"]["nodes"]
                if i["repository"]["nameWithOwner"].lower() == project.lower()
                and i["createdAt"] < pr["createdAt"]
                and (not i["lastEditedAt"] or i["lastEditedAt"] < pr["createdAt"])
                and not EXCLUDE.search(i["title"] + "\n" + i["body"][:2500])
            ]
            if not issues:
                excluded["no eligible issue"] += 1
                continue
            batch.append((pr, issues))
        if batch:
            git(
                "fetch",
                "-q",
                "--no-tags",
                url,
                *[f"refs/pull/{r['number']}/head:refs/pulls/{r['number']}" for r, _ in batch],
            )
        for pr, issues in batch:
            issue = next((i for i in issues if i["number"] not in used), None)
            if not issue or pr["head"] in heads:
                excluded["duplicate"] += 1
                continue
            try:
                base = git("merge-base", "--all", pr["target"], pr["head"])
                if len(base) != 40 or base == pr["head"]:
                    raise ValueError()
                paths = git(
                    "diff",
                    "--no-ext-diff",
                    "--no-renames",
                    "--name-only",
                    base,
                    pr["head"],
                    "--",
                    package,
                )
            except (ValueError, subprocess.CalledProcessError):
                excluded["git unavailable"] += 1
                continue
            paths = [
                p
                for p in paths.splitlines()
                if p.endswith(".py") and not Path(p).name.startswith("test_") and "/tests/" not in p
            ]
            if not paths:
                excluded["other paths"] += 1
                continue
            heads.add(pr["head"])
            used.add(issue["number"])
            accepted.append(
                dict(
                    project=project,
                    package=package,
                    base=base,
                    paths=paths,
                    issue=issue,
                    **{k: pr[k] for k in ("number", "target", "head", "createdAt")},
                )
            )
            if len(accepted) == limit:
                break
        print(package, page, len(accepted), dict(excluded), flush=True)
        cursor = data["pageInfo"]["endCursor"]
        if (
            len(accepted) == limit
            or not data["pageInfo"]["hasNextPage"]
            or data["nodes"][-1]["createdAt"] < "2019"
        ):
            break
    return accepted, dict(excluded)


if __name__ == "__main__":
    rows = []
    exclusions = {}
    try:
        for project, package in PROJECTS.items():
            part, exclusions[package] = draw(
                project, package, 18 if package == "sqlparse" else 54 - len(rows)
            )
            rows += part
    except subprocess.CalledProcessError as exc:
        print(exc.stderr.decode(errors="replace")[:240])
        raise
    with (ROOT / "reports.json").open("x", encoding="utf8") as f:
        json.dump(dict(rows=rows, exclusions=exclusions), f)
