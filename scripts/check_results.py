"""Reconcile local pytest reports with the exact node IDs collected for a release."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path


def collect_ids(path):
    lines = path.read_text(encoding="utf8").splitlines()
    ids = [line for line in lines if line.startswith("tests/") and "::" in line]
    counts = [int(m[1]) for line in lines if (m := re.match(r"^(\d+) tests? collected\b", line))]
    if not ids or counts != [len(ids)] or len(ids) != len(set(ids)):
        raise ValueError("Use a full pytest --collect-only -q run with unique node IDs")
    return set(ids)


def observations(path):
    if path.suffix == ".xml":
        for case in ET.parse(path).iter("testcase"):
            module = case.attrib["classname"].replace(".", "/")
            node = module + ".py::" + case.attrib["name"]
            status = "PASSED"
            for child in case:
                if child.tag in {"error", "failure"}:
                    status = "FAILED"
                    break
                if child.tag == "skipped":
                    status = "SKIPPED"
            yield node, status
    elif path.suffix == ".log":
        # Only completed lines count when resuming a stopped verbose pytest run.
        for line in path.read_text(encoding="utf8").splitlines():
            match = re.fullmatch(
                r"(tests/.+?::.+?) (PASSED|FAILED|SKIPPED|ERROR)(?:\s+\[ *\d+%\])?\s*", line
            )
            if match:
                yield match[1], match[2]
    else:
        raise ValueError(f"Expected JUnit .xml or pytest -vv .log for {path}")


def summarize(collection, reports):
    cases = {node: [] for node in sorted(collect_ids(collection))}
    for path in reports:
        count = 0
        for node, status in observations(path):
            if node not in cases:
                raise ValueError(f"Unexpected test in {path.name} for {node}")
            cases[node].append({"report": path.name, "status": status})
            count += 1
        if not count:
            raise ValueError(f"No observations in {path.name}")
    failed, missing, skipped = [], [], []
    for node, records in cases.items():
        states = {r["status"] for r in records}
        if states & {"FAILED", "ERROR"}:
            failed.append(node)
        elif not records:
            missing.append(node)
        elif "PASSED" not in states:
            skipped.append(node)
    return {
        "collected": len(cases),
        "passed": len(cases) - len(failed) - len(missing) - len(skipped),
        "failed": failed,
        "missing": missing,
        "skipped_only": skipped,
        "cases": cases,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collection", type=Path)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    summary = summarize(args.collection, args.reports)
    print(json.dumps(summary, indent=2))
    raise SystemExit(int(summary["passed"] != summary["collected"]))
