"""Run the unmodified upstream pytest nodes from PR #393 against both production trees."""

import json

from pilot import PINS, ROOT, folder

from reprova.domain import Case, Check
from reprova.runner import runtime, trial
from reprova.trees import git


def confirm():
    pin = PINS["393"]
    repo = folder(393)
    path = "tests/test_lexer.py"
    names = ["quoted_identifier", "raw_string_literal", "backtick_literal"]
    nodes = {n: f"{path}::TestRegexLexer::test_position_of_{n}_not_at_start" for n in names}
    tests = {
        f: git(repo, "cat-file", "blob", pin["head"] + ":" + f) for f in ("tests/__init__.py", path)
    }
    result = {}
    for revision in ("base", "head"):
        sha = pin[revision]
        names = (
            git(repo, "ls-tree", "-r", "--name-only", sha, "--", "jmespath").decode().splitlines()
        )
        files = {
            name: git(repo, "cat-file", "blob", sha + ":" + name)
            for name in names
            if name.endswith(".py")
        }
        files.update(tests)
        # Use raw worker phases here. unittest assertion frames can point into the stdlib.
        checks = [
            Check(
                id=k,
                role="control" if i == 0 else "preserve",
                node=node,
                rule="Original upstream assertion",
                failure="!=",
            )
            for i, (k, node) in enumerate(nodes.items())
        ]
        case = Case(
            id="upstream_lexer",
            files=sorted(files),
            source=["jmespath/lexer.py"],
            checks=checks,
            issue=pin["title"],
            timeout=100,
        )
        backend = runtime(case, False)
        runs = []
        for _ in range(3):
            rows = trial(case, files, nodes, backend)
            one = {}
            for key, row in rows.items():
                start, call, end = row["phases"]
                if (
                    start["outcome"] != "passed"
                    or end["outcome"] != "passed"
                    or call.get("exception") != "AssertionError"
                ):
                    raise ValueError(row)
                one[key] = dict(exception=call["exception"], message=call["error"])
            runs.append(one)
        if runs[0] != runs[1] or runs[0] != runs[2]:
            raise ValueError("Unstable failure")
        result[revision] = dict(
            sha=sha, image=backend["image"], repeats=len(runs), failures=runs[0]
        )
        print(revision, runs[0]["quoted_identifier"]["message"][:280], flush=True)
    (ROOT / "upstream.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    confirm()
