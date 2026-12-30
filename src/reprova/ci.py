"""Advisory comparison for a pair of local commits, with a value-free summary."""

import re
from pathlib import Path

from . import engine
from .domain import Blocked, Case, digest, safe
from .trees import git, revision_diff, snapshot


def inputs(repo, path, target, head):
    if not all(re.fullmatch("[0-9a-f]{40}", x) for x in (target, head)):
        raise ValueError("Use full target and head commit SHAs")
    if not safe(path).endswith(".json"):
        raise ValueError("Use a repository-relative JSON case path")
    for sha in (target, head):
        if git(repo, "cat-file", "-t", sha).strip() != b"commit":
            raise Blocked("Commit object required")
    bases = git(repo, "merge-base", "--all", target, head).decode().splitlines()
    if len(bases) != 1 or bases[0] == head:
        raise Blocked("Need one merge base distinct from the head")
    entry = git(repo, "ls-tree", "-z", target, "--", path)
    if not entry.startswith((b"100644 blob ", b"100755 blob ")):
        raise Blocked("The target contract must be a tracked regular file")
    ref = f"{target}:{path}"
    if int(git(repo, "cat-file", "-s", ref)) > 512000:
        raise Blocked("Contract exceeds 512 KB")
    case = Case.decode(git(repo, "cat-file", "blob", ref))
    if case.base_sha not in ("snapshot", bases[0]) or case.repo_path != ".":
        raise Blocked("Contract must use repository-root paths and match the merge base")
    case.base_sha = bases[0]
    return case


def receipt(result, target, head):
    """Allowlist fields suitable for a shared CI log. Keep values and diagnostics local."""
    return dict(
        schema="reprova.ci.v1",
        mode="ci",
        target=target,
        head=head,
        base=result["base"],
        case=result["case"],
        case_sha256=result["case_sha256"],
        language=result["language"],
        framework=result["framework"],
        image=result["backend"]["image"],
        run_id=result["run_id"],
        seal=result["seal"],
        patch=result["patch"],
        scoped=bool(result.get("review")),
        decision=result["decision"],
        exit_code=result["exit_code"],
        checks=[
            {key: r[key] for key in ("id", "base", "candidate", "finding")} for r in result["rows"]
        ],
    )


def summary(result, target, head):
    lines = [
        "## Reprova advisory review",
        "",
        f"**{result['decision']}** for `{result['case']}`",
        "",
        f"- Target `{target}`",
        f"- Merge base `{result['base']}`",
        f"- Head `{head}`",
        f"- Seal `{result['seal']}`",
        f"- Patch `{result['patch']}`",
        "",
        "| Check | Base | Head | Finding |",
        "| --- | --- | --- | --- |",
    ]
    if result.get("case_sha256"):
        lines[8:8] = [
            f"- Target case SHA-256 `{result['case_sha256']}`",
            f"- Runner `{result['language']}/{result['framework']}` · `{result['backend']['image']}`",
        ]
    if result.get("review"):
        from collections import Counter

        counts = Counter(x["role"] for x in result["review"]["paths"])
        lines[2:2] = [
            "**Scoped production comparison only.** Excluded tests and docs do not affect this decision.",
            f"Production {counts['production']} · Author tests {counts['author-test']} · Documentation {counts['documentation']}",
            "",
        ]
    for note in result.get("limitations", []):
        lines.insert(-3, "> " + note)
    for r in result["rows"]:
        lines.append(f"| `{r['id']}` | {r['base']} | {r['candidate']} | {r['finding'] or '–'} |")
    return "\n".join(lines) + "\n"


def review(repo: Path, path: str, target: str, head: str, mixed=False):
    case = inputs(repo, path, target, head)
    if mixed:
        from .review import run

        result = run(case, repo, head, target, target_case=path)
    else:
        result = engine.run(
            case,
            snapshot(case, repo),
            patch=lambda: revision_diff(case, repo, head),
            label=f"target {target} / head {head}",
        )
    return dict(
        result,
        case_sha256=digest(git(repo, "cat-file", "blob", f"{target}:{path}")),
        language=case.language,
        framework=case.test_framework,
    )
