"""Pinned, scoped review of mixed commits. The ordinary patch gate stays strict."""

import re
import time
from pathlib import PurePosixPath

import httpx

from . import engine
from .domain import Blocked, Check, compile_checks, digest, safe
from .runner import summarize, trial
from .trees import apply, git, revision_diff, snapshot


def resolve_commit(repo, ref):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", ref) or ".." in ref:
        raise ValueError("Use a branch, tag or commit ID")
    sha = git(repo, "rev-parse", "--verify", ref + "^{commit}").decode().strip()
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise Blocked("Expected a pinned commit")
    return sha


def pr_name(repo, value):
    """Normalize public GitHub links or resolve a bare number from a GitHub origin."""
    if re.fullmatch("[1-9][0-9]*", value):
        origin = git(repo, "remote", "get-url", "origin").decode().strip()
        match = re.fullmatch(
            r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+/[\w.-]+?)(?:\.git)?/?",
            origin,
            re.ASCII,
        )
        if not match:
            raise ValueError("Use owner/repo#number when origin is not a public GitHub URL.")
        value = match[1] + "#" + value
    link = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/([1-9]\d*)/?", value, re.ASCII)
    if link:
        value = link[1] + "#" + link[2]
    if (
        not re.fullmatch(r"[\w-]+/[\w.-]+#[1-9]\d*", value, re.ASCII)
        or ".." in value
        or "/.#" in value
    ):
        raise ValueError("Expected a PR number, public GitHub URL or owner/repo#number.")
    return value


def fetch_missing(repo, pr):
    """Fetch only the requested objects. Do not switch branches or change FETCH_HEAD."""
    name = pr_name(repo, pr)
    target, change = github(name)
    missing = []
    for sha in (target, change):
        try:
            resolve_commit(repo, sha)
        except Blocked:
            missing.append(sha)
    if missing:
        owner = name.split("#")[0]
        git(
            repo,
            "fetch",
            "--no-tags",
            "--no-write-fetch-head",
            "--no-recurse-submodules",
            f"https://github.com/{owner}.git",
            *missing,
        )
    return target, change


def _metadata(url):
    # Retry only transient failures on an idempotent GET. A failed freshness check
    # must never fall back to earlier revisions or allow a successful verdict.
    for attempt in range(3):
        try:
            response = httpx.get(url, timeout=15)
            if response.status_code not in (502, 503, 504):
                return response.raise_for_status().json()
        except (httpx.NetworkError, httpx.TimeoutException, httpx.RemoteProtocolError):
            pass
        except httpx.HTTPStatusError as exc:
            raise Blocked(
                f"GitHub returned HTTP {exc.response.status_code}. Check public PR access and rate limits."
            ) from exc
        if attempt < 2:
            time.sleep(0.5 * (2**attempt))
    raise Blocked(
        "GitHub could not confirm both revisions after three attempts. Retry the live review."
    )


def github(pr):
    match = re.fullmatch(r"([\w.-]+/[\w.-]+)#([1-9]\d*)", pr, re.ASCII)
    if not match or ".." in pr:
        raise ValueError("Expected owner/repository#number")
    owner, number = match.groups()
    data = _metadata(f"https://api.github.com/repos/{owner}/pulls/{number}")
    if data.get("state") != "open":
        raise Blocked(
            "Live reviews require an open PR. Use --base and --head for historical commits."
        )
    pins = data["base"]["sha"], data["head"]["sha"]
    if not all(re.fullmatch("[0-9a-f]{40}", s) for s in pins):
        raise Blocked("Unexpected GitHub revision")
    return pins


def revisions(repo, base, head, pr):
    if pr:
        target, change = github(pr)
        if head and resolve_commit(repo, head) != change:
            raise Blocked("PR head changed")
        if base and resolve_commit(repo, base) != target:
            raise Blocked("PR target changed")
        base, head = target, change
    target = resolve_commit(repo, base)
    change = resolve_commit(repo, head or "HEAD")
    return target, change


def merge_base(repo, target, change):
    bases = git(repo, "merge-base", "--all", target, change).decode().splitlines()
    if len(bases) != 1 or bases[0] == change:
        raise Blocked("Need one merge base distinct from the candidate")
    return bases[0]


def freshness(pr, target, head):
    if github(pr) != (target, head):
        raise Blocked("PR changed during review. Rerun on the current commits.")


def pin(case, repo, base=None, head=None, pr=None):
    target, change = revisions(repo, base or (None if pr else case.base_sha), head, pr)
    original = merge_base(repo, target, change)
    if case.base_sha not in ("snapshot", original):
        raise Blocked("Case does not match the merge base")
    return case.model_copy(update={"base_sha": original}), target, change


