"""Supported Reprova 1.x API for reviewed cases. Docker setup stays explicit."""

from pathlib import Path
from typing import Any

from . import engine
from .domain import Blocked, Case
from .trees import read_patch, snapshot

__all__ = ["Blocked", "inspect_run", "replay", "reproduce", "validate", "verify", "verify_suite"]


def validate(case: str | Path = "reprova.json") -> dict[str, Any]:
    """Validate case syntax, input fidelity and test generation without running project code."""
    from .domain import compile_checks

    obj = Case.load(Path(case))
    obj.validate_order()
    compile_checks(obj)
    return dict(
        schema="reprova.validation.v1",
        mode="validation",
        exit_code=0,
        case=obj.id,
        language=obj.language,
        framework=obj.test_framework,
        checks=[check.id for check in obj.checks],
        runner=obj.runner_image,
        approval_required=bool(obj.proposal and not obj.approved),
    )


def _inputs(path: str | Path, repo: str | Path | None):
    path = Path(path)
    case = Case.load(path)
    root = Path(repo) if repo is not None else path.parent / case.repo_path
    return case, snapshot(case, root)


def reproduce(
    case: str | Path = "reprova.json", *, repo: str | Path | None = None
) -> dict[str, Any]:
    """Return a sealed base result. No automatic downloads or interactive prompts."""
    contract, files = _inputs(case, repo)
    if contract.preservation:
        raise ValueError("Reproduction needs a primary symptom")
    return engine.run(contract, files)


def verify(
    patch: str | Path, *, case: str | Path = "reprova.json", repo: str | Path | None = None
) -> dict[str, Any]:
    """Compare one source-only patch. Inspect decision and exit_code in the result."""
    contract, files = _inputs(case, repo)
    path = Path(patch)
    return engine.run(contract, files, patch=lambda: read_patch(path), label=path.name)


def inspect_run(run_id: str) -> dict[str, Any]:
    """Load a local result after checking its journal, manifest and comparison seal."""
    from .evidence import load

    return load(run_id)[1]


def replay(
    bundle: str | Path, *, repo: str | Path, manifest: str, patch: str | Path | None = None
) -> dict[str, Any]:
    """Replay a trusted export in Docker and return the matching original decision."""
    folder = Path(bundle)
    if not manifest:
        raise ValueError("Supply the trusted manifest digest from export")
    engine.verify_manifest(folder, manifest)
    return engine.rerun(folder, Path(repo), read_patch(Path(patch)) if patch else None, False)


def verify_suite(path: str | Path, *, plan: bool = False) -> dict[str, Any]:
    """Validate a local suite or compare all its entries with installed Docker images."""
    from .suite import run

    return run(Path(path), plan)
