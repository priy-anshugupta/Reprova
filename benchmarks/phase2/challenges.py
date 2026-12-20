"""Paired challenge runs. These mutations are ours, not upstream fixes."""

import difflib
import json
import sys
import traceback

from replay import CASES, ROOT, prepare, testfile

from reprova import engine
from reprova.domain import Case
from reprova.trees import apply

EDITS = {
    "javascript-606": (
        "s.diff('1.0.0','2.0.0')==='major'",
        "return prefix + 'major'",
        "return prefix + 'minor'",
    ),
    "python-426": (
        "V(1,2,3).replace(patch=5)==V(1,2,5)",
        "version.update(parts)",
        "version.update(parts)\n        if 'patch' in parts: return self",
    ),
    "go-406": (
        'd("-1.29").Truncate(1).String()=="-1.2"',
        "func (d Decimal) Truncate(precision int32) Decimal {",
        "func (d Decimal) Truncate(precision int32) Decimal {\n\tif d.Sign() < 0 { return d }",
    ),
    "java-1082": (
        'new JSONPointer("/a b").toURIFragment().equals("#/a+b")',
        "URLEncoder.encode(escape(token), ENCODING)",
        'URLEncoder.encode(token.replace("~","~0").replace(" ",""), ENCODING)',
    ),
    "typescript-3623": (
        "op(4,{start:2,end:6})",
        "return time >= startTime",
        "return time >= 1000 && time >= startTime",
    ),
}


def pair(key):
    case, files, patch, _ = prepare(key)
    expr, old, new = EDITS[key]
    checks = list(CASES[key][-1])
    if key == "python-426":
        # Returning the original subclass unchanged preserves type but drops edits.
        checks[1] += " and Sub(2,3,4).replace(patch=5).patch==5"
    test, body, rows = testfile(case.language, (*checks, expr))
    files[test] = body
    case = Case.model_validate(
        {**case.model_dump(exclude_unset=True), "checks": rows, "id": key + "-pair"}
    )
    (path,) = case.source
    fixed = apply(files, patch, case.source)[path].decode()
    if fixed.count(old) != 1:
        raise ValueError(f"Ambiguous challenge site: {key}")
    bad = fixed.replace(old, new)
    delta = "".join(
        difflib.unified_diff(
            files[path].decode().splitlines(True), bad.splitlines(True), "a/" + path, "b/" + path
        )
    ).encode()
    if apply(files, delta, case.source)[path] != bad.encode():
        raise ValueError("Bad patch")
    return case, files, patch, delta


def main(key):
    case, files, patch, delta = pair(key)
    (ROOT / key).mkdir(exist_ok=True)
    seal = None
    for tag, change in [("expanded", patch), ("challenge", delta)]:
        result = engine.run(case, files, patch=change, required_seal=seal, label=tag)
        seal = result["seal"]
        (ROOT / key / (tag + ".json")).write_text(json.dumps(result))
        findings = {r["finding"] for r in result["rows"] if r["finding"]}
        print(key, tag, result["run_id"], result["decision"], findings, flush=True)
        if tag == "expanded":
            if result["decision"] != "VERIFIED_FOR_SCOPE":
                raise ValueError("Reference failed")
        else:
            if result["decision"] != "CHANGES_REQUIRED" or findings != {
                "REGRESSION",
                "PARTIAL_FIX",
            }:
                raise ValueError("Missing challenge findings")


if __name__ == "__main__":
    failed = []
    for key in sys.argv[1:] or EDITS:
        try:
            main(key)
        except Exception:
            traceback.print_exc()
            failed.append(key)
    if failed:
        sys.exit(str(failed))
