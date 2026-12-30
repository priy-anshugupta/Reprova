"""Automatic PR entry point. A screen is advisory, never a certified fix."""

import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

from . import ci, guidance, reports, requirements, review, routes, scenarios
from .author_examples import added
from .batteries import current_battery
from .bootstrap import dependency_runner, ensure
from .discover import generic, production
from .domain import Blocked, canonical, digest
from .issue_probes import SQL_ADAPTER, issue_checks
from .library_probes import PROFILES, prepare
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


def compare(trees, checks, root, backend, scopes):
    jobs = os.environ.get("REPROVA_JOBS", "1")
    if jobs not in {"1", "2", "3"}:
        raise ValueError("REPROVA_JOBS must be 1, 2 or 3")

    def one(i):
        return execute(trees[i], checks, root, backend, targets=scopes[i])

    if jobs == "1" or backend.get("kind") != "docker":
        return [one(0), one(1)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(copy_context().run, one, i) for i in range(2)]
        return [f.result() for f in futures]


def screen(
    repo,
    base,
    head,
    *,
    title="",
    model=None,
    shortlist=False,
    author_examples=False,
    report="",
    rule=None,
    guide=False,
    library=None,
    deep=False,
    discovery=True,
    image=None,
):
    if deep and not rule:
        raise ValueError("Use --deep with an approved --rule.")
    if shortlist and (guide or rule):
        raise ValueError("Shortlisting cannot discard approved checks or guided probes.")
    scenario_rule = rule in scenarios.REVIEWED
    if scenario_rule:
        if library not in {None, "src/packaging"} or report or deep or guide or author_examples:
            raise ValueError("Use this reviewed packaging rule on its own with --base or --pr.")
        library = "src/packaging"
    if library and (library not in PROFILES or (rule and not scenario_rule) or report):
        raise ValueError("Choose a supported observational library profile without --rule.")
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
    adapters = {}
    # Keep fixed shortlists and reviewed rule checks independent of speculative calls.
    explore = discovery and not (shortlist or rule)
    route_tests = {} if explore else None
    if library:
        folder = library
        checks, adapters = prepare(folder, paths, "")
        if scenario_rule:
            checks, adapters = scenarios.plan(folder, paths, rule)
        elif explore:
            additional, workers = scenarios.plan(folder, paths)
            checks.extend(additional)
            adapters.update(workers)
        root = "src" if folder.startswith("src/") and folder != "src/packaging" else "."
        original = package_tree(repo, base, folder)
        if folder == "src/attr":
            original.update(package_tree(repo, base, "src/attrs"))
    elif folder:
        checks = current_battery(folder)
        root = "src" if folder.startswith("src/") else "."
        original = package_tree(repo, base, folder)
    else:
        checks, root, original = generic(repo, base, paths, report, route_tests)
    extra = issue_checks(report, folder, paths, checks) if report and not library else []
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
    if rule and not scenario_rule:
        checks = requirements.apply_rule(report, rule, checks, deep=deep)
    candidate = package_tree(repo, head, folder) if folder else production(repo, head, root)
    if library == "src/attr":
        candidate.update(package_tree(repo, head, "src/attrs"))
    insertions = {}
    scopes = changed_lines(
        repo, base, head, sorted(set(paths) & (original.keys() | candidate.keys())), insertions
    )
    details = {}
    if explore:
        if folder:
            route_tests = routes.test_sources(repo, base, paths, fixtures=True)
        entries = set()
        probes, details = routes.discover_routes(
            original, root, scopes[0], insertions, route_tests, checks, entry_points=entries
        )
        contextual, helpers = scenarios.contextual(folder, entries)
        checks.extend(contextual)
        adapters.update(helpers)
        if probes:
            routes.attach(
                (original, candidate), fixtures=any("fixtures" in r for r in details.values())
            )
            checks.extend(probes)
    if len(checks) < 2:
        raise Blocked("NEEDS_INFO: Supply an independent example or run reprova init --auto.")
    if shortlist and extra:
        checks = list({c.id: c for c in [checks[0], *extra]}.values())
    selection = select(title, checks, model) if shortlist else None
    if selection:
        checks = [c for c in checks if c.id in selection["selected"]]
    if not any(c.role == "control" for c in checks):
        checks[0] = checks[0].model_copy(update={"role": "control"})
    for tree in (original, candidate):
        if any(
            p in tree
            or "src/" + p in tree
            or p[:-3] + "/__init__.py" in tree
            or "src/" + p[:-3] + "/__init__.py" in tree
            for p in adapters
        ):
            raise Blocked("Reserved library probe path")
        tree.update(adapters)
    if any(c.call == "rv_sql.tokens" for c in checks):
        for tree in (original, candidate):
            if "rv_sql.py" in tree:
                raise Blocked("Reserved SQL probe helper path")
            tree["rv_sql.py"] = SQL_ADAPTER
    backend = dependency_runner(image) if image is not None else ensure()
    trees = (original, candidate)
    first, second = compare(trees, checks, root, backend, scopes)
    rows = paired(first, second, checks)
    feedback = dict(enabled=guide, added=0, initial=summary(rows, scopes))
    if guide:
        additional, more = guidance.follow_up(
            original, checks, rows, guidance.gaps(rows, scopes), details
        )
        details.update(more)
        if additional:
            expanded = checks + additional
            pair = compare(trees, expanded, root, backend, scopes)
            for reference, full in zip((first, second), pair, strict=True):
                if canonical(reference["checks"]) != canonical(
                    {c.id: full["checks"][c.id] for c in checks}
                ):
                    raise Blocked("INCONCLUSIVE: Original probes varied during coverage feedback.")
            checks = expanded
            first, second = pair
            rows = paired(first, second, checks)
            feedback["added"] = len(additional)
    # A single run never establishes repeatability. Retry any apparent change
    # with the same checks in the opposite order, in fresh containers.
    differences = {"NEW_MISMATCH", "NOW_MATCHES", "BEHAVIOR_CHANGED"}
    repeat = any(row["finding"] in differences for row in rows)
    if repeat:
        reverse = compare(trees, checks[::-1], root, backend, scopes)
        for reference, again in zip((first, second), reverse, strict=True):
            if canonical(again["checks"]) != canonical(reference["checks"]):
                raise Blocked(
                    "INCONCLUSIVE: Observations changed on the repeat. Inspect order and state."
                )
    for c, row in zip(checks, rows, strict=True):
        inputs = c.arguments("python")
        row.update(call=c.call, **inputs)
        row["origin"] = "issue" if "_issue_" in c.id else "baseline"
        if c.id.startswith("req_"):
            row["origin"] = "requirement"
        elif c.id.startswith("observe_scenario_"):
            row["origin"] = "scenario"
        elif c.id.startswith("observe_guided_"):
            row["origin"] = "guided"
        elif c.id in details:
            route = details[c.id]
            row.update(
                origin="discovery",
                route=route,
                call=route["chain"][0],
                args=inputs["args"][6][0],
                kwargs=inputs["args"][6][1],
            )
            if route["kind"] in {"instance", "property"}:
                row["constructor"] = dict(args=inputs["args"][5][0], kwargs=inputs["args"][5][1])
        row["covered"] = row["finding"] != "INCONCLUSIVE" and any(row["hits"].values())
        if not c.id.startswith("observe_"):
            row["expected"] = c.expected
    counts = dict(Counter(r["finding"] for r in rows))
    reach = summary(rows, scopes)
    without_routes = summary([r for r in rows if r["id"] not in details], scopes)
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
    assessment = None
    if rule:
        state, misses = requirements.assess(rows)
        assessment = dict(rule=rule, deep=deep, state=state, counterexamples=misses)
        if state == "INCOMPLETE_FIX":
            decision, code = state, 1
        elif decision != "NEW_MISMATCH":
            if state == "SAMPLED_REQUIREMENTS_MET" and (
                counts.get("INCONCLUSIVE") or counts.get("PERSISTENT_MISMATCH")
            ):
                decision, code = "REVIEW_REQUIRED", 3
            else:
                decision, code = state, 3
    advice = {
        "NO_COVERAGE": "No usable call reached an edit. Supply an example with --issue or select a library profile.",
        "INCONCLUSIVE": "Inspect failed calls with --json. Check input types and missing dependencies.",
        "NEEDS_CONTROL": "Add an example that already works on both revisions.",
        "NOT_REPRODUCED": "Check that the example fails on the base and reaches the fix on the candidate.",
        "INSUFFICIENT_COVERAGE": "Inspect coverage.head.untouched and add a case that executes the missed branch.",
        "INCOMPLETE_FIX": "Review the counterexamples below before merging.",
        "SAMPLED_REQUIREMENTS_MET": "All sampled cases matched. Use a tracked case for merge approval.",
        "BEHAVIOR_CHANGED": "Check the differing inputs against the intended behavior before merging.",
        "NEW_MISMATCH": "A previously matching output changed. Confirm the expectation is still valid.",
        "NO_CHANGE_OBSERVED": "Try --guide or provide an issue example that reproduces the bug.",
        "REVIEW_REQUIRED": "Inspect persistent mismatches and the original expectations.",
    }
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
        next_step=advice.get(decision),
        exit_code=code,
        base=base,
        head=head,
        profile=folder or "python",
        selection=selection,
        rows=rows,
        coverage=reach,
        feedback=feedback,
        discovery=dict(
            enabled=explore,
            added=len(details),
            reached=sum(r["covered"] and r["id"] in details for r in rows),
            invalid=sum(r["finding"] == "INCONCLUSIVE" and r["id"] in details for r in rows),
            new_head_lines=reach["head"]["hit"] - without_routes["head"]["hit"],
        ),
        requirement=assessment,
        counts=counts,
        trials_per_revision=1 + int(repeat) + int(bool(feedback["added"])),
        image=backend["image"],
        worker=backend["worker"],
        trees=[first["tree"], second["tree"]],
        checks=first["test"],
        paths=paths,
        excluded_paths=[p for p in paths if p not in original and p not in candidate],
        limitation="Sampled approved rule only. Review all findings before merging."
        if rule
        else "No approved bug specification. Review changes and run reprova init --auto to verify the intended behavior.",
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
    rule=None,
    guide=False,
    library=None,
    deep=False,
    discovery=True,
    image=None,
):
    title = ""
    if deep and not rule:
        raise ValueError("Use --deep with an approved --rule.")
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
        if (
            shortlist
            or model
            or author_examples
            or issue
            or rule
            or guide
            or library
            or not discovery
            or image is not None
        ):
            raise ValueError(
                "A tracked case takes priority. Use review --author-test for explicit test nodes."
            )
        if not entry.startswith((b"100644 blob ", b"100755 blob ")):
            raise Blocked("Expected a regular target-branch reprova.json")
        case = ci.inputs(repo, "reprova.json", target, candidate)
        if case.runner_image != f"reprova-{case.adapter.image}:local":
            raise Blocked("Review the custom runner and use reprova review --case explicitly.")
        ensure(case.language)
        return review.run(case, repo, candidate, target, pr, target_case="reprova.json")
    if library and issue:
        raise ValueError("Library profiles use fixed inputs. Omit --issue.")
    if rule and not issue and rule not in scenarios.REVIEWED:
        raise ValueError("Approve a rule against a reviewed local --issue file.")
    report, source = reports.load_report(
        issue, pr if not library and rule not in scenarios.REVIEWED else None, target, candidate
    )
    result = screen(
        repo,
        original,
        candidate,
        title=title,
        model=model,
        shortlist=shortlist,
        author_examples=author_examples,
        report=report,
        rule=rule,
        guide=guide,
        library=library,
        deep=deep,
        discovery=discovery,
        image=image,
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
                    "feedback",
                    "discovery",
                    "requirement",
                )
            }
        )
    )
    return result
