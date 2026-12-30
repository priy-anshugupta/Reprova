"""Automatic PR entry point. A screen is advisory, never a certified fix."""

from collections import Counter

from . import ci, reports, review
from .author_examples import added
from .batteries import current_battery
from .bootstrap import ensure
from .discover import generic, production
from .domain import Blocked, canonical, digest
from .issue_probes import SQL_ADAPTER, issue_checks
from .reach import changed_lines, summary
from .screen import execute, package_tree, paired
from .selector import select
from .trees import git


def changed_paths(repo, base, head):
    diff = git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--name-only",
        "-z",
        base,
        head,
        "--",
    )
    return [p.decode("utf8") for p in diff.split(b"\0") if p]


def projected(original, candidate, checks, package, backend):
    if not checks:
        return []
    # Keep the PR's literal examples out of the independent workers.
    anchor = current_battery(package)[0]
    order = [anchor, *checks]

    def compare(tree):
        first = execute(tree, order, ".", backend)
        again = execute(tree, order[::-1], ".", backend)
        if canonical(first["checks"]) != canonical(again["checks"]):
            raise Blocked("Author observations vary across runs.")
        return first

    rows = paired(compare(original), compare(candidate), order)
    if rows[0]["finding"] != "STABLE":
        raise Blocked("Control for author examples failed.")
    return [
        dict(row, source=c.rule, call=c.call, args=c.args, kwargs=c.kwargs, expected=c.expected)
        for row, c in zip(rows[1:], checks, strict=True)
    ]


def screen(
    repo, base, head, *, title="", model=None, shortlist=False, author_examples=False, report=""
):
    paths = changed_paths(repo, base, head)
    folder = next(
        (
            p
            for p in ("sqlparse", "markdown", "src/dotenv")
            if any(name.startswith(p + "/") and name.endswith(".py") for name in paths)
            and git(repo, "ls-tree", base, "--", p + "/__init__.py")
        ),
        None,
    )
    if folder:
        checks = current_battery(folder)
        root = "src" if folder.startswith("src/") else "."
        original = package_tree(repo, base, folder)
    else:
        checks, root, original = generic(repo, base, paths, report)
    extra = issue_checks(report, folder, paths, checks) if report else []
    if folder is None and extra:
        # A literal assertion in the report carries more information than a
        # speculative observation of the same input. Preserve real base assertions.
        explicit = {canonical([c.call, c.args]) for c in extra if c.id.startswith("assert_issue_")}
        checks = [
            c
            for c in checks
            if not (c.id.startswith("observe_") and canonical([c.call, c.args]) in explicit)
        ]
    checks = checks + extra
    if len(checks) < 2:
        raise Blocked("NEEDS_INFO: Supply an independent example or run reprova init --auto.")
    if shortlist and extra:
        checks = list({c.id: c for c in [checks[0], *extra]}.values())
    selection = select(title, checks, model) if shortlist else None
    if selection:
        checks = [c for c in checks if c.id in selection["selected"]]
    if not any(c.role == "control" for c in checks):
        checks[0] = checks[0].model_copy(update={"role": "control"})
    # Generation is complete. Only now obtain changed line coordinates.
    candidate = package_tree(repo, head, folder) if folder else production(repo, head, root)
    scopes = changed_lines(
        repo, base, head, sorted(set(paths) & (original.keys() | candidate.keys()))
    )
    if any(c.call == "rv_sql.tokens" for c in checks):
        for tree in (original, candidate):
            if "rv_sql.py" in tree:
                raise Blocked("Reserved SQL probe helper path")
            tree["rv_sql.py"] = SQL_ADAPTER
    backend = ensure()
    first = execute(original, checks, root, backend, targets=scopes[0])
    second = execute(candidate, checks, root, backend, targets=scopes[1])
    rows = paired(first, second, checks)
    # A single run never establishes repeatability. Retry any apparent change
    # with the same checks in the opposite order, in fresh containers.
    differences = {"NEW_MISMATCH", "NOW_MATCHES", "BEHAVIOR_CHANGED"}
    repeat = any(row["finding"] in differences for row in rows)
    if repeat:
        for tree, reference, scope in (
            (original, first, scopes[0]),
            (candidate, second, scopes[1]),
        ):
            again = execute(tree, checks[::-1], root, backend, targets=scope)
            if canonical(again["checks"]) != canonical(reference["checks"]):
                raise Blocked(
                    "INCONCLUSIVE: Observations changed on the repeat. Inspect order and state."
                )
    for c, row in zip(checks, rows, strict=True):
        row.update(call=c.call, args=c.args, kwargs=c.kwargs)
        row["origin"] = "issue" if "_issue_" in c.id else "baseline"
        row["covered"] = row["finding"] != "INCONCLUSIVE" and any(row["hits"].values())
        if not c.id.startswith("observe_"):
            row["expected"] = c.expected
    counts = dict(Counter(r["finding"] for r in rows))
    reach = summary(rows, scopes)
    covered_changes = [r for r in rows if r["covered"] and r["finding"] in differences]
    if any(r["finding"] == "NEW_MISMATCH" for r in covered_changes):
        decision, code = "NEW_MISMATCH", 1
    elif covered_changes:
        decision, code = "BEHAVIOR_CHANGED", 1
    elif counts.get("INCONCLUSIVE"):
        decision, code = "INCONCLUSIVE", 3
    elif repeat or not any(r["covered"] for r in rows):
        decision, code = "NO_COVERAGE", 3
    elif counts.get("PERSISTENT_MISMATCH"):
        decision, code = "REVIEW_REQUIRED", 3
    else:
        decision, code = "NO_CHANGE_OBSERVED", 3
    author = {}
    if author_examples:
        try:
            extra = added(repo, base, head, paths, folder)
            author["author_examples"] = projected(original, candidate, extra, folder, backend)
        except (ValueError, Blocked) as exc:
            author["author_error"] = str(exc)[:300]
    return dict(
        **author,
        mode="advisory",
        decision=decision,
        exit_code=code,
        base=base,
        head=head,
        profile=folder or "python",
        selection=selection,
        rows=rows,
        coverage=reach,
        counts=counts,
        trials_per_revision=2 if repeat else 1,
        image=backend["image"],
        worker=backend["worker"],
        trees=[first["tree"], second["tree"]],
        checks=first["test"],
        paths=paths,
        excluded_paths=[p for p in paths if p not in original and p not in candidate],
        limitation="No approved bug specification. Review changes and run reprova init --auto to verify the intended behavior.",
    )


