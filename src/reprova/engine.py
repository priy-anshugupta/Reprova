"""Reproduction, verification and replay share a single comparison protocol."""

import difflib
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from contextvars import copy_context
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from jinja2 import Environment, StrictUndefined

from .domain import GENERATED, Blocked, Case, canonical, compile_checks, digest, parse_json
from .next_steps import guidance
from .properties import reductions
from .runner import runtime, summarize, trial
from .scoring import limitations, score
from .trees import apply, hashes, impact, snapshot


def home():
    folder = Path(os.environ.get("REPROVA_HOME", ".reprova"))
    if folder.is_symlink() or folder.is_junction():
        raise Blocked("Use a regular evidence directory")
    return folder.resolve()


def db():
    root = home()
    root.mkdir(mode=0o700, exist_ok=True, parents=True)
    journal = root / "journal.sqlite"
    if journal.is_symlink() or journal.is_junction():
        raise Blocked("Unexpected journal link")
    conn = sqlite3.connect(journal)
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created TEXT, name TEXT, decision TEXT, seal TEXT, manifest TEXT)"
    )
    return conn


def history(name=None):
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT * FROM runs WHERE ? IS NULL OR name=? ORDER BY created DESC LIMIT 100",
            (name, name),
        )
        return [dict(r) for r in rows]


def stored(run_id):
    if not re.fullmatch(r"rv_[0-9a-f]{16}", run_id):
        raise ValueError("Invalid run ID")
    with closing(db()) as conn:
        row = conn.execute("SELECT manifest FROM runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown run")
    root = home() / run_id
    verify_manifest(root, row["manifest"])
    return root


