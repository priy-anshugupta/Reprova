"""Public contracts and the verified repair to preservation workflow."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reprova import cli, engine, evidence, review
from reprova.demo import fixture
from reprova.domain import Blocked, Case, digest
from reprova.next_steps import guidance
from reprova.runner import MissingRunner
from reprova.trees import apply, hashes, materialize


def test_schema_contract():
    output = CliRunner().invoke(cli.app, ["schema"])
    assert output.exit_code == 0, output.exception
    schema = json.loads(output.stdout)
    published = Path(__file__).parents[1] / "docs/case-v1.schema.json"
    assert schema == json.loads(published.read_bytes())
    assert schema["$id"] == "urn:reprova:case:v1"
    assert schema["additionalProperties"] is False


def test_help_imports():
    code = (
        "import sys; import reprova.cli; "
        "assert not {'pytest','httpx','reprova.draft'} & sys.modules.keys()"
    )
    subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=90)


def test_validate_without_runner(tmp_path, monkeypatch):
    c, _, _ = fixture("coupons")
    path = tmp_path / "sample.json"
    c.proposal = "a" * 64
    path.write_text(c.model_dump_json(exclude_unset=True))
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: pytest.fail("ran a subprocess"))
    response = CliRunner().invoke(cli.app, ["validate", "--case", str(path), "--json"])
    assert response.exit_code == 0, response.exception
    data = json.loads(response.stdout)
    assert data["approval_required"] and data["checks"] == [check.id for check in c.checks]
    assert not list(tmp_path.glob(".reprova*"))


def test_plan_identifies_case(tmp_path, monkeypatch):
    case, _, _ = fixture("coupons")
    path = tmp_path / "reprova.json"
    raw = case.model_dump_json(exclude_unset=True).encode()
    path.write_bytes(raw)
    monkeypatch.setattr(review, "pin", lambda *_: (case, "a" * 40, "b" * 40))

    def plan(*args):
        path.write_bytes(b"{}")
        return dict(ready=True, base="c" * 40, head="b" * 40, paths=[])

    monkeypatch.setattr(review, "plan", plan)
    monkeypatch.setattr(cli, "auto_setup", lambda *_: pytest.fail("started runner"))
    result = CliRunner().invoke(
        cli.app, ["review", "--repo", str(tmp_path), "--base", "main", "--plan", "--json"]
    )
    assert result.exit_code == 0, result.exception
    info = json.loads(result.stdout)
    assert info["runner"] == case.runner_image and info["target"] == "a" * 40
    assert info["case_sha256"] == digest(raw)
    assert info["checks"] == [c.id for c in case.checks]


@pytest.mark.parametrize(
    ("exc", "reason", "code"),
    [
        (MissingRunner("missing"), "MISSING_RUNNER", 3),
        (Blocked("blocked"), "BLOCKED", 3),
        (subprocess.TimeoutExpired("worker", 10), "TIMEOUT", 3),
        (ValueError("invalid"), "INVALID_INPUT", 2),
    ],
)
def test_error_contract(exc, reason, code, monkeypatch, capsys):
    def fail(*args):
        raise exc

    monkeypatch.setattr(cli, "runtime", fail)
    monkeypatch.setattr(sys, "argv", ["reprova", "doctor", "--json"])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    result = json.loads(capsys.readouterr().out)
    assert result["schema"] == "reprova.error.v1"
    assert result["reason_code"] == reason and result["next_action"]
    assert result["exit_code"] == stop.value.code == code


def test_preservation_from_verified_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "store"))
    case, files, variants = fixture("coupons")
    fixed = apply(files, variants["correct"], case.source)
    materialize(tmp_path, fixed)
    result = engine.run(case, files, patch=variants["correct"], local=True)
    rid = result["run_id"]
    assert result["suggested_command"] == f"reprova preserve {rid}"
    assert hashes(fixed) == result["candidate_files"]
    args = ["preserve", rid, "--json"]
    runner = CliRunner()
    preview = runner.invoke(cli.app, args)
    assert preview.exit_code == 0, preview.exception
    preview = json.loads(preview.stdout)
    assert preview["saved"] is None
    out = tmp_path / "next.json"
    assert runner.invoke(cli.app, [*args, "--out", str(out)]).exit_code != 0
    assert not out.exists()
    save = [*args, "--approve", "--out", str(out)]
    saved = runner.invoke(cli.app, save)
    assert saved.exit_code == 0, saved.exception
    assert json.loads(out.read_bytes()) == preview["case"]
    new = Case.load(out)
    assert new.preservation and new.base_sha == "snapshot"
    assert [c.id for c in case.checks] == [c.id for c in new.checks]
    assert {c.role for c in new.checks} == {"preserve", "control"}
    assert not any("observed" in c.model_fields_set for c in new.checks)
    assert runner.invoke(cli.app, save).exit_code != 0
    (tmp_path / "cart.py").write_bytes(files["cart.py"])
    with pytest.raises(Blocked, match="differ"):
        evidence.preservation_case(rid, tmp_path)


@pytest.mark.parametrize(
    "decision", ["REVIEW_REQUIRED", "CHANGES_REQUIRED", "BLOCKED", "NO_REGRESSION_OBSERVED"]
)
def test_unverified_cannot_be_promoted(decision, tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "load", lambda _: (None, dict(decision=decision)))
    with pytest.raises(Blocked, match="verified repair"):
        evidence.preservation_case("id", tmp_path)


def test_older_results_do_not_guess_fixed_files(tmp_path, monkeypatch):
    result = dict(decision="VERIFIED_FOR_SCOPE", rows=[dict(candidate="PASS")])
    monkeypatch.setattr(evidence, "load", lambda _: (None, result))
    with pytest.raises(Blocked, match="predates"):
        evidence.preservation_case("id", tmp_path)


def test_replay_exit_distinct_from_verdict(tmp_path, monkeypatch):
    rejected = dict(exit_code=1, decision="CHANGES_REQUIRED")
    monkeypatch.setattr(engine, "verify_manifest", lambda *_: None)
    monkeypatch.setattr(engine, "rerun", lambda *_: rejected)
    response = CliRunner().invoke(
        cli.app, ["replay", str(tmp_path), "--repo", str(tmp_path), "--json"]
    )
    assert response.exit_code == 0, response.exception
    result = json.loads(response.stdout)
    assert result["reason_code"] == "MATCHED" and result["exit_code"] == 0
    assert result["result"] == rejected


def test_first_counterexample_and_stale_primary():
    row = dict(id="edge", input={"args": [17]}, finding="PARTIAL_FIX")
    result = dict(rows=[row], run_id="rv_1", decision="CHANGES_REQUIRED", backend={})
    assert (
        guidance(result)["suggested_command"]
        == "reprova export-test rv_1 --check edge --out test_edge.py"
    )
    assert guidance(dict(result, backend=dict(language="java")))["suggested_command"] is None
    assert (
        guidance(dict(result, rows=[dict(row, input="test_a.py::test_a")]))["suggested_command"]
        is None
    )
    result.update(rows=[], decision="REVIEW_REQUIRED", reproduction="NOT_OBSERVED")
    assert "preserve" in guidance(result)["next_action"]
