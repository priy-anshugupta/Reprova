"""Read only registered files. Apply diffs in a disposable tree with no project hooks."""

import ast
import difflib
import os
import re
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

from .domain import GENERATED, Blocked, Case, digest, safe


def git(where: Path, *args, data=None):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_CEILING_DIRECTORIES=str(where.resolve().parent),
    )
    proc = subprocess.run(
        ["git", "-c", "core.autocrlf=false", *args],
        input=data,
        cwd=where,
        capture_output=True,
        env=env,
        # A first checkout of an unrelated public PR can require full history.
        timeout=240 if args and args[0] == "fetch" else 45,
    )
    if proc.returncode:
        raise Blocked("Git: " + proc.stderr.decode(errors="replace")[:600].strip())
    return proc.stdout


FILE_LIMIT = 2_000_000
TREE_LIMIT = 32_000_000


def read_patch(path: Path) -> bytes:
    """Bound disk reads before loading a patch into the comparison engine."""
    if not path.is_file():
        raise Blocked("Expected a regular patch file")
    with path.open("rb") as stream:
        raw = stream.read(FILE_LIMIT + 1)
    if not raw or len(raw) > FILE_LIMIT or b"\0" in raw:
        raise Blocked("Expected a non-empty text patch under 2 MB")
    return raw


def _path_batches(names):
    # Keep even Windows command lines below the OS limit.
    batch = []
    used = 0
    for name in names:
        cost = len(name.encode()) + 1
        if cost > 16000:
            raise Blocked("Tracked path exceeds the argument budget")
        if used + cost > 16000:
            yield batch
            used, batch = 0, []
        used += cost
        batch.append(name)
    if batch:
        yield batch


def _tracked_files(root, revision, names, file_limit, tree_limit):
    """Validate the complete mode and size inventory before reading any file contents."""
    inventory = {}
    total = 0
    for batch in _path_batches(names):
        records = git(root, "ls-tree", "-lz", revision, "--", *batch)
        for entry in records.split(b"\0"):
            if not entry:
                continue
            meta, path = entry.split(b"\t", 1)
            mode, kind, oid, length = meta.split()
            name = path.decode()
            if mode not in (b"100644", b"100755") or kind != b"blob":
                raise Blocked(f"Not a regular tracked file: {name}")
            size = int(length)
            total += size
            if size > file_limit or total > tree_limit:
                raise Blocked("Case exceeds the file budget")
            inventory[name] = oid, size
    if set(inventory) != set(names):
        missing = sorted(set(names) - set(inventory))
        raise Blocked("Tracked inventory mismatch. Missing: " + ", ".join(missing[:5]))
    request = b"".join(inventory[name][0] + b"\n" for name in names)
    stream = BytesIO(git(root, "cat-file", "--batch", data=request))
    files = {}
    for name in names:
        oid, size = inventory[name]
        if stream.readline().split() != [oid, b"blob", str(size).encode()]:
            raise Blocked(f"Unexpected Git object for {name}")
        raw = stream.read(size)
        if len(raw) != size or stream.read(1) != b"\n":
            raise Blocked(f"Incomplete Git object for {name}")
        files[name] = raw
    if stream.read(1):
        raise Blocked("Unexpected trailing Git data")
    return files


def read_files(where, revision, names, *, file_limit=FILE_LIMIT, tree_limit=TREE_LIMIT):
    root = where.resolve(strict=True)
    if not names or len(set(names)) != len(names):
        raise ValueError("Expected a nonempty, unique list of source paths")
    if any(safe(name).lower() == GENERATED for name in names):
        raise ValueError(f"{GENERATED} is reserved")
    if revision != "snapshot":
        if not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError("Use a full commit ID for tracked files")
        return _tracked_files(root, revision, names, file_limit, tree_limit)
    files = {}
    remaining = tree_limit
    for name in names:
        p = root / name
        if p.resolve(strict=True) != p or not p.is_file():
            raise Blocked(f"Invalid file or link: {name}")
        limit = min(remaining, file_limit)
        with p.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise Blocked("Case exceeds the file budget")
        files[name] = raw
        remaining -= len(raw)
    return files


def snapshot(case: Case, where: Path):
    return read_files(where, case.base_sha, case.files)


def revision_diff(case: Case, repo: Path, head: str):
    """Read commits already in the operator's checkout. Never fetch or switch branches."""
    base = case.base_sha
    if base == "snapshot" or not re.fullmatch("[0-9a-f]{40}", head) or head == base:
        raise ValueError("Commit review needs a pinned base_sha and distinct full --head SHA")
    repo = repo.resolve()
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
    if len(patch) > FILE_LIMIT or b"\0" in patch or not patch:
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
        actual = {}
        total = 0
        for path in d.rglob("*"):
            if path.is_symlink() or path.is_junction():
                raise Blocked("Unsupported link in patched files")
            if path.is_dir():
                continue
            name = path.relative_to(d).as_posix()
            if not path.is_file() or name not in files:
                raise Blocked("Unsupported add, removal, rename, or non-source edit")
            size = path.stat().st_size
            total += size
            if size > FILE_LIMIT or total > TREE_LIMIT:
                raise Blocked("Patched case exceeds the file budget")
            actual[name] = path.read_bytes()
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
