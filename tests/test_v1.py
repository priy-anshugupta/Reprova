"""Compatibility and qualification tests for the 1.x public interfaces."""

import json
import math
import os
import subprocess
from importlib.metadata import version
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reprova import ci, cli, engine, publisher, sdk
from reprova.domain import Blocked, Case, compile_checks, digest
from reprova.runner import runtime, trial

EXAMPLES = Path(__file__).parents[1] / "docs/examples"
RUNNERS = pytest.mark.skipif(
    os.getenv("REPROVA_TEST_LANGUAGES") != "1", reason="needs native runners"
)


def test_installed_version():
    result = CliRunner().invoke(cli.app, ["--version"])
    assert (
        result.exit_code == 0 and result.stdout.strip() == f"reprova-cli {version('reprova-cli')}"
    )


def test_offline_plan_matches_sdk(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: pytest.fail("started a process"))
    path = EXAMPLES / "suite.json"
    data = sdk.verify_suite(path, plan=True)
    assert data["mode"] == "plan" and data["exit_code"] == 0
    assert {r["language"] for r in data["entries"]} == {
        "go",
        "python",
        "java",
        "javascript",
        "typescript",
    }
    assert all(len(r["case_sha256"]) == len(r["patch_sha256"]) == 64 for r in data["entries"])
    response = CliRunner().invoke(cli.app, ["suite", str(path), "--plan", "--json"])
    assert response.exit_code == 0 and json.loads(response.stdout) == data


def suite_file(tmp_path):
    root = EXAMPLES / "signup"
    for name in ["case.json", "signup.py", "partial.diff", "correct.diff"]:
        (tmp_path / name).write_bytes((root / name).read_bytes())
    entries = [
        dict(id=key, case="case.json", patch=key + ".diff") for key in ("partial", "correct")
    ]
    path = tmp_path / "suite.json"
    path.write_text(json.dumps(dict(format="reprova.suite.v1", entries=entries)))
    return path


@pytest.mark.parametrize(
    "edit",
    [
        {"id": "partial"},
        {"case": "../case.json"},
        {"patch": "bad.diff"},
        {"case": "/outside.json"},
        {"flags": "--trusted-local"},
        {"id": "not an ID"},
    ],
)
def test_bad_suite_never_starts_first_job(tmp_path, monkeypatch, edit):
    path = suite_file(tmp_path)
    data = json.loads(path.read_bytes())
    data["entries"][1].update(edit)
    path.write_text(json.dumps(data))
    monkeypatch.setattr(engine, "run", lambda *_a, **_kw: pytest.fail("executed before preflight"))
    with pytest.raises(ValueError):
        sdk.verify_suite(path)


@pytest.mark.parametrize("code,expect", [(0, 0), (1, 1), (3, 3)])
def test_suite_aggregate_and_redaction(tmp_path, monkeypatch, code, expect):
    path = suite_file(tmp_path)
    calls = []

    def compare(case, files, *, patch, label):
        calls.append(label)
        if len(calls) == 1 and code == 3:
            raise Blocked("hidden")
        failed = code == 1 and len(calls) == 1
        return dict(
            run_id="rv_example",
            seal="hash",
            exit_code=int(failed),
            decision="CHANGES_REQUIRED" if failed else "VERIFIED_FOR_SCOPE",
            reason_code="EXAMPLE",
            rows=[
                dict(
                    id="a",
                    finding="PARTIAL_FIX" if failed else None,
                    input="hidden",
                    actual="hidden",
                )
            ],
        )

    monkeypatch.setattr(engine, "run", compare)
    result = CliRunner().invoke(cli.app, ["suite", str(path), "--json"])
    assert result.exit_code == expect, result.exception
    assert json.loads(result.stdout)["exit_code"] == expect
    assert "hidden" not in result.stdout and calls == ["partial", "correct"]


def test_ci_receipt_has_only_public_fields():
    row = dict(
        id="fee",
        base="FAIL",
        candidate="FAIL",
        finding="STILL_FAILING",
        actual="PRIVATE",
        input="PRIVATE",
    )
    data = dict(
        base="abc",
        case="sample",
        case_sha256="sha",
        language="go",
        framework="go",
        backend=dict(image="sha256:runner"),
        run_id="rv_example",
        seal="seal",
        patch="patch",
        decision="CHANGES_REQUIRED",
        exit_code=1,
        rows=[row],
        issue="PRIVATE",
    )
    message = ci.receipt(data, "target", "head")
    assert (
        message["schema"] == "reprova.ci.v1" and message["checks"][0]["finding"] == "STILL_FAILING"
    )
    assert "PRIVATE" not in json.dumps(message) + ci.summary(data, "target", "head")
    assert (
        publisher.payload(dict(data, decision="NO_REGRESSION_OBSERVED"), "target", "head")[
            "conclusion"
        ]
        == "success"
    )
    assert (
        publisher.payload(dict(data, decision="REVIEW_REQUIRED"), "target", "head")["conclusion"]
        == "neutral"
    )


