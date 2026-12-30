"""Changed Python lines by revision. Never use diff text to choose test inputs."""

import re

from .domain import Blocked
from .trees import git

HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def changed_lines(repo, base, head, paths, insertions=None):
    """Match Git's zero-context hunk coordinates, including additions and deletions."""
    if not paths:
        return {}, {}
    # Avoid materializing unrelated assets and generated diffs. Use literal Git paths.
    selected = [":(literal)" + p for p in paths]
    if sum(len(p.encode()) + 1 for p in selected) > 14000:
        selected = []
    raw = git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--no-renames",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "--unified=0",
        "--inter-hunk-context=0",
        base,
        head,
        "--",
        *selected,
    )
    return coordinates(raw, paths, insertions)


def coordinates(raw, paths, insertions=None):
    scope = {p.encode("utf8"): p for p in paths}
    targets = ({}, {})
    names = [None, None]
    in_hunk = False
    count = 0
    for line in raw.split(b"\n"):
        if line.startswith(b"diff --git "):
            names = [None, None]
            in_hunk = False
        elif not in_hunk and line.startswith(b"--- a/"):
            names[0] = scope.get(line[6:].split(b"\t")[0])
        elif not in_hunk and line.startswith(b"+++ b/"):
            names[1] = scope.get(line[6:].split(b"\t")[0])
        elif match := HUNK.match(line):
            in_hunk = True
            for i, name in enumerate(names):
                if not name:
                    continue
                start = int(match[1 + 2 * i])
                length = int(match[2 + 2 * i] or b"1")
                count += length
                if count > 100000:
                    raise Blocked("Too many changed lines for an automatic screen")
                if length:
                    targets[i].setdefault(name, []).extend(range(start, start + length))
                elif i == 0 and insertions is not None and start:
                    # The preceding base line can locate a function. It never counts as a hit.
                    insertions.setdefault(name, []).append(start)
    return targets


def validate_hits(hits, targets):
    if not isinstance(hits, dict):
        raise Blocked("Missing per-test trace")
    for name, lines in hits.items():
        if (
            name not in targets
            or not isinstance(lines, list)
            or not lines
            or not all(type(n) is int for n in lines)
            or lines != sorted(set(lines))
            or not set(lines) <= set(targets[name])
        ):
            raise Blocked("Trace outside the requested changed lines")
    return hits


def summary(rows, targets):
    result = {}
    for side, scope in zip(("base", "head"), targets, strict=True):
        seen = {}
        for row in rows:
            if row["finding"] == "INCONCLUSIVE":
                continue
            for path, lines in row["hits"][side].items():
                seen.setdefault(path, set()).update(lines)
        result[side] = dict(
            changed=sum(map(len, scope.values())),
            hit=sum(map(len, seen.values())),
            untouched={
                p: sorted(set(lines) - seen.get(p, set()))
                for p, lines in scope.items()
                if set(lines) - seen.get(p, set())
            },
        )
    return result
