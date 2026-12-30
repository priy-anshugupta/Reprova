"""Regression cases from the 0.1.0a1 release audit."""

import json
import os
import sys

import pytest
from typer.testing import CliRunner

from reprova import automatic, cli, engine, evidence, review
from reprova.domain import Blocked, Case, compile_checks
from reprova.runner import runtime, trial
from reprova.trees import git

NATIVE = pytest.mark.skipif(
    os.getenv("REPROVA_TEST_LANGUAGES") != "1", reason="requires Node runner"
)
DOCKER = pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="requires Docker")


def sample(language="python", **primary):
    path = "sample." + {"python": "py", "javascript": "js", "typescript": "ts"}[language]
    return Case(
        id="test",
        issue="Review the reported behavior",
        language=language,
        files=[path],
        source=[path],
        checks=[
            dict(
                dict(
                    id="bug",
                    role="primary",
                    call="sample.result",
                    args=[1],
                    observed=0,
                    expected=1,
                    rule="Repair this input",
                ),
                **primary,
            ),
            dict(
                id="ok",
                role="control",
                call="sample.result",
                args=[0],
                expected=0,
                rule="Zero stays zero",
            ),
        ],
    )


@pytest.mark.parametrize("lang", ["javascript", "typescript"])
@pytest.mark.parametrize("key", ["args", "expected", "observed"])
@pytest.mark.parametrize("number", [2**53, -(2**53), 2**53 + 1, -0.0])
def test_lossy_js_contract(lang, key, number):
    with pytest.raises(ValueError, match="safe range|negative zero"):
        sample(lang, **{key: [{"item": number}]})


def test_js_number_policy():
    case = sample("javascript", args=[2**53 - 1, 1.0, -(2**53 - 1)], observed=0.0)
    c = case.checks[0]
    assert c.args == [2**53 - 1, 1, -(2**53 - 1)]
    assert type(c.args[1]) is int and type(c.observed) is int
    with pytest.raises(ValueError, match="must differ"):
        sample("typescript", expected=1, observed=1.0)
    with pytest.raises(ValueError, match="only for Python"):
        sample("javascript", input_order="preserve")


def node_trial(lang, framework, expression, **primary):
    case = sample(lang, **primary)
    case.framework = framework
    case.typescript_strict = lang == "typescript"
    param = "n: unknown" if case.typescript_strict else "n"
    source = f"export function result({param}) {{ return n ? {expression} : 0; }}\n"
    body, nodes = compile_checks(case)
    files = {case.source[0]: source.encode(), case.adapter.generated: body}
    return trial(case, files, nodes, runtime(case, False))


@NATIVE
@pytest.mark.parametrize("lang", ["javascript", "typescript"])
@pytest.mark.parametrize("framework", ["node", "jest", "vitest"])
def test_native_js_value_domain(lang, framework):
    good = node_trial(lang, framework, "null", observed=None)
    assert good["bug"]["status"] == "FAIL"
    assert good["bug"]["phases"][1]["actual"] is None
    assert good["ok"]["phases"][1]["actual"] == 0
    with pytest.raises(Blocked):
        node_trial(lang, framework, "undefined", observed=None)


@NATIVE
@pytest.mark.parametrize(
    "expression",
    [
        "NaN",
        "Infinity",
        "-0",
        "9007199254740992",
        "[1, , 2]",
        "({n:undefined})",
        "({n:[NaN]})",
        "new Date(0)",
        "BigInt(1)",
    ],
)
def test_js_lossy_observation(expression):
    with pytest.raises(Blocked):
        node_trial("javascript", "node", expression, observed=None)


@NATIVE
def test_object_inputs_and_outputs():
    obj = {"__proto__": {"nested": 4}, "s": "a\nb", "arr": [None, True, 1]}
    good = node_trial("javascript", "node", "n", args=[obj], expected=obj, observed=None)
    assert good["bug"]["status"] == "PASS"
    assert good["bug"]["phases"][1]["actual"] == obj


def test_ambiguous_input_order():
    case = sample(args=[{"nested": {"z": 1, "a": 2}}])
    with pytest.raises(ValueError, match="input_order"):
        engine.prepare(case, {"sample.py": b""}, local=True)
    case = sample(kwargs={"z": 1, "a": 2})
    with pytest.raises(ValueError, match="input_order"):
        engine.prepare(case, {"sample.py": b""}, local=True)
    assert list(case.checks[0].arguments("python")["kwargs"]) == ["a", "z"]


