"""Read only registered files. Apply diffs in a disposable tree with no project hooks."""

import ast
import difflib
import os
import re
import subprocess
import tempfile
from pathlib import Path

from .domain import GENERATED, Blocked, Case, digest, safe


def git(where: Path, *args, data=None):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_CEILING_DIRECTORIES=str(where.resolve().parent),
    )
    proc = subprocess.run(
        ["git", "-c", "core.autocrlf=false", *args],
        input=data,
        cwd=where,
        capture_output=True,
        env=env,
        timeout=45,
    )
    if proc.returncode:
        raise Blocked("Git: " + proc.stderr.decode(errors="replace")[:600].strip())
    return proc.stdout


def snapshot(case: Case, where: Path):
    root = where.resolve(strict=True)
    files = {}
    size = 0
    for name in case.files:
        if name.lower() == GENERATED:
            raise ValueError(f"{GENERATED} is reserved")
        if case.base_sha == "snapshot":
            p = root / name
            if p.resolve(strict=True) != p or not p.is_file() or p.stat().st_size > 2_000_000:
                raise Blocked(f"Invalid file or link: {name}")
            raw = p.read_bytes()
        else:
            entry = git(root, "ls-tree", case.base_sha, "--", name)
            if not entry.startswith((b"100644 blob ", b"100755 blob ")):
                raise Blocked(f"Not a regular tracked file: {name}")
            raw = git(root, "cat-file", "blob", f"{case.base_sha}:{name}")
        size += len(raw)
        if len(raw) > 2_000_000 or size > 32_000_000:
            raise Blocked("Case exceeds the file budget")
        files[name] = raw
    return files


def revision_diff(case: Case, repo: Path, head: str, pr: str | None = None):
    """Read commits already in the operator's checkout. Never fetch or switch branches."""
    base = case.base_sha
    if base == "snapshot" or not re.fullmatch("[0-9a-f]{40}", head) or head == base:
        raise ValueError("Commit review needs a pinned base_sha and distinct full --head SHA")
    repo = repo.resolve()
    if pr:
        import httpx

        match = re.fullmatch(r"([A-Za-z0-9_-]+/[A-Za-z0-9_.-]+)#([1-9][0-9]*)", pr)
        if not match or ".." in pr:
            raise ValueError("Expected --pr owner/repository#number")
        owner_repo, number = match.groups()
        meta = (
            httpx.get(f"https://api.github.com/repos/{owner_repo}/pulls/{number}", timeout=20)
            .raise_for_status()
            .json()
        )
        target = meta["base"]["sha"]
        if meta["head"]["sha"] != head or not re.fullmatch("[0-9a-f]{40}", target):
            raise Blocked("PR has moved. Review the new head first.")
        ancestor = git(repo, "merge-base", "--all", target, head).decode().splitlines()
        if ancestor != [base]:
            raise Blocked("PR merge base differs from the case")
    return git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--no-color",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        base,
        head,
        "--",
    )


def materialize(root: Path, files: dict[str, bytes]):
    for key, data in files.items():
        p = root / safe(key)
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_bytes(data)


def hashes(files):
    return {k: digest(v) for k, v in files.items()}


def apply(files, patch: bytes, allowed: list[str]):
    if len(patch) > 2_000_000 or b"\0" in patch or not patch:
        raise Blocked("Expected a non-empty text patch under 2 MB")
    # Inspect the same parser's path inventory before applying the patch.
    with tempfile.TemporaryDirectory(prefix="reprova-patch-") as tmp:
        d = Path(tmp)
        materialize(d, files)
        stats = git(d, "apply", "--numstat", "-z", "-", data=patch).decode().strip("\0").split("\0")
        paths = [line.split("\t")[-1] for line in stats]
        if not paths or not set(paths) <= set(allowed):
            raise Blocked("Patch must touch registered production paths only")
        git(d, "apply", "--whitespace=nowarn", "-", data=patch)
        actual = {
            p.relative_to(d).as_posix(): p.read_bytes()
            for p in d.rglob("*")
            if p.is_file() and not p.is_symlink()
        }
        changed = {name for name in files if files[name] != actual.get(name)}
        if set(files) != set(actual) or not changed or not changed <= set(allowed):
            raise Blocked("Unsupported add, removal, rename, or non-source edit")
        return actual


def impact(original, updated):
    def defs(blob):
        result = {}

        def walk(scope, prefix):
            for node in scope.body:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = prefix + node.name
                    if isinstance(node, ast.ClassDef):
                        walk(node, name + ".")
                    node.name = "_"
                    result[name] = (ast.dump(node), [node.lineno, node.end_lineno])

        walk(ast.parse(blob), "")
        return result

    result = []
    for path in sorted(original):
        if updated[path] == original[path]:
            continue
        if not path.endswith(".py"):
            before = original[path].splitlines()
            after = updated[path].splitlines()
            matcher = difflib.SequenceMatcher(None, before, after)
            result.append(
                dict(
                    file=path,
                    symbols=[],
                    hunks=[
                        dict(
                            base=[i + 1, j] if i < j else None,
                            candidate=[k + 1, end] if k < end else None,
                        )
                        for op, i, j, k, end in matcher.get_opcodes()
                        if op != "equal"
                    ],
                )
            )
            continue
        try:
            a, b = defs(original[path]), defs(updated[path])
            removed = a.keys() - b.keys()
            added = b.keys() - a.keys()
            modified = {k for k in a.keys() & b.keys() if a[k][0] != b[k][0]}
            names = sorted(removed | added | modified)
            renamed = {
                old: new
                for old in sorted(removed)
                for new in sorted(added)
                if a[old][0] == b[new][0]
                and sum(a[x][0] == a[old][0] for x in removed) == 1
                and sum(b[x][0] == b[new][0] for x in added) == 1
            }
            refs = sorted(
                p for p, v in original.items() if p != path and any(n.encode() in v for n in names)
            )
            result.append(
                dict(
                    file=path,
                    symbols=names,
                    references=refs,
                    possible_renames=renamed,
                    removed=sorted(removed - set(renamed)),
                    added=sorted(added - set(renamed.values())),
                    ranges={
                        k: dict(
                            base=a[k][1] if k in a else None, candidate=b[k][1] if k in b else None
                        )
                        for k in names
                    },
                )
            )
        except SyntaxError:
            result.append(dict(file=path, error="parse error"))
    return result
