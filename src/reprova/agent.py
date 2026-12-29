"""One bounded investigation agent. Its only actions are reading base context,
proposing typed calls and testing those calls against approved Docker inputs.
"""

import os
from pathlib import Path

from .challenge import challenge, suggest
from .domain import Blocked, canonical, compile_checks, digest, safe
from .draft import propose
from .intake import clarify, probe, question
from .review import resolve_commit
from .runner import trial
from .trees import read_files


def investigator(files, backend):
    primary = None

    def assess(case, record):
        nonlocal primary
        case.timeout = 25
        example = next(c for c in case.checks if c.role == "primary")
        signature = canonical(
            [example.call, example.args, example.kwargs, example.observed, example.expected]
        )
        if primary and signature != primary:
            raise Blocked(
                "NEEDS_INFO: The retry changed the reported example. Confirm the exact call and results."
            )
        primary = signature
        body, nodes = compile_checks(case)
        tree = {**files, case.adapter.generated: body}
        base = trial(case, tree, nodes, backend)
        statuses = {key: r["status"] for key, r in base.items()}
        record["base"] = statuses
        record["checks"] = digest(body)
        if statuses["primary"] == "PASS":
            raise Blocked(
                "NEEDS_INFO: The reported example passes on this revision. Confirm the base and input."
            )
        if statuses["primary"] != "FAIL":
            raise ValueError("Primary did not reach the reported assertion. Check argument shapes.")
        actual = base["primary"]["phases"][1].get("actual")
        if canonical(actual) != canonical(example.observed):
            raise Blocked(
                "NEEDS_INFO: A different symptom occurred. Confirm the expected and observed results."
            )
        if statuses["control"] != "PASS":
            raise ValueError(
                "The control did not pass. Choose a simpler supported working example."
            )
        if statuses["companion"] not in {"PASS", "FAIL"}:
            raise ValueError(
                "The companion did not produce a comparable result. Check its arguments."
            )

    return assess


def investigate(
    repo,
    issue,
    files,
    model,
    out,
    base=None,
    answer=None,
    strategy="lexical",
    image="reprova-runner:local",
):
    receipt_path = out.with_suffix(".context.json")
    if out.suffix != ".json" or out.exists() or receipt_path.exists():
        raise ValueError("Use a fresh JSON output and context path")
    root = repo.resolve(strict=True)
    revision = resolve_commit(root, base) if base else "snapshot"
    if not 1 <= len(files) <= 40:
        raise ValueError("Select 1–40 approved Python production files")
    for name in files:
        if not safe(name).endswith(".py"):
            raise ValueError("The investigation assistant supports Python source files")
    selected = read_files(root, revision, files, file_limit=500_000, tree_limit=2_000_000)
    text, version = clarify(issue.read_text(encoding="utf-8-sig"), selected, out, answer)
    backend = probe(selected, image)
    try:
        case, receipt = propose(
            selected, text, model, strategy, adaptive=True, assess=investigator(selected, backend)
        )
    except Blocked as exc:
        if str(exc).startswith("NEEDS_INFO:"):
            question(out, version, str(exc).split(":", 1)[1].strip())
        raise
    case.base_sha = revision
    case.image = image
    case.repo_path = Path(os.path.relpath(root, out.resolve().parent)).as_posix()
    case.proposal = digest(canonical(receipt["source"]))
    case.approved = False
    hint = suggest(case)
    last = receipt["records"][-1]
    if "policy" in last:
        hint = None
        if last["policy"] != "none":
            try:
                extra = challenge(case, "companion", last["policy"], 1, preview=True).checks[-1]
                hint = dict(
                    policy=last["policy"],
                    seed="companion",
                    args=extra.args,
                    expected=extra.expected,
                    question="Can we apply this rule? " + extra.rule,
                    evidence=last["evidence"],
                )
            except (Blocked, ValueError):
                last["unsupported_rule"] = True
    receipt.update(
        report_revision=version,
        preflight=backend,
        base=revision,
        next_check=hint,
        case_digest=digest(canonical(case.model_dump(exclude_unset=True))),
    )
    with receipt_path.open("xb") as stream:
        stream.write(canonical(receipt))
    with out.open("x", encoding="utf8") as stream:
        stream.write(case.model_dump_json(indent=2, exclude_unset=True))
    return dict(
        case=str(out),
        context=str(receipt_path),
        attempts=receipt["attempts"],
        status="REVIEW_REQUIRED",
        base_probe=receipt["records"][-1]["base"],
        next_check=receipt["next_check"],
    )