def classify(case, path, status, old, new):
    if (
        status not in ("M", "A")
        or new not in ("100644", "100755")
        or (status == "M" and old != new)
    ):
        return "manual"
    if path in case.source:
        return "production" if status == "M" else "manual"
    p = PurePosixPath(path)
    if p.name in {"conftest.py", "__init__.py", "__main__.py", case.adapter.generated} or any(
        part.startswith(".") for part in p.parts
    ):
        return "manual"
    if p.suffix in (".md", ".rst") and p.parts[0] in ("docs", "changelog.d"):
        return "documentation"
    if p.suffix in case.adapter.extensions and (
        case.adapter.is_test(path)
        or p.name in ("test.ts", "test.js")
        or (
            p.parts[0] == "test"
            and case.language == "javascript"
            and p.name not in {"setup.js", "hooks.js", "teardown.js"}
        )
    ):
        return "author-test"
    return "manual"


def plan(case, repo, head):
    """Parse NUL-delimited raw records, including additions, deletions and mode changes."""
    if not all(re.fullmatch("[0-9a-f]{40}", s) for s in (case.base_sha, head)):
        raise ValueError("Plan requires pinned commits")
    raw = git(repo, "diff", "--raw", "--no-abbrev", "--no-renames", "-z", case.base_sha, head, "--")
    fields = raw.decode().split("\0")[:-1]
    paths = []
    for info, path in zip(fields[::2], fields[1::2], strict=True):
        old, new, before, after, status = info[1:].split()
        role = classify(case, path, status, old, new)
        paths.append(
            dict(
                path=path,
                status=status,
                role=role,
                before=before,
                after=after,
                old_mode=old,
                new_mode=new,
            )
        )
    roles = {x["role"] for x in paths}
    return dict(
        base=case.base_sha,
        head=head,
        paths=paths,
        full_diff=digest(revision_diff(case, repo, head)),
        ready="manual" not in roles and "production" in roles,
    )


def scoped(case, repo, files, review):
    if not review["ready"]:
        names = [r["path"] for r in review["paths"] if r["role"] == "manual"]
        raise Blocked(
            "Manual scope review required: " + (", ".join(names) or "no production edits")
        )
    paths = [p["path"] for p in review["paths"] if p["role"] == "production"]
    head = review["head"]
    patch = git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--no-renames",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        case.base_sha,
        head,
        "--",
        *paths,
    )
    updated = apply(files, patch, case.source)
    for path in paths:
        if updated[path] != git(repo, "cat-file", "blob", f"{head}:{path}"):
            raise Blocked("Production file differs from head: " + path)
    return patch


def author_tests(case, repo, files, patch, review, nodes, backend):
    """Run explicitly selected head tests on both trees, outside the independent suite."""
    if case.language != "python" or backend["kind"] != "docker":
        raise Blocked("Author tests require Python in Docker")
    allowed = {p["path"] for p in review["paths"] if p["role"] == "author-test"}
    tests = []
    additions = {}
    for index, node in enumerate(nodes):
        path = safe(node.split("::")[0])
        if path not in allowed or not re.fullmatch(r"[\w./-]+\.py(?:::\w+)+", node):
            raise ValueError("Choose an exact changed pytest node")
        if path not in additions:
            if int(git(repo, "cat-file", "-s", review["head"] + ":" + path)) > 500000:
                raise Blocked("Author test exceeds 500 KB")
            additions[path] = git(repo, "cat-file", "blob", review["head"] + ":" + path)
        tests.append(
            Check(
                id=f"author_{index}",
                role="companion",
                node=node,
                rule="Inspect the author's assertion",
                failure="assert",
            )
        )
    if len(tests) > 20 or len(set(nodes)) != len(nodes):
        raise ValueError("Select up to 20 unique author tests")
    # Use a separate worker request with only these nodes. No author test is a control.
    isolated = case.model_copy(
        update={"checks": tests, "files": sorted(set(files) | set(additions))}
    )
    _, ids = compile_checks(isolated)
    outcomes = []
    for tree in (files, apply(files, patch, case.source)):
        outcomes.append(
            summarize([trial(isolated, tree | additions, ids, backend) for _ in range(3)])
        )
    rows = []
    for t in tests:
        before, after = (s[t.id] for s in outcomes)
        label = {
            ("FAIL", "PASS"): "ASSERTION_NOW_PASSES",
            ("PASS", "PASS"): "PASSES_BOTH",
            ("PASS", "FAIL"): "NEW_FAILURE",
            ("FAIL", "FAIL"): "FAILS_BOTH",
        }.get((before, after), "INCONCLUSIVE")
        rows.append(dict(node=t.node, base=before, candidate=after, outcome=label))
    return rows


def run(case, repo, head, target=None, pr=None, author=(), files=None, *, target_case=None):
    files = snapshot(case, repo) if files is None else files
    review = {}

    def change():
        review.update(plan(case, repo, head), target=target or case.base_sha, pr=pr)
        if target_case:
            review["target_case"] = target_case
        patch = scoped(case, repo, files, review)
        if author:
            try:
                backend = engine.runtime(case, False)
                review["author"] = author_tests(case, repo, files, patch, review, author, backend)
            except Blocked as exc:
                review["author_error"] = str(exc)[:400]
        return patch

    def finish():
        if pr:
            freshness(pr, target, head)
        return review

    return engine.run(case, files, patch=change, label=f"Scoped review @ {head}", review=finish)
