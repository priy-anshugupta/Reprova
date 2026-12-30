"""Local evidence views, portable tests and opt-in reuse of reviewed examples."""

import json
import re

from . import engine
from .domain import Blocked, Case, canonical, compile_checks, digest


def load(run_id):
    root = engine.stored(run_id)
    result = json.loads((root / "result.json").read_bytes())
    seal = json.loads((root / "seal.json").read_bytes())
    if result["run_id"] != run_id or digest(canonical(seal)) != result["seal"]:
        raise Blocked("Evidence identity mismatch")
    return Case.model_validate(seal["case"]), result


def preservation_case(run_id, repo):
    """Rebase passing expectations on the exact fixed files, without executing code."""
    from .trees import hashes, snapshot

    original, result = load(run_id)
    if result["decision"] != "VERIFIED_FOR_SCOPE" or not all(
        row["candidate"] == "PASS" for row in result["rows"]
    ):
        raise Blocked("Choose a verified repair with all candidate checks passing.")
    if not result.get("candidate_files"):
        raise Blocked("This run predates candidate file tracking. Verify the repair again.")
    data = original.model_dump(exclude_unset=True)
    for field in ("proposal", "proposal_kind", "approved"):
        data.pop(field, None)
    data.update(base_sha="snapshot", repo_path=".")
    for check in data["checks"]:
        if check["role"] != "control":
            check["role"] = "preserve"
        check.pop("observed", None)
    case = Case.model_validate(data)
    if hashes(snapshot(case, repo)) != result["candidate_files"]:
        raise Blocked("Registered files differ from the verified repair. Check out the fixed tree.")
    return case


def finding(run_id, key):
    case, result = load(run_id)
    if not any(r["id"] == key and r["finding"] for r in result["rows"]):
        raise ValueError("Choose an existing confirmed finding")
    return case, next(c for c in case.checks if c.id == key)


def export_test(run_id, key, out):
    case, check = finding(run_id, key)
    if check.node:
        return dict(existing_node=check.node, action="Use this test with its original fixtures")
    if case.language != "python" or out.suffix != ".py":
        raise ValueError("Choose a Python call and .py destination")
    name = re.sub("[^a-z0-9_]+", "_", check.call.lower()).strip("_")
    export = check.model_copy(update={"id": (name[:32] + "_" + check.id)[:60]})
    body, _ = compile_checks(case.model_copy(update={"checks": [export]}))
    with out.open("xb") as stream:
        stream.write(body)
    return dict(
        path=str(out),
        sha256=digest(body),
        call=check.call,
        origin=run_id,
        import_root=case.import_root,
    )


def recall(case, run_id, key):
    """Copy a specific approved example into a new proposal. Never trust a stale result."""
    original, check = finding(run_id, key)
    if (
        not check.call
        or original.language != case.language
        or check.call not in {c.call for c in case.checks}
    ):
        raise ValueError("Choose a matching language and call already in the new contract")
    for prior in case.checks:
        if prior.call == check.call and canonical([prior.args, prior.kwargs]) == canonical(
            [check.args, check.kwargs]
        ):
            raise Blocked("This input is already declared. Check for conflicting expectations.")
    item = check.model_dump(exclude_unset=True)
    item.pop("observed", None)
    item.update(
        id="saved_" + digest(canonical([run_id, key]))[:12],
        role="preserve",
        rule=f"Previously confirmed {run_id}/{key}: {check.rule}"[:500],
    )
    obj = case.model_dump(exclude_unset=True)
    obj["checks"].append(item)
    obj["approved"] = False
    return Case.model_validate(obj)


def groups(rows):
    result = {}
    for r in rows:
        if r["finding"]:
            k = r["finding"], r["rule"]
            bucket = result.setdefault(k, dict(example=r, count=0))
            bucket["count"] += 1
            if len(canonical(r["input"])) < len(canonical(bucket["example"]["input"])):
                bucket["example"] = r
    return list(result.values())


def differences(runs):
    """Report measured differences only within one sealed suite."""
    reviews = [r for r in runs if r["patch"]]
    if len(reviews) < 2:
        return []
    if len({r["seal"] for r in reviews}) != 1:
        raise Blocked("Cannot compare different seals")
    result = []
    for rows in zip(*(r["rows"] for r in reviews), strict=True):
        if len({r["id"] for r in rows}) != 1:
            raise Blocked("Mismatched check IDs")
        if any(r["candidate"] not in ("PASS", "FAIL") for r in rows):
            continue
        if len({canonical([r["candidate"], r["actual"]]) for r in rows}) > 1:
            result.append(
                dict(
                    check=rows[0]["id"],
                    rule=rows[0]["rule"],
                    input=rows[0]["input"],
                    expected=rows[0]["expected"],
                    results=[
                        dict(
                            run=r["run_id"],
                            label=r["label"],
                            outcome=row["candidate"],
                            actual=row["actual"],
                        )
                        for r, row in zip(reviews, rows, strict=True)
                    ],
                )
            )
    return sorted(result, key=lambda d: len(canonical(d["input"])))