def test_blocked_ci_writes_no_details(tmp_path, monkeypatch):
    def fail(*args):
        raise Blocked("PRIVATE")

    monkeypatch.setattr(ci, "review", fail)
    path = tmp_path / "ci.md"
    result = CliRunner().invoke(
        cli.app,
        [
            "ci",
            "--case",
            "case.json",
            "--summary",
            str(path),
            "--target",
            "a" * 40,
            "--head",
            "b" * 40,
            "--json",
        ],
    )
    assert result.exit_code == 3 and json.loads(result.stdout)["decision"] == "BLOCKED"
    assert "PRIVATE" not in result.stdout + path.read_text()


def test_sdk_replay_needs_matching_manifest(tmp_path, monkeypatch):
    (tmp_path / "manifest.json").write_bytes(b"{}")
    monkeypatch.setattr(engine, "rerun", lambda *_: pytest.fail("ran unverified evidence"))
    with pytest.raises(ValueError, match="trusted"):
        sdk.replay(tmp_path, repo=tmp_path, manifest="")
    with pytest.raises(Blocked, match="Untrusted"):
        sdk.replay(tmp_path, repo=tmp_path, manifest="0" * 64)


def test_report_path_stays_copyable(tmp_path, capsys, monkeypatch):
    root = tmp_path / "[blue]" / ("long directory " * 6).strip()
    monkeypatch.setattr(engine, "home", lambda: root)
    cli.show(
        dict(
            case="demo",
            run_id="rv_sample",
            rows=[],
            decision="VERIFIED_FOR_SCOPE",
            exit_code=0,
            backend={"kind": "docker"},
        ),
        False,
    )
    assert capsys.readouterr().out.splitlines()[-1] == str(root / "rv_sample" / "report.html")


def test_github_checks_after_comparison():
    for name in ("src/reprova/review.yml", "docs/examples/review.yml"):
        text = (EXAMPLES.parents[1] / name).read_text()
        assert "contents: read" in text and "pull-requests: read" in text
        assert "pull_request_target" not in text and "write-all" not in text
        assert text.count(".state,.base.ref,.base.sha,.head.sha") == 2
        assert text.index("Superseded") < text.index("GITHUB_OUTPUT")
        assert 'branch" != "$GITHUB_REF_NAME' in text and "reprova.ci.v1" in text


def scalar_case(lang):
    go = lang == "go"
    path = "calc.go" if go else "Calc.java"
    call = "calc.Value" if go else "Calc.value"
    obj = Case(
        id="signed_zero",
        issue="Keep the sign of zero",
        language=lang,
        files=[path],
        source=[path],
        checks=[
            dict(
                id="bug",
                role="primary",
                rule="Return negative zero",
                call=call,
                args=[0.0],
                observed=0.0,
                expected=-0.0,
            ),
            dict(
                id="control",
                role="control",
                rule="Preserve negative zero",
                call=call,
                args=[-0.0],
                expected=-0.0,
            ),
        ],
    )
    return obj


@pytest.mark.parametrize("lang", ["go", "java"])
def test_scalar_bounds(lang):
    case = scalar_case(lang)
    case.checks[0].args = [2**64]
    with pytest.raises(Blocked):
        compile_checks(case)


@RUNNERS
@pytest.mark.parametrize("lang", ["go", "java"])
def test_native_scalar_evidence(lang):
    case = scalar_case(lang)
    source = (
        b"package calc\nfunc Value(n float64) float64 { return n }\n"
        if lang == "go"
        else b"public class Calc { public static double value(double n) { return n; } }\n"
    )
    body, nodes = compile_checks(case)
    files = {case.source[0]: source, case.adapter.generated: body}
    backend = runtime(case, False)
    rows = trial(case, files, nodes, backend)
    assert rows["bug"]["status"] == "FAIL" and rows["control"]["status"] == "PASS"
    assert math.copysign(1, rows["bug"]["phases"][1]["actual"]) == 1
    assert math.copysign(1, rows["control"]["phases"][1]["actual"]) == -1
    files[case.source[0]] = (
        b"package calc\nfunc Value(n float64) []float64 { return []float64{n} }\n"
        if lang == "go"
        else b"public class Calc { public static Object value(double n) { return new Object(); } }\n"
    )
    with pytest.raises(Blocked):
        trial(case, files, nodes, backend)


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="requires Docker")
def test_sdk_review_to_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "store"))
    suite = suite_file(tmp_path)
    result = sdk.verify_suite(suite)
    assert result["exit_code"] == 1 and [e["exit_code"] for e in result["entries"]] == [1, 0]
    rid = result["entries"][0]["run_id"]
    original = sdk.inspect_run(rid)
    folder = engine.stored(rid)
    actual = sdk.replay(
        folder,
        repo=tmp_path,
        patch=tmp_path / "partial.diff",
        manifest=digest((folder / "manifest.json").read_bytes()),
    )
    assert actual["producer"] == version("reprova-cli")
    assert actual["rows"] == original["rows"] and actual["decision"] == "CHANGES_REQUIRED"
