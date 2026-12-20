from types import SimpleNamespace

from reprova.engine import witness
from reprova.runner import summarize


def test_inconsistent_evidence_is_explained_without_weakening_gate():
    trials = [
        {
            "check": {
                "status": "FAIL",
                "phases": [{"phase": "call", "error": f"hash={i}", "duration": i}],
            }
        }
        for i in range(3)
    ]
    status = summarize(trials)["check"]
    assert status == "FLAKY"
    check = SimpleNamespace(id="check")
    result = witness(check, status, trials)
    assert result["varying_phase_fields"] == ["error"]
    assert "hash=" not in str(result)
    trials[1]["check"]["status"] = "PASS"
    assert witness(check, status, trials) == ["FAIL", "PASS", "FAIL"]


def test_typescript_strict_is_opt_in_and_language_specific():
    from pathlib import Path

    import pytest

    from reprova.domain import Case

    root = Path(__file__).parents[1] / "docs/examples/languages"
    ts = Case.load(root / "typescript/case.json")
    spec = ts.model_dump(exclude_unset=True)
    assert not ts.typescript_strict and "typescript_strict" not in spec
    assert Case.model_validate({**spec, "typescript_strict": True}).typescript_strict
    js = Case.load(root / "javascript/case.json").model_dump(exclude_unset=True)
    with pytest.raises(ValueError, match="typescript_strict"):
        Case.model_validate({**js, "typescript_strict": True})


def test_issue_inventory_and_lock():
    import json
    from pathlib import Path

    catalog = json.loads(
        (Path(__file__).parents[1] / "benchmarks/phase2/sources.json").read_bytes()
    )
    assert len(catalog) == len({(row["repo"], row["issue"]) for row in catalog.values()}) == 25
    assert len({row["fix"] for row in catalog.values()}) == 24
    for language in ("python", "javascript", "typescript", "java", "go"):
        assert sum(k.startswith(language + "-") for k in catalog) == 5
    for row in catalog.values():
        assert len(row["fix"]) == len(row["base"]) == 40
        assert row["fix"] != row["base"]
        assert set(row["paths"]) <= row["files"].keys()
        assert len(row["patch"]) == 64
        assert all(len(h) == 64 for h in row["files"].values())


def test_strict_compilation_rejects_null_assignment():
    import os
    from pathlib import Path

    import pytest

    from reprova.domain import Blocked, Case, compile_checks
    from reprova.runner import runtime, trial
    from reprova.trees import snapshot

    if os.getenv("REPROVA_TEST_LANGUAGES") != "1":
        pytest.skip("requires Node image")
    root = Path(__file__).parents[1] / "docs/examples/languages/typescript"
    case = Case.load(root / "case.json").model_copy(
        update={"typescript_strict": True, "framework": "node"}
    )
    files = snapshot(case, root)
    files[case.source[0]] += b"\nconst definitelyNotNull: number = null;\n"
    files[case.adapter.generated], nodes = compile_checks(case)
    backend = runtime(case, False)
    with pytest.raises(Blocked, match="TS2322"):
        trial(case, files, nodes, backend)
