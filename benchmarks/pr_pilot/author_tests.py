"""Measure whether the PR's own changed Python tests catch each local partial fix."""

import argparse
import ast
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pilot import PINS, ROOT, folder, patch, prepare

from reprova.domain import canonical, digest
from reprova.runner import WORKER, execute, runtime
from reprova.trees import apply, git, materialize


def changed_tests(n, path, source):
    """Include the entire function if even one parameter or decorator changed."""
    pin = PINS[str(n)]
    diff = git(folder(n), "diff", "--unified=0", pin["base"], pin["head"], "--", path)
    hunks = re.findall(rb"^@@ -[\d,]+ \+(\d+)(?:,(\d+))? @@", diff, re.M)
    additions = {i for a, size in hunks for i in range(int(a), int(a) + int(size or 1))}
    nodes = []
    for item in ast.parse(source).body:
        is_class = isinstance(item, ast.ClassDef)
        for func in item.body if is_class else [item]:
            if not isinstance(func, ast.FunctionDef) or not func.name.startswith("test_"):
                continue
            start = min(d.lineno for d in [func, *func.decorator_list])
            if any(start <= i <= func.end_lineno for i in additions):
                prefix = item.name + "::" if is_class else ""
                nodes.append(f"{path}::{prefix}{func.name}")
    if not nodes:
        raise ValueError(f"No changed test functions for #{n}")
    return nodes


def run(files, backend, request):
    # Parameterized tests produce many node IDs, so inspect all worker events directly.
    with tempfile.TemporaryDirectory(prefix="rv-author-") as d:
        root = Path(d)
        root.chmod(0o755)
        materialize(root, files)
        (root / "worker.py").write_bytes(WORKER.read_bytes())
        (root / "request.json").write_bytes(canonical(request))
        result = execute(root, backend, 90)
    if result["errors"] or result["exit"] not in (0, 1):
        raise ValueError(str(result["errors"])[:600])
    events = {}
    for event in result["events"]:
        events.setdefault(event["node"], []).append(event)
    if {k.split("[")[0] for k in events} != set(request["nodes"]):
        raise ValueError("Different test inventory")
    failures = {}
    for node, phases in events.items():
        setup, call, teardown = phases
        if [setup["outcome"], teardown["outcome"]] != ["passed", "passed"]:
            raise ValueError("Test setup or teardown failed")
        if call["outcome"] == "failed":
            failures[node] = call["exception"]
        elif call["outcome"] != "passed":
            raise ValueError("Unexpected test outcome")
    if bool(failures) != bool(result["exit"]):
        raise ValueError("Inconsistent pytest exit")
    return dict(total=len(events), inventory=digest(canonical(sorted(events))), failures=failures)


def evaluate(n):
    pin = PINS[str(n)]
    case, files = prepare(n)
    repo = folder(n)
    tests = (
        git(repo, "ls-tree", "-r", "--name-only", pin["head"], "--", "tests").decode().splitlines()
    )
    changed = (
        git(repo, "diff", "--name-only", pin["base"], pin["head"], "--", "tests")
        .decode()
        .splitlines()
    )
    (path,) = changed
    test_files = {
        k: git(repo, "cat-file", "blob", pin["head"] + ":" + k)
        for k in [path, "tests/__init__.py"]
        if k in tests
    }
    nodes = changed_tests(n, path, test_files[path])
    module = case.source[0].removeprefix("src/")[:-3].replace("/", ".")
    request = dict(nodes=nodes, import_root=case.import_root, modules=[module])
    backend = runtime(case, False)
    row = dict(
        head=pin["head"], tests=digest(test_files[path]), nodes=nodes, repeats=3, backend=backend
    )
    for mode in ("original", "weak"):
        raw = patch(n, case, files, mode == "weak")
        tree = apply(files, raw, case.source)
        tree.pop("pilot_api.py")
        tree.update(test_files)
        runs = [run(tree, backend, request) for _ in range(row["repeats"])]
        if not all(r == runs[0] for r in runs):
            raise ValueError("Unstable author tests")
        row[mode] = dict(patch=digest(raw), **runs[0])
    if row["original"]["inventory"] != row["weak"]["inventory"]:
        raise ValueError("Test nodes changed between runs")
    (ROOT / f"author-{n}.json").write_bytes(canonical(row))
    print(
        n,
        nodes,
        row["original"]["total"],
        "failures",
        len(row["original"]["failures"]),
        len(row["weak"]["failures"]),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("numbers", nargs="*", type=int)
    args = parser.parse_args()
    numbers = args.numbers or [int(n) for n in PINS if n != "393"]

    def task(n):
        try:
            evaluate(n)
        except Exception as exc:
            print(n, type(exc).__name__, str(exc)[:650], flush=True)
            return False
        return True

    with ThreadPoolExecutor(max_workers=3) as pool:
        if not all(list(pool.map(task, numbers))):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
