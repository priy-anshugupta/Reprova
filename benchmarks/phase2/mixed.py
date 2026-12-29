"""Audit the complete pinned diffs. Optionally exercise the semver fixture in Docker."""

import argparse
import json
from collections import Counter
from types import SimpleNamespace

from replay import LOCK, ROOT, prepare

from reprova import review
from reprova.adapters import ADAPTERS
from reprova.trees import git


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--docker", action="store_true", help="Also run the reviewed python-484 example."
    )
    args = parser.parse_args()
    records = json.loads(LOCK.read_bytes())
    seen = set()
    counts = Counter()
    manual = []
    for key, row in records.items():
        pair = (row["repo"], row["base"], row["fix"], tuple(row["paths"]))
        if pair in seen:
            continue
        seen.add(pair)
        repo = ROOT / row["repo"].replace("/", "-")
        language = key.split("-")[0]
        scope = SimpleNamespace(
            base_sha=row["base"], language=language, source=row["paths"], adapter=ADAPTERS[language]
        )
        plan = review.plan(scope, repo, row["fix"])
        roles = {p["role"] for p in plan["paths"]}
        if not plan["ready"]:
            manual.append(key)
            continue
        base = {p: git(repo, "cat-file", "blob", row["base"] + ":" + p) for p in scope.source}
        review.scoped(scope, repo, base, plan)
        counts["tests_plus_docs" if "documentation" in roles else "tests"] += 1
    print(json.dumps(dict(commits=len(seen), scoped_matches=counts, manual=manual)))
    if args.docker:
        case, files, _, metadata = prepare("python-484")
        case.base_sha = metadata["base"]
        # This historical case adds an independent test from cases.py.
        # It is deliberately separate from the test file introduced by the patch.
        result = review.run(
            case,
            ROOT / "python-semver-python-semver",
            metadata["fix"],
            files=files,
            author=[
                "tests/test_issue484.py::test_issue_484_rc3_to_rc4",
                "tests/test_issue484.py::test_issue_484_dot_style_unchanged",
            ],
        )
        print(
            json.dumps(
                dict(run=result["run_id"], decision=result["decision"], scope=result["review"])
            )
        )
        if result["decision"] != "VERIFIED_FOR_SCOPE" or [
            row["outcome"] for row in result["review"].get("author", [])
        ] != ["ASSERTION_NOW_PASSES", "PASSES_BOTH"]:
            raise RuntimeError("Unexpected independent or author-test results")


if __name__ == "__main__":
    main()
