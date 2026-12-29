"""Regressions for onboarding, verification integrity and the installed CLI boundary."""

import json
import os
import sys
from types import ModuleType, SimpleNamespace

import httpx
import pytest
from typer.testing import CliRunner

from reprova import bootstrap, engine, review, sdk, workspace
from reprova.cli import app
from reprova.demo import fixture
from reprova.domain import Blocked, Case, compile_checks, parse_json
from reprova.runner import MissingRunner, classify, parse_report
from reprova.scoring import limitations
from reprova.trees import git, materialize


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "journal"))


def test_init_without_import_and_default_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    materialize(
        tmp_path,
        {"src/store/cart.py": b"raise RuntimeError('do not import')\ndef price(x): return x\n"},
    )
    cli = CliRunner()
    params = ["init", "--file", "src/store/cart.py", "--function", "price"]
    result = cli.invoke(
        app, params, input="Clamp negative prices\nbad input\n[-1]\n-1\n0\n[2]\n2\ny\n[-2]\n0\ny\n"
    )
    assert result.exit_code == 0, result.output
    assert "Invalid JSON" in result.output
    path = tmp_path / "reprova.json"
    c = Case.load(path)
    assert c.import_root == "src"
    assert [x.role for x in c.checks] == ["primary", "control", "companion"]
    assert c.checks[0].call == "store.cart.price"
    assert cli.invoke(app, params).exit_code != 0 and c == Case.load(path)
    monkeypatch.setattr(
        workspace,
        "verify_edits",
        lambda path, repo: {"run_id": "sample", "exit_code": 0, "path": path.name},
    )
    out = cli.invoke(app, ["verify", "--json"])
    assert out.exit_code == 0 and json.loads(out.stdout)["path"] == "reprova.json"


def test_wizard_refuses_bad_arity_and_cancellation(tmp_path):
    materialize(tmp_path, {"fees.py": b"def price(x): return x\n"})
    params = ["init", "--repo", str(tmp_path), "--file", "fees.py", "--function", "price"]
    for values in ("[0,1]\n0\nn\ny\n", "[1]\n1\nn\nn\n"):
        result = CliRunner().invoke(app, params, input="Clamp prices\n[-1]\n-1\n0\n" + values)
        assert result.exit_code != 0
        assert not (tmp_path / "reprova.json").exists()


def test_generated_action_keeps_target_contract(tmp_path):
    command = ["workflow", "--repo", str(tmp_path)]
    assert CliRunner().invoke(app, command).exit_code == 0
    text = (tmp_path / ".github/workflows/reprova.yml").read_text()
    assert "ci --mixed --case reprova.json" in text
    assert "pull_request_target" not in text and "contents: read" in text
    assert "REPROVA_REVISION" in text and "@@VERSION@@" not in text
    assert CliRunner().invoke(app, command).exit_code != 0


