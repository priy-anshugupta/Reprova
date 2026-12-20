import json
import subprocess
import sys
from pathlib import Path

import pytest

from reprova import engine
from reprova.demo import diff, fixture
from reprova.domain import Blocked, Case, Check, compile_checks, safe
from reprova.draft import context
from reprova.runner import classify, summarize
from reprova.scoring import score
from reprova.trees import apply, impact, materialize, snapshot


@pytest.fixture(autouse=True)
def scratch(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "history"))


@pytest.mark.parametrize(
    "name",
    [
        "../data.py",
        "/x.py",
        "C:/work.py",
        "a\\b.py",
        "a/./b.py",
        "COM1.py",
        "a//x.py",
        ".git/hooks/x.py",
    ],
)
def test_untrusted_paths(name):
    with pytest.raises(ValueError):
        safe(name)


def test_protected_files():
    c, f, d = fixture("coupons")
    raw = f["test_existing.py"].decode()
    bad = diff("test_existing.py", raw, "def test_single(): pass\n")
    with pytest.raises(Blocked):
        apply(f, bad, c.source)
    good = apply(f, d["correct"], c.source)
    assert good["test_existing.py"] == f["test_existing.py"]
    assert impact(f, good)[0]["symbols"] == ["total"]
    with pytest.raises(Blocked):
        apply(good, d["first-only"], c.source)


def test_case_errors():
    with pytest.raises(ValueError, match="NEEDS_INFO"):
        Check(id="x", role="primary", call="a.f", rule="why", expected=1)
    case, _, _ = fixture("defaults")
    raw = case.model_dump(exclude_unset=True)
    raw["checks"] = raw["checks"][1:]
    with pytest.raises(ValueError, match="control"):
        Case.model_validate(raw)


def test_generated_source_canonical():
    case, _, _ = fixture("defaults")
    case.checks[1].args = [{"z": "';print('hi')", "a": 32}]
    other = Case.model_validate(
        json.loads(json.dumps(case.model_dump(exclude_unset=True), sort_keys=True))
    )
    assert compile_checks(case) == compile_checks(other)


def test_stale_strategy(monkeypatch):
    c, f, _ = fixture("coupons")
    monkeypatch.setattr("reprova.draft.shutil.which", lambda _: None)
    assert context(f, c.issue)["used"] == "lexical"
    with pytest.raises(Blocked):
        context(f, c.issue, "atlas")
    out = context(f, c.issue, "atlas", True)
    assert out["warning"] and out["used"] == "lexical" and out["requested"] == "atlas"


def test_no_future_files(tmp_path):
    c, f, _ = fixture("coupons")
    materialize(tmp_path, f)
    (tmp_path / "answer.py").write_text("future_marker")
    assert "future_marker" not in str(context(snapshot(c, tmp_path), c.issue))


def test_git_base_ignores_working_tree(tmp_path):
    from reprova.trees import git as isolated_git
    from reprova.trees import revision_diff

    c, f, _ = fixture("coupons")
    materialize(tmp_path, f)

    def git(*args):
        return isolated_git(tmp_path, *args)

    git("init", "-q")
    git("add", ".")
    git(
        "-c",
        "user.name=test",
        "-c",
        "user.email=test@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "initial",
    )
    c.base_sha = git("rev-parse", "HEAD").decode().strip()
    (tmp_path / "cart.py").write_text("changed")
    assert snapshot(c, tmp_path) == f
    updated = apply(f, fixture("coupons")[2]["correct"], c.source)
    materialize(tmp_path, updated)
    git(
        "-c",
        "user.name=test",
        "-c",
        "user.email=test@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qam",
        "fix",
    )
    head = git("rev-parse", "HEAD").decode().strip()
    assert apply(f, revision_diff(c, tmp_path, head), c.source) == updated
    with pytest.raises(ValueError):
        revision_diff(c, tmp_path, "HEAD")


