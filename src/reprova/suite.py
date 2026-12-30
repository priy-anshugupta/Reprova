"""Bounded, explicit multi-language comparisons using the ordinary sealed engine."""

import subprocess
from pathlib import Path
from typing import Literal

from pydantic import Field

from . import engine
from .domain import Blocked, Case, Strict, compile_checks, digest, parse_json, safe
from .trees import snapshot


class Entry(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,59}$")
    case: str
    patch: str


class Suite(Strict):
    format: Literal["reprova.suite.v1"]
    entries: list[Entry] = Field(min_length=1, max_length=32)


def _read(root, name, limit):
    path = root / safe(name)
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"Expected a regular file inside the suite: {name}")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError(f"Empty or oversized suite input: {name}")
    return raw


def run(path: Path, plan: bool):
    root = path.parent.resolve(strict=True)
    spec = Suite.model_validate(parse_json(_read(root, path.name, 128000)))
    if len({e.id for e in spec.entries}) != len(spec.entries):
        raise ValueError("Duplicate suite entry ID")
    jobs = []
    for e in spec.entries:
        raw = _read(root, e.case, 512000)
        case = Case.decode(raw, toml=e.case.endswith(".toml"))
        case.validate_order()
        compile_checks(case)
        if case.proposal and not case.approved:
            raise Blocked(f"Review and approve the case for {e.id} before running it.")
        folder = (root / e.case).parent
        if case.repo_path != ".":
            folder /= safe(case.repo_path)
        if folder.resolve() != folder or not folder.is_dir():
            raise ValueError(f"Invalid repository path for {e.id}")
        patch = _read(root, e.patch, 2_000_000)
        if b"\0" in patch:
            raise ValueError(f"Expected a text patch for {e.id}")
        row = dict(
            id=e.id,
            language=case.language,
            framework=case.test_framework,
            runner=case.runner_image,
            checks=len(case.checks),
            case_sha256=digest(raw),
            patch_sha256=digest(patch),
        )
        jobs.append((row, case, folder, patch))

    if not plan:
        for row, case, folder, patch in jobs:
            try:
                result = engine.run(case, snapshot(case, folder), patch=patch, label=row["id"])
            except (Blocked, ValueError, OSError, subprocess.SubprocessError) as exc:
                row.update(
                    decision="BLOCKED",
                    exit_code=3,
                    reason_code=type(exc).__name__,
                    next_action="Run this case individually for local diagnostics.",
                )
                continue
            row.update(
                run_id=result["run_id"],
                seal=result["seal"],
                decision=result["decision"],
                exit_code=result["exit_code"],
                reason_code=result["reason_code"],
                findings={r["id"]: r["finding"] for r in result["rows"] if r["finding"]},
            )
    rows = [job[0] for job in jobs]
    code = max(row.get("exit_code", 0) for row in rows)
    return dict(
        schema="reprova.suite-result.v1",
        mode="plan" if plan else "suite",
        exit_code=code,
        entries=rows,
    )
