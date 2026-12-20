"""Build and retest one combined source patch, plus a separate pytest patch."""

import argparse
import ast
import json
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from codeatlas_cases import CASES, FACTS, PARSER
from codeatlas_patches import candidates
from codeatlas_run import COMMIT, EXTRA, FILES, build

from reprova import engine
from reprova.demo import diff
from reprova.domain import Case
from reprova.trees import apply, git, materialize


def combined(repo, out):
    def formatted(path, body):
        result = subprocess.run(
            [
                "ruff",
                "format",
                "--isolated",
                "--line-length",
                "100",
                "--target-version",
                "py310",
                "--stdin-filename",
                path,
                "-",
            ],
            input=body,
            capture_output=True,
            check=True,
        )
        if ast.dump(ast.parse(body)) != ast.dump(ast.parse(result.stdout)):
            raise ValueError("Formatting changed Python behavior")
        return result.stdout

    files = {p: git(repo, "cat-file", "blob", COMMIT + ":" + p) for p in FILES}
    current = files.copy()
    tests = ""
    checks = []
    for scenario in CASES:
        case, tree = build(scenario, files)
        extra = tree[EXTRA].decode()
        if not tests:
            tests = extra.split("def test_")[0]
            checks.extend(case.checks[3:])
        tests += extra[extra.index("def test_") :].replace("def test_", f"def test_{scenario.key}_")
        for check in case.checks[:3]:
            check.id = scenario.key + "_" + check.id
            check.node = "tests/unit/" + EXTRA + "::test_" + check.id
            if check.role == "primary" and checks[8:]:
                check.role = "companion"
            checks.append(check)
        source = current[scenario.path].decode()
        patch = candidates(scenario, source)["reference"]
        current = apply(current, patch, [scenario.path])
    test_path = "tests/unit/" + EXTRA
    tests = formatted(test_path, tests.encode()).decode()
    for path in (PARSER, FACTS):
        current[path] = formatted(path, current[path])
    files[test_path] = tests.encode()
    patch = b"".join(diff(p, files[p].decode(), current[p].decode()) for p in (PARSER, FACTS))
    test_patch = diff(test_path, "", tests).replace(
        ("--- a/" + test_path).encode(), b"--- /dev/null"
    )
    case = Case(
        id="atlas-combined",
        issue="Seven CodeAtlas parser cases with eight original tests | " + COMMIT,
        source=[PARSER, FACTS],
        files=FILES + [test_path],
        checks=checks,
    )
    out.mkdir(parents=True, exist_ok=False)
    materialize(out, files)
    (out / "case.json").write_text(
        case.model_dump_json(indent=2, exclude_unset=True), encoding="utf8"
    )
    (out / "parser.diff").write_bytes(patch)
    (out / "parser-tests.diff").write_bytes(test_patch)
    result = engine.run(case, files, patch=patch, label="All seven reference changes")
    if (
        result["decision"] != "VERIFIED_FOR_SCOPE"
        or len(result["rows"]) != 29
        or sum(x["base"] == "FAIL" for x in result["rows"]) != 14
    ):
        raise ValueError([(x["id"], x["base"], x["candidate"]) for x in result["rows"]])
    replay = engine.rerun(engine.stored(result["run_id"]), out, patch, False)
    with ZipFile(out / "codeatlas-proposals.zip", "x", ZIP_DEFLATED) as bundle:
        for name in ("parser.diff", "parser-tests.diff"):
            bundle.write(out / name, name)
        bundle.writestr("report.html", engine.render(result))
        bundle.writestr(
            "README.md",
            f"""# CodeAtlas parser proposals

Base commit {COMMIT} in priy-anshugupta/CodeAtlas. These are local review candidates.
Inspect both diffs before applying them to a clean checkout. The commands below check
applicability and run the focused tests after application.

~~~sh
git apply --check parser.diff parser-tests.diff
git apply parser.diff parser-tests.diff
python -m pytest tests/unit/test_python_parser.py tests/unit/test_reprova_parser.py
~~~

The source diff changes only python_ast.py and python_facts.py. The separate test diff adds
21 examples across seven behaviors. The report covers the registered parser subset.
""",
        )
    print(
        json.dumps(
            dict(run_id=result["run_id"], decision=result["decision"], replay=replay["run_id"])
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("out", type=Path)
    opts = parser.parse_args()
    combined(opts.repo, opts.out)
