"""Small preview API for approved cases. Docker only. Setup stays explicit."""

from pathlib import Path
from typing import Any

from . import engine
from .domain import Blocked, Case
from .trees import snapshot

__all__ = ["Blocked", "reproduce", "verify"]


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
    return engine.run(contract, files, patch=path.read_bytes, label=path.name)
