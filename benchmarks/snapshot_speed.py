"""Measure only Git snapshot loading on pinned real files. Never execute their code."""

import argparse
import json
import time
from pathlib import Path
from unittest.mock import patch

from reprova import trees
from reprova.domain import canonical, digest

ROOT = Path(".reprova/field")
REPO = ROOT / "haystack.git"
URL = "https://github.com/deepset-ai/haystack.git"
REV = "30ba18c590a18dcb4f004eaa72c2d6c9626c982c"


def per_file(names):
    """Reproduce the tracked branch of snapshot() at Reprova 5582d18."""
    files = {}
    total = 0
    for name in names:
        entry = trees.git(REPO, "ls-tree", REV, "--", name)
        if not entry.startswith((b"100644 blob ", b"100755 blob ")):
            raise ValueError(name)
        data = trees.git(REPO, "cat-file", "blob", f"{REV}:{name}")
        total += len(data)
        if len(data) > trees.FILE_LIMIT or total > trees.TREE_LIMIT:
            raise ValueError("Case exceeds the file budget")
        files[name] = data
    return files


def benchmark():
    inventory = trees.git(REPO, "ls-tree", "-r", "--name-only", REV, "--", "haystack", "test")
    names = [line for line in inventory.decode().splitlines() if line.endswith(".py")]
    if not names:
        raise ValueError("Missing Python files")
    reference = trees.read_files(REPO, REV, names)
    identity = digest(canonical([(k, digest(v)) for k, v in reference.items()]))
    results = []
    for method in ("batch", "per_file", "batch"):
        with patch.object(trees, "git", wraps=trees.git) as calls:
            start = time.monotonic()
            data = per_file(names) if method == "per_file" else trees.read_files(REPO, REV, names)
            seconds = round(time.monotonic() - start, 3)
        if data != reference or list(data) != names:
            raise ValueError("Snapshots differ")
        results.append(dict(method=method, seconds=seconds, git_calls=calls.call_count))
        print(results[-1], flush=True)
    report = dict(
        revision=REV,
        files=len(names),
        bytes=sum(map(len, reference.values())),
        identity=identity,
        runs=results,
    )
    (ROOT / "snapshot.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        REPO.mkdir(parents=True, exist_ok=True)
        if not (REPO / "HEAD").exists():
            trees.git(REPO, "init", "--bare")
        trees.git(REPO, "fetch", "--depth=1", "--no-tags", URL, REV)
    benchmark()