@pytest.mark.parametrize(
    "op,verdict",
    [
        ("skip", "INVALID"),
        ("wrong", "UNRELATED"),
        ("match", "FAIL"),
        ("error", "INVALID"),
        ("teardown", "INVALID"),
    ],
)
def test_phase_alignment(op, verdict):
    check = Check(
        id="demo",
        rule="Expected Y",
        role="primary",
        node="test_demo.py::test_a",
        failure="expected Y",
    )
    phases = [dict(phase=key, outcome="passed") for key in ("setup", "call", "teardown")]
    phases[1].update(
        outcome="failed", exception="AssertionError", error="expected Y", where="test_demo.py:43"
    )
    if op == "skip":
        phases[1]["outcome"] = "skipped"
    if op == "wrong":
        phases[1]["error"] = "missing file"
    if op == "error":
        phases[1]["exception"] = "RuntimeError"
    if op == "teardown":
        phases[2]["outcome"] = "failed"
    assert classify(check, phases) == verdict


def test_flaky():
    assert summarize([{"a": dict(status=s, phases=[])} for s in ("FAIL", "PASS", "FAIL")]) == {
        "a": "FLAKY"
    }


@pytest.mark.parametrize(
    "symptom,control,companion,decision",
    [
        (800, "PASS", "PASS", "VERIFIED_FOR_SCOPE"),
        (750, "PASS", "PASS", "REVIEW_REQUIRED"),
        (800, "INVALID", "PASS", "BLOCKED"),
        (800, "PASS", "FLAKY", "REVIEW_REQUIRED"),
        (800, "PASS", "FAIL", "CHANGES_REQUIRED"),
    ],
)
def test_verdict(symptom, control, companion, decision):
    case, _, _ = fixture("coupons")
    base = dict(empty="PASS", duplicate="FAIL", single="PASS", distinct="PASS", separated="FAIL")
    after = dict(
        empty=control, duplicate="PASS", single="PASS", distinct="PASS", separated=companion
    )
    val = score(case, base, after, [dict(duplicate=dict(phases=[{}, dict(actual=symptom)]))])
    assert val[1] == decision
    if companion == "FAIL":
        assert val[-1]["separated"] == "PARTIAL_FIX"


def test_html_escaping():
    case, f, d = fixture("coupons")
    case.issue = "<script>alert(1)</script>"
    row = engine.run(case, f, local=True, patch=d["first-only"])
    assert row["decision"] == "CHANGES_REQUIRED"
    assert row["rows"][2]["actual"] == 900
    folder = engine.stored(row["run_id"])
    assert "<script>" not in (folder / "report.html").read_text(encoding="utf8")
    (folder / "test.patch").write_text("altered")
    with pytest.raises(Blocked, match="Evidence changed"):
        engine.stored(row["run_id"])


def test_replay_defaults(tmp_path):
    c, f, d = fixture("defaults")
    materialize(tmp_path, f)
    row = engine.run(c, f, local=True, patch=d["reset"])
    assert row["rows"][2]["finding"] == "PARTIAL_FIX"
    folder = engine.stored(row["run_id"])
    with pytest.raises(Blocked):
        engine.rerun(folder, tmp_path, d["correct"], True)
    replay = engine.rerun(folder, tmp_path, d["reset"], True)
    assert row["rows"] == replay["rows"]
    assert len(engine.history()) == 2
    (tmp_path / "events.py").write_bytes(f["events.py"] + b"\n")
    with pytest.raises(Blocked, match="digest"):
        engine.rerun(folder, tmp_path, d["reset"], True)


def test_cli(tmp_path):
    path = tmp_path / "exercise"

    def command(*args):
        return subprocess.run(
            [sys.executable, "-m", "reprova", *args, "--json"],
            text=True,
            capture_output=True,
            timeout=100,
        )

    result = command("demo", "--out", str(path), "--trusted-local")
    assert result.returncode == 1, result.stderr
    data = json.loads(result.stdout)
    assert data["decision"] == "CHANGES_REQUIRED"
    assert data["rows"][2]["finding"] == "REGRESSION"
    again = command(
        "verify",
        data["run_id"],
        "--repo",
        str(path),
        "--patch",
        str(path / "correct.diff"),
        "--trusted-local",
    )
    assert again.returncode == 0, again.stdout + again.stderr
    assert json.loads(again.stdout)["decision"] == "VERIFIED_FOR_SCOPE"
    assert Path(data["report"]).exists()
