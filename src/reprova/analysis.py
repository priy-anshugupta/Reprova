"""Bounded, opt-in transformations of approved inputs and passing implementations."""

import ast
import copy
import itertools
import json
import subprocess
import time

from .domain import Blocked, Case, Check, canonical, compile_checks, digest
from .runner import runtime, trial
from .trees import apply, hashes


def expand(case: Case, seed: str, policy: str):
    """The user declares that the expected value is invariant under this relation."""
    check = next((c for c in case.checks if c.id == seed), None)
    if not check or not check.call or len(check.args) != 1 or not isinstance(check.args[0], list):
        raise ValueError("Select a check with one positional list argument")
    values = check.args[0]
    if not 1 <= len(values) <= 5:
        raise ValueError("Use a list with one to five items")
    if policy == "repeat":
        candidates = (
            values[:i] + [item] + values[i:] for item in values for i in range(len(values) + 1)
        )
    elif policy == "permute":
        candidates = (list(v) for v in itertools.permutations(values))
    else:
        raise ValueError("Policy must be repeat or permute")
    seen = {
        canonical([c.call, c.args, c.kwargs]): canonical(c.expected) for c in case.checks if c.call
    }
    extra = []
    for value in candidates:
        key = canonical([check.call, [value], check.kwargs])
        if key in seen:
            if seen[key] != canonical(check.expected):
                raise ValueError("Policy contradicts an existing check")
            continue
        seen[key] = canonical(check.expected)
        extra.append(
            Check(
                id=f"{policy}_{len(extra) + 1}",
                role="companion",
                rule=f"{policy} preserves {seed}",
                call=check.call,
                args=[value],
                kwargs=check.kwargs,
                expected=check.expected,
            )
        )
    if not extra:
        raise ValueError("No new examples")
    obj = case.model_dump(exclude_unset=True)
    obj["checks"].extend(c.model_dump(exclude_unset=True) for c in extra)
    if case.proposal:
        obj["approved"] = False
    return Case.model_validate(obj)


OPS = {
    ast.Lt: ast.LtE,
    ast.Gt: ast.GtE,
    ast.LtE: ast.Lt,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
}


def mutants(raw):
    tree = ast.parse(raw)
    offsets = list(itertools.accumulate(map(len, raw.splitlines(keepends=True)), initial=0))
    for n in ast.walk(tree):
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            operator = n.ops[0]
        elif isinstance(n, ast.BinOp):
            operator = n.op
        else:
            continue
        replacement = OPS.get(type(operator))
        if not replacement:
            continue
        changed = copy.deepcopy(n)
        if isinstance(changed, ast.Compare):
            changed.ops = [replacement()]
        else:
            changed.op = replacement()
        start = offsets[n.lineno - 1] + n.col_offset
        end = offsets[n.end_lineno - 1] + n.end_col_offset
        body = raw[:start] + b"(" + ast.unparse(changed).encode() + b")" + raw[end:]
        yield (
            dict(
                line=n.lineno,
                operator=type(operator).__name__,
                replacement=replacement.__name__,
                digest=digest(body),
            ),
            body,
        )


