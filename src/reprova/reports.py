"""Read an original public issue without sending candidate source to the generator."""

import json
import shutil
import subprocess

from .domain import Blocked, digest

QUERY = """query($owner:String!, $name:String!, $number:Int!) {
 repository(owner:$owner,name:$name) {
 pullRequest(number:$number) {
 createdAt headRefOid baseRefOid
 closingIssuesReferences(first:5) {
 nodes {number title body createdAt lastEditedAt repository{nameWithOwner}}
 }}}}"""


def report_text(issue):
    return issue["title"] + "\n\n" + (issue["body"] or "")


def linked(pr, target, head):
    if not shutil.which("gh"):
        return "", "GitHub CLI unavailable. Use --issue with a local report."
    project, number = pr.split("#")
    owner, name = project.split("/")
    try:
        proc = subprocess.run(
            [
                "gh",
                "api",
                "--hostname",
                "github.com",
                "graphql",
                "-f",
                "query=" + QUERY,
                "-f",
                "owner=" + owner,
                "-f",
                "name=" + name,
                "-F",
                "number=" + number,
            ],
            capture_output=True,
            check=True,
            timeout=25,
            stdin=subprocess.DEVNULL,
        )
        data = json.loads(proc.stdout)["data"]["repository"]["pullRequest"]
        if data["headRefOid"] != head or data["baseRefOid"] != target:
            raise Blocked("PR moved while reading its linked issue.")
        for issue in data["closingIssuesReferences"]["nodes"]:
            if (
                issue["repository"]["nameWithOwner"].lower() == project.lower()
                and issue["createdAt"] < data["createdAt"]
                and (not issue["lastEditedAt"] or issue["lastEditedAt"] < data["createdAt"])
            ):
                return report_text(issue), f"{project}#{issue['number']}"
    except (subprocess.SubprocessError, OSError, KeyError, TypeError, ValueError):
        return "", "Issue lookup unavailable. Use --issue with a local report."
    return "", "No unedited prior issue found. Use --issue with a local report."


def load_report(path, pr, target, head):
    if path:
        with path.open("rb") as stream:
            raw = stream.read(64001)
        if len(raw) > 64000 or not raw.strip():
            raise ValueError("Provide a nonempty UTF-8 issue report up to 64 KB")
        text, source = raw.decode("utf-8-sig"), "local issue"
    elif pr:
        text, source = linked(pr, target, head)
    else:
        return "", None
    return text, dict(source=source, sha256=digest(text.encode()) if text else None)