def test_order_and_signed_zero(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "evidence"))
    case = sample(args=[{"z": 1, "a": 2}], input_order="preserve")
    canonical = sample(args=[{"z": 1, "a": 2}], input_order="canonical")
    assert compile_checks(case) != compile_checks(canonical)
    assert list(canonical.checks[0].arguments("python")["args"][0]) == ["a", "z"]
    case.checks.append(
        case.checks[0].model_copy(
            update={"id": "sign", "role": "companion", "args": [5], "expected": [-0.0]}
        )
    )
    files = {"sample.py": b"def result(n):\n    return 0\n"}
    (tmp_path / "sample.py").write_bytes(files["sample.py"])
    patch = b"""--- a/sample.py
+++ b/sample.py
@@ -1,2 +1,4 @@
 def result(n):
-    return 0
+    if n == 5:
+        return [0.0]
+    return int(bool(n) and next(iter(n)) == 'a')
"""
    result = engine.run(case, files, local=True, patch=patch)
    assert result["decision"] == "CHANGES_REQUIRED"
    assert result["rows"][0]["finding"] == "STILL_FAILING"
    assert result["rows"][2]["candidate"] == "FAIL"
    assert json.dumps(result["rows"][2]["actual"]) == "[0.0]"
    bundle = engine.stored(result["run_id"])
    replay = engine.rerun(bundle, tmp_path, patch, True)
    assert replay["rows"] == result["rows"]
    saved = json.loads((bundle / "result.json").read_bytes())
    for item in (result, saved, replay):
        assert list(item["rows"][0]["input"]["args"][0]) == ["z", "a"]
    assert '"z": 1, "a": 2' in (bundle / "report.html").read_text(encoding="utf8")
    path = tmp_path / "test_saved.py"
    evidence.export_test(result["run_id"], "bug", path)
    assert "{'z': 1, 'a': 2}" in path.read_text(encoding="utf8")


@pytest.mark.parametrize(
    "args",
    [
        ["verify", "--patch", "does-not-exist.diff"],
        ["verify", "--bogus"],
        ["verify", "--case", "missing.json", "--head", "HEAD"],
        ["not-a-command"],
        ["verify", "--patch"],
        ["reproduce", "--case", "missing.json"],
    ],
)
def test_parser_json(args, monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["reprova", *args, "--json"])
    with pytest.raises(SystemExit) as exit:
        cli.main()
    data = json.loads(capsys.readouterr().out)
    assert data["error"] and data["exit_code"] == exit.value.code == 2


@pytest.mark.parametrize("local", [None, "{}", "invalid"])
def test_pin_never_selects_worktree(local, tmp_path, monkeypatch):
    if local is not None:
        (tmp_path / "reprova.json").write_text(local)

    def auto(repo, pr, base, head, *a, **kw):
        assert repo == tmp_path and pr == "1" and head == "abc"
        return dict(mode="advisory", exit_code=3)

    monkeypatch.setattr(automatic, "verify", auto)
    r = CliRunner().invoke(
        cli.app, ["verify", "--pr", "1", "--repo", str(tmp_path), "--head", "abc", "--json"]
    )
    assert r.exit_code == 3 and json.loads(r.stdout)["mode"] == "advisory"


@DOCKER
def test_pinned_implicit_case(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "journal"))

    def commit():
        git(tmp_path, "add", "sample.py", "reprova.json")
        git(
            tmp_path,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "demo",
        )
        return git(tmp_path, "rev-parse", "HEAD").decode().strip()

    git(tmp_path, "init", "-q")
    case = sample()
    case.checks.append(
        case.checks[0].model_copy(update={"id": "edge", "role": "companion", "args": [2]})
    )
    path = tmp_path / "reprova.json"
    path.write_text(case.model_dump_json(exclude_unset=True), encoding="utf8")
    src = tmp_path / "sample.py"
    src.write_bytes(b"def result(n):\n    return 0\n")
    base = commit()
    src.write_bytes(b"def result(n):\n    return int(n == 1)\n")
    head = commit()
    case.base_sha = base
    case.checks.pop()
    path.write_text(case.model_dump_json(exclude_unset=True), encoding="utf8")
    monkeypatch.setattr(review, "github", lambda pr: (base, head))
    result = CliRunner().invoke(
        cli.app,
        ["verify", "--pr", "example/sample#1", "--repo", str(tmp_path), "--head", head, "--json"],
    )
    assert result.exit_code == 1, result.exception
    data = json.loads(result.stdout)
    assert data["rows"][-1]["finding"] == "PARTIAL_FIX"
    assert data["origin"] == f"target {base} / reprova.json"
    with pytest.raises(Blocked, match="head changed"):
        automatic.verify(tmp_path, pr="example/sample#1", head=base)