def strength(case, files, patch, local, limit, equivalent=None, domain=None):
    """Exploratory one-pass screen. No score from a setup failure or non-passing baseline."""
    from .syntax import mutants as native_mutants

    if not 1 <= limit <= 20:
        raise ValueError("Mutation limit must be 1 to 20")
    if case.proposal and (not case.approved or digest(canonical(hashes(files))) != case.proposal):
        raise Blocked("Approve the case and check the source digest first")
    generated, nodes = compile_checks(case)
    base = apply(files, patch, case.source) if patch else files.copy()
    if generated:
        base[case.adapter.generated] = generated
    from .dependencies import check_profile

    backend = runtime(case, local)
    check_profile(case, files, backend)
    if any(v["status"] != "PASS" for v in trial(case, base, nodes, backend).values()):
        raise Blocked("Strength requires a passing suite. Supply a correct patch.")
    results = []
    expanded = None
    if domain:
        from .properties import enumerate_case

        expanded = enumerate_case(case, domain)
        if expanded.proposal:
            raise Blocked("Review the expanded draft before mutation analysis")
        extra_body, extra_nodes = compile_checks(expanded)
        expanded_base = {**base, case.adapter.generated: extra_body}
        reference = trial(expanded, expanded_base, extra_nodes, backend)
        if any(v["status"] != "PASS" for v in reference.values()):
            raise Blocked("Property fails on the real change. Run followup to confirm.")
    started = time.monotonic()
    for path in sorted(case.source):
        if len(results) >= limit or time.monotonic() - started >= 300:
            break
        candidates = (
            mutants(base[path]) if case.language == "python" else native_mutants(path, base[path])
        )
        for info, variant in candidates:
            if len(results) >= limit or time.monotonic() - started >= 300:
                break
            if equivalent and info["digest"] in equivalent:
                reason = equivalent[info["digest"]]
                if not isinstance(reason, str) or not reason.strip():
                    raise ValueError("Equivalent mutations need a review justification")
                results.append(dict(info, file=path, outcome="equivalent", reason=reason))
                continue
            try:
                if case.language == "python":
                    compile(variant, path, "exec")
                rows = trial(case, {**base, path: variant}, nodes, backend)
                failures = [k for k, v in rows.items() if v["status"] == "FAIL"]
                unknown = any(v["status"] not in ("FAIL", "PASS") for v in rows.values())
                status = "unresolved" if unknown else ("killed" if failures else "survived")
                results.append(dict(info, file=path, outcome=status, checks=failures))
                if status == "survived" and expanded:
                    try:
                        extra = trial(
                            expanded, {**expanded_base, path: variant}, extra_nodes, backend
                        )
                        results[-1]["followup"] = [
                            dict(check=c.id, inputs=c.args, expected=c.expected)
                            for c in expanded.checks[len(case.checks) :]
                            if extra[c.id]["status"] == "FAIL"
                        ][:5]
                        results[-1]["uncertain"] = any(
                            r["status"] not in ("PASS", "FAIL") for r in extra.values()
                        )
                    except Blocked:
                        results[-1]["uncertain"] = True
            except (Blocked, SyntaxError) as exc:
                results.append(dict(info, file=path, outcome="unresolved", error=str(exc)))
    killed = sum(r["outcome"] == "killed" for r in results)
    eligible = sum(r["outcome"] != "equivalent" for r in results)
    if equivalent and set(equivalent) - {r["digest"] for r in results}:
        raise ValueError("Unmatched mutation digest in equivalence review")
    return dict(
        case=case.id,
        language=case.language,
        framework=case.test_framework,
        backend=backend,
        mutations=results,
        attempted=len(results),
        killed=killed,
        eligible=eligible,
        unresolved=sum(r["outcome"] == "unresolved" for r in results),
        fraction=killed / eligible if eligible else None,
        advisory=True,
    )


def evaluate(manifest, local):
    from .engine import run
    from .trees import snapshot

    results = []
    for line in manifest.read_text(encoding="utf8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if item["label"] not in ("correct", "incorrect"):
            raise ValueError("Unknown evaluation label")
        path = manifest.parent / item["case"]
        try:
            c = Case.load(path)
            files = snapshot(c, path.parent / c.repo_path)
            decision = run(
                c, files, local=local, patch=(manifest.parent / item["patch"]).read_bytes
            )
            results.append(dict(item, run_id=decision["run_id"], decision=decision["decision"]))
        except (Blocked, ValueError, OSError, subprocess.SubprocessError) as exc:
            results.append(dict(item, decision="BLOCKED", reason=str(exc)))
    if not results:
        raise ValueError("Empty evaluation")
    counts = {}
    for label in ("correct", "incorrect"):
        rows = [r["decision"] for r in results if r["label"] == label]
        accepted = rows.count("VERIFIED_FOR_SCOPE")
        rejected = rows.count("CHANGES_REQUIRED")
        counts[label] = dict(
            total=len(rows),
            accepted=accepted,
            rejected=rejected,
            unresolved=len(rows) - accepted - rejected,
        )
    return dict(counts=counts, results=results)