def verify(
    repo,
    pr=None,
    base=None,
    head=None,
    model=None,
    shortlist=False,
    author_examples=False,
    issue=None,
):
    title = ""
    if pr:
        pr = review.pr_name(repo, pr)
        target, candidate = review.fetch_missing(repo, pr)
        if head and review.resolve_commit(repo, head) != candidate:
            raise Blocked("PR head changed")
        if shortlist:
            project, number = pr.split("#")
            title = review._metadata(f"https://api.github.com/repos/{project}/pulls/{number}")[
                "title"
            ]
    else:
        target, candidate = review.revisions(repo, base, head, None)
        if shortlist:
            title = git(repo, "log", "-1", "--format=%s", candidate).decode(errors="replace")[:300]
    original = review.merge_base(repo, target, candidate)
    entry = git(repo, "ls-tree", target, "--", "reprova.json")
    if entry:
        if shortlist or model or author_examples or issue:
            raise ValueError(
                "A tracked case takes priority. Use review --author-test for explicit test nodes."
            )
        if not entry.startswith((b"100644 blob ", b"100755 blob ")):
            raise Blocked("Expected a regular target-branch reprova.json")
        case = ci.inputs(repo, "reprova.json", target, candidate)
        if case.runner_image != f"reprova-{case.adapter.image}:local":
            raise Blocked("Review the custom runner and use reprova review --case explicitly.")
        ensure(case.language)
        return review.run(case, repo, candidate, target, pr)
    report, source = reports.load_report(issue, pr, target, candidate)
    result = screen(
        repo,
        original,
        candidate,
        title=title,
        model=model,
        shortlist=shortlist,
        author_examples=author_examples,
        report=report,
    )
    if pr:
        review.freshness(pr, target, candidate)
    result.update(pr=pr, target=target, issue=source)
    result["fingerprint"] = digest(
        canonical(
            {
                k: result[k]
                for k in (
                    "base",
                    "head",
                    "checks",
                    "trees",
                    "image",
                    "worker",
                    "rows",
                    "issue",
                    "coverage",
                )
            }
        )
    )
    return result