def purge(run_id, confirm=False):
    """Delete one verified, operator-selected evidence directory."""
    root = stored(run_id)
    if root.is_symlink() or root.resolve() != home() / run_id:
        raise Blocked("Unexpected evidence location")
    files = list(root.iterdir())
    if any(not f.is_file() or f.is_symlink() for f in files):
        raise Blocked("Unexpected bundle member")
    if confirm:
        with closing(db()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT manifest FROM runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise ValueError("Unknown run")
            verify_manifest(root, row["manifest"])
            for f in files:
                f.unlink()
            root.rmdir()
            conn.execute("DELETE FROM runs WHERE id=?", (run_id,))
    return dict(run_id=run_id, deleted=confirm, files=sorted(f.name for f in files))


def verify_manifest(folder, expected=None):
    manifest = folder / "manifest.json"
    if (
        folder.is_symlink()
        or folder.is_junction()
        or manifest.is_symlink()
        or not manifest.is_file()
    ):
        raise Blocked("Expected a regular evidence bundle and manifest")
    with manifest.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise Blocked("Oversized evidence manifest")
    if expected is not None and digest(raw) != expected:
        raise Blocked("Untrusted manifest")
    try:
        doc = parse_json(raw)
    except ValueError as exc:
        raise Blocked("Invalid evidence manifest") from exc
    if (
        not isinstance(doc, dict)
        or doc.get("schema") != "reprova.bundle.v1"
        or not isinstance(doc.get("hashes"), dict)
        or not {"seal.json", "result.json", "runs.json", "report.html"} <= doc["hashes"].keys()
    ):
        raise Blocked("Unsupported evidence format")
    files = {p.name for p in folder.iterdir()} - {"manifest.json"}
    if files != set(doc["hashes"]):
        raise Blocked("Bundle inventory mismatch")
    for name in files:
        p = folder / name
        if p.is_symlink() or not p.is_file():
            raise Blocked(f"Evidence changed: {name}")
        with p.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        if checksum != doc["hashes"][name]:
            raise Blocked(f"Evidence changed: {name}")


def render(result):
    from .evidence import groups

    tpl = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    env = Environment(autoescape=True, undefined=StrictUndefined)
    env.policies["json.dumps_kwargs"] = {"sort_keys": False}
    return env.from_string(tpl).render(r=result, findings=groups(result["rows"]))


def witness(check, status, attempts):
    if not attempts:
        return None
    if status == "PASS":
        if not check.call:
            return "passed"
        return next(
            (
                p["actual"]
                for p in attempts[0][check.id]["phases"]
                if p.get("phase") == "call" and "actual" in p
            ),
            check.expected,
        )
    if status == "FLAKY":
        values = [a[check.id] for a in attempts]
        outcomes = [v["status"] for v in values]
        if len(set(outcomes)) > 1:
            return outcomes
        # Equal verdicts can conceal unstable evidence, including randomized
        # hashes and memory addresses in assertion text. Keep the strict gate.
        phases = [v["phases"] for v in values]
        fields = sorted(
            {key for trial in phases for phase in trial for key in phase} - {"duration"}
        )
        varying = [
            key
            for key in fields
            if len(
                {canonical([(key in phase, phase.get(key)) for phase in trial]) for trial in phases}
            )
            > 1
        ]
        return {
            "outcomes": outcomes,
            "varying_phase_fields": varying,
            "detail": "Compare runs.json for changing assertion text or values.",
        }
    sample = attempts[0][check.id]["phases"]
    failure = next((p for p in sample if p["outcome"] != "passed"), {})
    return failure.get("actual", failure.get("error", status))


def export_test(body, name=GENERATED):
    return "".join(
        difflib.unified_diff(
            [], body.decode().splitlines(True), fromfile="/dev/null", tofile="b/" + name
        )
    ).encode()


def prepare(case, files, local=False):
    case.validate_order()
    if case.proposal:
        if not case.approved:
            raise Blocked(
                "Review the drafted rules, correct them, then set approved to true in the case."
            )
        if digest(canonical(hashes(files))) != case.proposal:
            raise Blocked(
                "Draft source changed. Generate a fresh draft against the original source."
            )
    if set(files) != set(case.files):
        raise Blocked("Snapshot inventory mismatch")
    from .dependencies import check_profile

    backend = runtime(case, local)
    check_profile(case, files, backend)
    generated, nodes = compile_checks(case)
    contract = case.model_dump(exclude_unset=True)
    contract["repo_path"] = "."
    seal = dict(
        protocol="reprova.comparison.v2",
        case=contract,
        source=hashes(files),
        backend=backend,
        nodes=nodes,
        test_hash=digest(generated),
        repeats=3,
        order=["declared", "reverse", "declared"]
        if case.language == "python"
        else ["declared"] * 3,
    )
    return seal, generated


def run(
    case,
    files,
    *,
    local=False,
    patch=None,
    prior=None,
    label=None,
    progress=None,
    required_seal=None,
    followup_of=None,
    review=None,
    replay=False,
):
    run_id = "rv_" + uuid.uuid4().hex[:16]
    started = time.monotonic()
    seal, generated = prepare(case, files, local)
    backend, nodes = seal["backend"], seal["nodes"]
    identity = digest(canonical(seal))
    if required_seal and required_seal != identity:
        raise Blocked("Registered inputs changed")
    if prior and prior["seal"] != identity:
        raise Blocked("Base, environment, contract or test digest mismatch")
    base = dict(files)
    if generated:
        base[case.adapter.generated] = generated

    concurrency = os.environ.get("REPROVA_JOBS", "1")
    if concurrency not in {"1", "2", "3"}:
        raise ValueError("REPROVA_JOBS must be 1, 2 or 3")
    jobs = int(concurrency) if backend["kind"] == "docker" and progress is None else 1

    def repeat(tree, offset):
        def one(index):
            if progress:
                progress(offset + index)
            order = seal["order"][index]
            requested = dict(reversed(nodes.items())) if order == "reverse" else nodes
            return trial(case, tree, requested, backend)

        indices = range(seal["repeats"])
        if jobs == 1:
            return [one(i) for i in indices]
        # Each worker gets its own snapshot and container. Join in trial order,
        # and never open the candidate while a baseline trial is running.
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = [pool.submit(copy_context().run, one, i) for i in indices]
            return [future.result() for future in futures]

    original = repeat(base, 0)
    base_seconds = time.monotonic() - started
    status = summarize(original)
    # No candidate bytes are opened until test construction and base executions finish.
    changes = []
    updated = []
    change_hash = None
    scope = None
    if patch is not None:
        if progress:
            progress(3)
        try:
            raw = patch() if callable(patch) else patch
            change_hash = digest(raw)
            candidate = apply(base, raw, case.source)
            changes = impact(base, candidate)
            updated = repeat(candidate, 3)
            scope = review() if review else None
        except (Blocked, OSError, ValueError, subprocess.SubprocessError) as exc:
            home().mkdir(mode=0o700, parents=True, exist_ok=True)
            with (home() / (run_id + ".blocked.json")).open("xb") as stream:
                stream.write(
                    canonical(
                        dict(
                            run_id=run_id,
                            stage="comparison",
                            seal=identity,
                            patch=change_hash,
                            base=status,
                            attempts=original,
                            error=type(exc).__name__,
                        )
                    )
                )
            raise
    after = summarize(updated) if updated else {}
    reproduction, decision, exit_code, issues = score(case, status, after, original, updated)
    rows = []
    for check in case.checks:
        key = check.id
        rows.append(
            dict(
                id=key,
                rule=check.rule,
                role=check.role,
                node=nodes[key],
                base=status[key],
                candidate=after.get(key),
                finding=issues.get(key),
                input=check.arguments(case.language) if check.call else check.node,
                expected=check.expected if check.call else case.test_framework + " assertion",
                before=witness(check, status[key], original),
                actual=witness(check, after.get(key), updated),
            )
        )
    result = dict(
        schema="reprova.result.v1",
        producer=version("reprova-cli"),
        language=case.language,
        framework=case.test_framework,
        mode="comparison" if updated else "reproduction",
        run_id=run_id,
        case=case.id,
        issue=case.issue,
        created=datetime.now(UTC).isoformat(),
        seal=identity,
        base=case.base_sha,
        backend=backend,
        patch=change_hash,
        label=label,
        reproduction=reproduction,
        decision=decision,
        limitations=limitations(case, rows, scope),
        exit_code=exit_code,
        rows=rows,
        changes=changes,
        reductions=reductions(case, rows) if updated else [],
        attempts=3,
        protocol=seal["protocol"],
        order=seal["order"],
        timing=dict(
            parallel_trials=jobs,
            base_seconds=round(base_seconds, 3),
            comparison_seconds=round(time.monotonic() - started - base_seconds, 3),
        ),
        origin=f"reviewed {case.proposal_kind} proposal" if case.proposal else "supplied contract",
        parent=prior["run_id"] if prior else followup_of,
        followup=bool(followup_of or (prior and prior.get("followup"))),
    )
    if updated:
        result["candidate_files"] = hashes({name: candidate[name] for name in case.files})
    result.update(guidance(result))
    if scope:
        result["review"] = scope
        if scope.get("target_case"):
            result["origin"] = f"target {scope['target']} / {scope['target_case']}"
    if replay:
        for field in ("decision", "reproduction", "rows"):
            if canonical(result[field]) != canonical(prior[field]):
                raise Blocked(
                    f"Replay disagrees with prior evidence ({field}). No new verdict saved."
                )
    # The canonical seal includes the generated test digest. Preserve the input
    # order in storage too so replay and test export reconstruct those exact bytes.
    artifacts = {
        "seal.json": json.dumps(seal, allow_nan=False, separators=(",", ":")).encode(),
        "result.json": json.dumps(result, allow_nan=False, separators=(",", ":")).encode(),
        "runs.json": canonical(dict(base=original, candidate=updated)),
        "report.html": render(result).encode(),
    }
    if generated:
        artifacts[case.adapter.generated] = generated
        artifacts["test.patch"] = export_test(generated, case.adapter.generated)
    manifest = canonical(dict(schema="reprova.bundle.v1", hashes=hashes(artifacts)))
    folder = home() / run_id
    home().mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home()) as staging:
        temp = Path(staging) / run_id
        temp.mkdir(mode=0o700)
        for name, content in artifacts.items():
            (temp / name).write_bytes(content)
        (temp / "manifest.json").write_bytes(manifest)
        verify_manifest(temp, digest(manifest))
        temp.rename(folder)
    with closing(db()) as conn, conn:
        conn.execute(
            "INSERT INTO runs VALUES(?,?,?,?,?,?)",
            (run_id, result["created"], case.id, decision, identity, digest(manifest)),
        )
    return result


