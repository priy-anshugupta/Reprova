"""Only path metadata and earlier issues enter the study. No patches or PR bodies."""

import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from reprova.domain import canonical, digest

HERE = Path(__file__).parent
ROOT = Path(".reprova/breadth")
PROJECTS = {
    "pallets/click": "src/click",
    "more-itertools/more-itertools": "more_itertools",
    "pypa/packaging": "src/packaging",
    "mahmoud/boltons": "boltons",
    "tqdm/tqdm": "tqdm",
    "pallets/markupsafe": "src/markupsafe",
    "python-attrs/attrs": "src/attr",
    "python-hyper/h11": "h11",
    "python-semver/python-semver": "src/semver",
    "theskumar/python-dotenv": "src/dotenv",
    "Python-Markdown/markdown": "markdown",
    "andialbrecht/sqlparse": "sqlparse",
    "hukkin/tomli": "src/tomli",
}
QUERY = """query($owner:String!,$name:String!,$cursor:String){
 repository(owner:$owner,name:$name){
 pullRequests(first:50,after:$cursor,states:MERGED,orderBy:{field:CREATED_AT,direction:DESC}){
 pageInfo{hasNextPage endCursor}
 nodes{number title createdAt target:baseRefOid head:headRefOid
 files(first:80){nodes{path}}
 closingIssuesReferences(first:2){nodes{number title body createdAt lastEditedAt repository{nameWithOwner}}}}
 }}}"""
SKIP = re.compile(
    r"\b(cve|security|vulnerabilit\w*|dos|redos|xss|malicious|exploit|overflow|exhaustion|hangs?|infinite)\b",
    re.I,
)


def prior():
    ids = {("Python-Markdown/markdown", n) for n in [1771, 1688, 1760, 1755]}
    ids.update(("pypa/packaging", n) for n in [1504, 1555])
    ids.update(("python-semver/python-semver", n) for n in [484])
    heads = set()
    root = HERE.parent
    for row in (
        json.loads((root / "blind/evidence/frozen.json").read_bytes())
        + json.loads((root / "targeted/cohort.json").read_bytes())["items"]
    ):
        ids.add((row["project"], row["number"]))
        heads.add(row["head"])
    for n, r in json.loads((root / "pr_pilot/pins.json").read_bytes()).items():
        ids.add((r["repo"], int(n)))
        heads.add(r["head"])
    return ids, heads


def command(*args):
    return (
        subprocess.run(args, check=True, capture_output=True, timeout=300).stdout.decode().strip()
    )


def location(project):
    return ROOT / project.replace("/", "-")


def draw(project, *, exclude=(), limit=10, cache_name="selection.json"):
    folder = location(project)
    folder.mkdir(exist_ok=True, parents=True)
    final = folder / cache_name
    if final.exists():
        return json.loads(final.read_bytes())
    ids, heads = prior()
    for item in exclude:
        ids.add((item["project"], item["number"]))
        heads.add(item["head"])
    pkg = PROJECTS[project]
    owner, name = project.split("/")
    url = f"https://github.com/{project}.git"

    def git(*args):
        return command("git", "-C", str(folder), *args)

    if not (folder / "HEAD").exists():
        git("init", "--bare")
    rows = []
    cursor = None
    for page in range(6):
        cache = folder / f"metadata-{page}.json"
        if not cache.exists():
            args = [
                "gh",
                "api",
                "graphql",
                "-f",
                "query=" + QUERY,
                "-f",
                "owner=" + owner,
                "-f",
                "name=" + name,
            ]
            if cursor:
                args.extend(["-f", "cursor=" + cursor])
            for attempt in range(3):
                try:
                    data = json.loads(command(*args))["data"]["repository"]["pullRequests"]
                    break
                except subprocess.CalledProcessError:
                    if attempt == 2:
                        raise
                    time.sleep(3)
            cache.write_bytes(canonical(data))
        data = json.loads(cache.read_bytes())
        group = []
        for row in data["nodes"]:
            if (project, row["number"]) in ids or row["head"] in heads or SKIP.search(row["title"]):
                continue
            paths = [
                f["path"]
                for f in (row["files"] or {}).get("nodes", [])
                if f["path"].startswith(pkg + "/")
                and f["path"].endswith(".py")
                and "/tests/" not in f["path"]
                and not Path(f["path"]).name.startswith("test_")
            ]
            if not paths:
                continue
            issue = next(
                (
                    i
                    for i in row["closingIssuesReferences"]["nodes"]
                    if i["repository"]["nameWithOwner"].lower() == project.lower()
                    and i["createdAt"] < row["createdAt"]
                    and (not i["lastEditedAt"] or i["lastEditedAt"] < row["createdAt"])
                    and not SKIP.search(i["title"])
                ),
                None,
            )
            group.append(
                dict(
                    number=row["number"],
                    head=row["head"],
                    target=row["target"],
                    paths=paths,
                    issue=issue,
                )
            )
        if group:
            git(
                "fetch",
                "-q",
                "--no-tags",
                "--no-recurse-submodules",
                url,
                "HEAD:refs/heads/trunk",
                *[f"refs/pull/{i['number']}/head:refs/pulls/{i['number']}" for i in group[:16]],
            )
        for row in group[:16]:
            try:
                base = git("merge-base", "--all", row["target"], row["head"])
            except subprocess.CalledProcessError:
                continue
            if (
                not re.fullmatch("[a-f0-9]{40}", base)
                or base == row["head"]
                or row["head"] in heads
            ):
                continue
            heads.add(row["head"])
            rows.append(dict(project=project, package=pkg, base=base, **row))
            if len(rows) == limit:
                break
        cursor = data["pageInfo"]["endCursor"]
        if len(rows) == limit or not data["pageInfo"]["hasNextPage"]:
            break
    print(project, len(rows), flush=True)
    final.write_bytes(canonical(rows))
    return rows


def public(row):
    issue = row["issue"]
    return dict(row, issue=issue["number"] if issue else None, issue_hash=digest(canonical(issue)))


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = [row for group in pool.map(draw, PROJECTS) for row in group]
    assert len(rows) == len({i["head"] for i in rows}) > 100
    (ROOT / "pins.json").write_bytes(canonical(rows))
    lock = dict(cohort=digest(canonical(rows)), items=[public(row) for row in rows])
    with (HERE / "pins.json").open("x", encoding="utf8") as stream:
        json.dump(lock, stream, indent=2)
    print(lock["cohort"], len(rows))
