"""Collect only PR metadata and paths. Never return author code to the selector."""

import json
import subprocess
from pathlib import Path

ROOT = Path(".reprova/blind")
PROJECTS = {
    "andialbrecht/sqlparse": "sqlparse",
    "Python-Markdown/markdown": "markdown",
    "theskumar/python-dotenv": "src/dotenv",
}


def run(*cmd):
    return (
        subprocess.run(cmd, check=True, capture_output=True, timeout=240)
        .stdout.decode("utf8")
        .strip()
    )


def collect(project, package):
    path = ROOT / package.split("/")[-1]
    path.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/{project}.git"

    def git(*args):
        return run("git", "-C", str(path), *args)

    if not (path / "HEAD").exists():
        git("init", "--bare")
    git("fetch", "--quiet", "--no-tags", url, "HEAD:refs/heads/trunk")
    seen = set()
    rows = []
    excluded = []
    for page in range(1, 9):
        cache = path.parent / f"{path.name}-{page}.json"
        if not cache.exists():
            data = run(
                "gh",
                "api",
                f"repos/{project}/pulls?state=closed&sort=created&direction=desc&per_page=100&page={page}",
                "--jq",
                "[.[] | select(.merged_at != null) | {number,title, target:.base.sha, head:.head.sha}]",
            )
            cache.write_text(data, encoding="utf8")
        group = json.loads(cache.read_text(encoding="utf8"))
        if group:
            git(
                "fetch",
                "--quiet",
                "--no-tags",
                url,
                *[f"refs/pull/{r['number']}/head:refs/pulls/{r['number']}" for r in group],
            )
        for row in group:
            if row["number"] in seen:
                continue
            seen.add(row["number"])
            try:
                base = git("merge-base", "--all", row["target"], row["head"])
                if len(base) != 40 or base == row["head"]:
                    raise ValueError("no distinct base")
                paths = git(
                    "diff",
                    "--no-ext-diff",
                    "--no-renames",
                    "--name-only",
                    base,
                    row["head"],
                    "--",
                    package,
                )
                if not any(p.endswith(".py") for p in paths.splitlines()):
                    raise ValueError("no package Python change")
            except (subprocess.CalledProcessError, ValueError) as exc:
                excluded.append(
                    [row["number"], str(exc) if isinstance(exc, ValueError) else "git unavailable"]
                )
                continue
            rows.append(dict(project=project, package=package, base=base, **row))
            if len(rows) == 22:
                break
        print(project, page, len(rows), len(excluded), flush=True)
        if len(rows) == 22:
            break
    (ROOT / f"{path.name}-excluded.json").write_text(json.dumps(excluded))
    return rows


if __name__ == "__main__":
    pins = ROOT / "pins.json"
    if pins.exists():
        raise SystemExit("Use an empty workspace to draw another cohort")
    try:
        rows = [r for project, package in PROJECTS.items() for r in collect(project, package)]
    except subprocess.CalledProcessError as exc:
        print(exc.stderr.decode(errors="replace")[-350:])
        raise
    with pins.open("x", encoding="utf8") as stream:
        json.dump(rows, stream, indent=2)