def rerun(folder, repo, patch, local, compare=False, label=None, review=None):
    verify_manifest(folder)
    prior = json.loads((folder / "result.json").read_bytes())
    seal = json.loads((folder / "seal.json").read_bytes())
    if digest(canonical(seal)) != prior["seal"]:
        raise Blocked("Test seal mismatch")
    if seal.get("protocol") != "reprova.comparison.v2":
        raise Blocked(
            "Older comparison protocol. Replay with the original Reprova version or start a fresh comparison."
        )
    case = Case.model_validate(seal["case"])
    files = snapshot(case, repo)
    if not compare:
        if prior.get("review"):
            from .review import plan, scoped

            original = prior["review"]
            current = plan(case, repo, original["head"])
            if (
                current["full_diff"] != original["full_diff"]
                or current["paths"] != original["paths"]
            ):
                raise Blocked("Commit scope changed")
            reviewed = scoped(case, repo, files, current)
            if patch is not None and patch != reviewed:
                raise Blocked("Provide the exact original patch, if applicable")
            patch = reviewed
            # Preserve the compared revisions and exclusions. The original
            # author's optional tests are not rerun as part of sealed replay.
            current.update(target=original["target"], pr=original.get("pr"))
            if "target_case" in original:
                current["target_case"] = original["target_case"]

            def review():
                return current

        if (digest(patch) if patch is not None else None) != prior["patch"]:
            raise Blocked("Provide the exact original patch, if applicable")
    elif not patch:
        raise ValueError("Supply a patch")
    return run(
        case,
        files,
        local=local,
        patch=patch,
        prior=prior,
        label=label or prior["label"],
        replay=not compare,
        review=review,
    )
