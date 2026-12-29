"""Compare tracked local edits without staging, stashing or switching branches."""

from . import engine
from .bootstrap import auto_setup
from .domain import Blocked, Case, digest
from .review import resolve_commit
from .trees import git, snapshot


def verify_edits(path, repo=None):
    case = Case.load(path)
    root = repo or path.parent / case.repo_path
    if case.preservation or case.base_sha != "snapshot":
        raise ValueError("Use explicit --case and --patch for preservation or pinned cases.")
    if git(root, "rev-parse", "--show-prefix").strip():
        raise ValueError("Run at the Git repository root.")
    case.base_sha = resolve_commit(root, "HEAD")
    files = snapshot(case, root)
    auto_setup(case)
    identity = None

    def diff():
        return git(
            root,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-color",
            "--no-renames",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            case.base_sha,
            "--",
        )

    def read_change():
        nonlocal identity
        raw = diff()
        if not raw:
            raise Blocked(
                "No tracked edits against HEAD. Use review --base main for committed changes."
            )
        identity = digest(raw)
        return raw

    def finish():
        if resolve_commit(root, "HEAD") != case.base_sha or digest(diff()) != identity:
            raise Blocked("HEAD or the tracked edits changed during verification. Run again.")

    return engine.run(
        case, files, patch=read_change, review=finish, label="Tracked edits against HEAD"
    )