def test_runner_build_has_minimal_context(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    (tmp_path / "private").write_text("omit")
    state = []

    def inspect(case, local):
        assert not local
        if case.runner_image not in state:
            raise MissingRunner("absent")
        return {"image": "sha256:installed"}

    def build(cmd, cwd, **kwargs):
        assert cmd[:3] == ["docker", "build", "--tag"]
        contents = {p.name for p in cwd.iterdir()}
        if not state:
            assert contents == {"Dockerfile"}
            assert b"python:3.12" in (cwd / "Dockerfile").read_bytes()
        else:
            assert contents == {"Dockerfile", "package.json", "package-lock.json"}
        state.append(cmd[3])
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(bootstrap, "runtime", inspect)
    monkeypatch.setattr(bootstrap.subprocess, "run", build)
    assert bootstrap.ensure("typescript")["built"]
    assert not bootstrap.ensure("javascript")["built"]
    assert state == ["reprova-runner:local", "reprova-node:local"]
    assert not list(tmp_path.glob("package*.json"))


def test_setup_never_falls_back_on_engine_error(monkeypatch):
    def offline(*args):
        raise Blocked("engine offline")

    monkeypatch.setattr(bootstrap, "runtime", offline)
    with pytest.raises(Blocked, match="offline"):
        bootstrap.ensure()
    case = fixture("defaults")[0]
    case.image = "org/custom:1"
    bootstrap.auto_setup(case)


@pytest.mark.parametrize("payload", ['{"a":0,"a":1}', '{"a":{"b":1,"b":2}}', "[NaN]", "[1e999]"])
def test_ambiguous_inputs(payload):
    with pytest.raises(ValueError):
        parse_json(payload)
    with pytest.raises(Blocked):
        parse_report(payload)


def test_nested_json_type_is_preserved(monkeypatch):
    case, _, _ = fixture("coupons")
    case.checks[0].expected = {"entries": [True, 1.0]}
    module = ModuleType("cart")
    monkeypatch.setitem(sys.modules, "cart", module)
    tests = {}
    exec(compile_checks(case)[0], tests)
    module.total = lambda _: {"entries": [True, 1.0]}
    tests["test_empty"]()
    for output in ([1, 1.0], [True, 1], (True, 1.0)):
        module.total = lambda _, output=output: {"entries": output}
        with pytest.raises(AssertionError, match="expected output"):
            tests["test_empty"]()


def test_failure_location_needs_full_file_path():
    check = fixture("coupons")[0].checks[-1]
    phases = [dict(phase=p, outcome="passed") for p in ("setup", "call", "teardown")]
    phases[1].update(
        outcome="failed",
        exception="AssertionError",
        error="assert failed",
        where="test_existing.py:4",
        test_file="other/test_existing.py",
    )
    assert classify(check, phases) == "UNRELATED"


def test_public_pr_formats_and_fetch(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q")
    git(tmp_path, "remote", "add", "origin", "git@github.com:owner/example.git")
    for value in ("321", "owner/example#321", "https://github.com/owner/example/pull/321"):
        assert review.pr_name(tmp_path, value) == "owner/example#321"
    for invalid in [
        "https://other.site/owner/example/pull/321",
        "../example#321",
        "owner/example#0",
    ]:
        with pytest.raises(ValueError):
            review.pr_name(tmp_path, invalid)
    calls = []
    monkeypatch.setattr(review, "github", lambda _: ("a" * 40, "b" * 40))

    def run(repo, *args):
        if args[0] == "fetch":
            calls.append(args)
            return b""
        raise Blocked("missing")

    monkeypatch.setattr(review, "git", run)
    review.fetch_missing(tmp_path, "owner/example#321")
    assert len(calls) == 1 and "--no-write-fetch-head" in calls[0]
    assert calls[0][-3:] == ("https://github.com/owner/example.git", "a" * 40, "b" * 40)


def test_pr_lookup_retries_only_transient_errors(monkeypatch):
    request = httpx.Request("GET", "https://api.github.com/test")
    data = dict(state="open", base=dict(sha="a" * 40), head=dict(sha="b" * 40))
    statuses = iter([503, 200, 403, 502, 503, 504])

    def get(*args, **kwargs):
        return httpx.Response(next(statuses), request=request, json=data)

    monkeypatch.setattr(review.httpx, "get", get)
    monkeypatch.setattr(review.time, "sleep", lambda _: None)
    assert review.github("owner/repo#1") == ("a" * 40, "b" * 40)
    with pytest.raises(Blocked, match="HTTP 403"):
        review.github("owner/repo#1")
    with pytest.raises(Blocked, match="three attempts"):
        review.freshness("owner/repo#1", "a" * 40, "b" * 40)


def test_tracked_edits_refuse_drift(tmp_path, monkeypatch):
    case, files, patches = fixture("coupons")
    materialize(tmp_path, files)
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(
        tmp_path,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qm",
        "original",
    )
    path = tmp_path / "reprova.json"
    path.write_text(case.model_dump_json(exclude_unset=True))
    git(tmp_path, "apply", "-", data=patches["correct"])
    monkeypatch.setattr(workspace, "auto_setup", lambda c: None)

    def compare(c, base, *, patch, review, label):
        assert base == files and c.base_sha != "snapshot"
        assert patch() and review() is None
        (tmp_path / "cart.py").write_bytes(files["cart.py"])
        review()

    monkeypatch.setattr(engine, "run", compare)
    with pytest.raises(Blocked, match="changed during"):
        workspace.verify_edits(path)


def test_order_sensitive_patch_cannot_pass(tmp_path, monkeypatch):
    case, files, patches = fixture("coupons")
    requested = []

    def execute(c, tree, nodes, backend):
        requested.append(list(nodes))
        result = {}
        for k in nodes:
            status = "PASS"
            if k == "duplicate" and (len(requested) <= 3 or len(requested) == 5):
                status = "FAIL"
            result[k] = {
                "status": status,
                "phases": [{"outcome": "passed"}, {"outcome": "failed", "actual": 800}],
            }
        return result

    monkeypatch.setattr(engine, "trial", execute)
    result = engine.run(case, files, local=True, patch=patches["correct"])
    assert result["decision"] == "REVIEW_REQUIRED"
    assert requested[0] == requested[1][::-1] == requested[2]
    assert requested[:3] == requested[3:]
    assert "varied" in result["limitations"][0]
    assert CliRunner().invoke(app, ["report"]).output.strip() == str(
        engine.stored(result["run_id"]) / "report.html"
    )


def test_replay_disagreement_does_not_publish_a_second_verdict(monkeypatch):
    case, files, _ = fixture("coupons")

    def trial(*args):
        return {c.id: dict(status="PASS", phases=[]) for c in case.checks}

    monkeypatch.setattr(engine, "trial", trial)
    first = engine.run(case, files, local=True)
    first["decision"] = "REPRODUCED"
    with pytest.raises(Blocked, match="disagrees"):
        engine.run(case, files, local=True, prior=first, replay=True)
    assert len(engine.history()) == 1


def test_scope_note_without_distinct_example():
    c = fixture("coupons")[0]
    c.checks = c.checks[:2]
    assert "No distinct" in limitations(c, [], None)[0]


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="Docker")
def test_sdk_real_order_dependency(tmp_path):
    from reprova.demo import diff

    before = "active = False\ndef f(x):\n    return 0\n"
    after = "active = False\ndef f(x):\n    global active\n    if not x:\n        active = True\n    return 1 if x and active else 0\n"
    case = Case(
        id="order",
        issue="Positive input returns one",
        files=["flags.py"],
        source=["flags.py"],
        checks=[
            dict(
                id="control",
                role="control",
                rule="zero unchanged",
                call="flags.f",
                args=[0],
                expected=0,
            ),
            dict(
                id="primary",
                role="primary",
                rule="one returns one",
                call="flags.f",
                args=[1],
                observed=0,
                expected=1,
            ),
        ],
    )
    materialize(
        tmp_path,
        {
            "flags.py": before.encode(),
            "fix.diff": diff("flags.py", before, after),
            "reprova.json": case.model_dump_json(exclude_unset=True).encode(),
        },
    )
    result = sdk.verify(tmp_path / "fix.diff", case=tmp_path / "reprova.json")
    assert result["rows"][1]["candidate"] == "FLAKY"
    assert result["decision"] == "REVIEW_REQUIRED"
