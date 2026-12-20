"""Measure file retrieval separately from the behavior verdicts."""

import argparse
import json
import time
from pathlib import Path

from codeatlas_cases import CASES
from codeatlas_run import COMMIT, FILES

from reprova.draft import context
from reprova.trees import git, hashes


def measure(repo):
    sources = {
        name: git(repo, "cat-file", "blob", COMMIT + ":" + name)
        for name in FILES
        if name.startswith("codeatlas/")
    }
    rows = []
    for case in CASES:
        for strategy in ("lexical", "atlas", "hybrid"):
            start = time.monotonic()
            row = dict(case=case.key, strategy=strategy, expected_file=case.path, rank=None)
            try:
                result = context(sources, case.title, strategy)
                files = list(dict.fromkeys(s["path"] for s in result["snippets"]))
                if not set(files) <= sources.keys() or result["used"] != strategy:
                    raise ValueError("Unexpected retrieval")
                row.update(
                    files=files,
                    rank=files.index(case.path) + 1 if case.path in files else None,
                    status=result["status"],
                    unresolved=result["unresolved"],
                    characters=result["characters"],
                    attempts=result["atlas_attempts"],
                    atlas=result["atlas"],
                )
            except Exception as exc:
                row["blocked"] = type(exc).__name__
            row["seconds"] = round(time.monotonic() - start, 2)
            rows.append(row)
            print(case.key, strategy, row["rank"], row.get("blocked", ""), flush=True)
    return dict(commit=COMMIT, sources=hashes(sources), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(measure(args.repo), stream, indent=2)
