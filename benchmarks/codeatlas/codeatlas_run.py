"""Run three local change variants on each of seven pinned parser scenarios."""

import argparse
import ast
import json
import time
from pathlib import Path

from codeatlas_cases import CASES

from reprova import engine
from reprova.domain import Case, Check
from reprova.trees import git, materialize

COMMIT = "44b5800b26aba6c2c61c5d5f5c0205f05cffbd00"
UPSTREAM = "tests/unit/test_python_parser.py"
EXTRA = "test_reprova_parser.py"
FILES = (
    ["codeatlas/__init__.py", UPSTREAM]
    + ["codeatlas/core/" + n + ".py" for n in ("__init__", "models", "tokens", "textio")]
    + [
        "codeatlas/parsing/" + n + ".py"
        for n in (
            "__init__",
            "modules",
            "base_parser",
            "braces",
            "treesitter",
            "smells",
            "python_facts",
            "python_ast",
        )
    ]
)


def build(s, files):
    body = "from codeatlas.parsing import get_parser\n\n"
    checks = []
    for role in ("primary", "companion", "preserve"):
        src, want = getattr(s, role)
        body += f"""def test_{role}():
    pf = get_parser("python").parse("sample.py", {src.encode()!r}, "sample", False)
    assert pf.parse_error is None
    actual = {s.projection}
    assert actual == {want!r}, "unexpected {role} fact"

"""
        checks.append(
            Check(
                id=role,
                role=role,
                rule=f"{src} should yield {want!r}",
                node=f"{EXTRA}::test_{role}",
                failure=f"unexpected {role} fact",
            )
        )
    for fn in ast.parse(files[UPSTREAM]).body:
        if isinstance(fn, ast.FunctionDef) and fn.name.startswith("test_"):
            checks.append(
                Check(
                    id=fn.name,
                    role="control" if fn.name == "test_module_name_mapping" else "preserve",
                    rule=fn.name.replace("_", " "),
                    node=UPSTREAM + "::" + fn.name,
                    failure="assert",
                )
            )
    if len(checks) != 11:
        raise ValueError("Unexpected upstream test inventory")
    case = Case(
        id="atlas-" + s.key,
        issue=s.title + " | CodeAtlas " + COMMIT,
        files=FILES + [EXTRA],
        source=[s.path],
        checks=checks,
    )
    return case, {**files, EXTRA: body.encode()}


def run(repo, out):
    files = {p: git(repo, "cat-file", "blob", COMMIT + ":" + p) for p in FILES}
    prepared = [(s, *build(s, files)) for s in CASES]
    from codeatlas_patches import candidates

    out.mkdir(parents=True, exist_ok=False)
    with (out / "results.jsonl").open("x", encoding="utf8") as log:
        for s, c, base in prepared:
            root = out / s.key
            materialize(root, base)
            (root / "case.json").write_text(
                c.model_dump_json(indent=2, exclude_unset=True), encoding="utf8"
            )
            patches = candidates(s, base[s.path].decode())
            prior = None
            for variant, patch in patches.items():
                start = time.monotonic()
                (root / (variant + ".diff")).write_bytes(patch)
                row = dict(scenario=s.key, description=s.title, variant=variant, passed=False)
                try:
                    r = engine.run(c, base, patch=patch, prior=prior, label=variant)
                    prior = prior or r
                    facts = {x["id"]: x["finding"] for x in r["rows"] if x["finding"]}
                    suite = all(x["base"] == x["candidate"] == "PASS" for x in r["rows"][3:])
                    expected = {
                        "reference": {},
                        "partial": {"companion": "PARTIAL_FIX"},
                        "regression": {"preserve": "REGRESSION"},
                    }[variant]
                    ok = (
                        r["reproduction"] == "REPRODUCED"
                        and facts == expected
                        and suite
                        and r["decision"]
                        == ("VERIFIED_FOR_SCOPE" if not expected else "CHANGES_REQUIRED")
                    )
                    row.update(
                        passed=ok,
                        upstream_passed=suite,
                        findings=facts,
                        **{
                            k: r[k] for k in ("decision", "reproduction", "seal", "patch", "run_id")
                        },
                    )
                except Exception as exc:
                    row.update(decision="BLOCKED", error=str(exc)[:400])
                row["seconds"] = round(time.monotonic() - start, 2)
                print(json.dumps(row), file=log, flush=True)
                print(
                    s.key, variant, row["decision"], row["passed"], row.get("error", ""), flush=True
                )
                yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    rows = list(run(args.repo, args.out))
    raise SystemExit(int(len(rows) != 21 or not all(r["passed"] for r in rows)))
