import json
import os

import pytest
from typer.testing import CliRunner

from reprova import automatic
from reprova import requirements as req
from reprova.cli import app
from reprova.domain import Blocked, Check
from reprova.guidance import gaps, generate
from reprova.trees import git

TEXT = "Clamp negative fees to zero.\n~~~python\nassert fee(-1) == 0\nassert fee(2) == 2\n~~~"


def test_proposals_are_review_only(tmp_path):
    path = tmp_path / "issue.md"
    path.write_text(TEXT)
    out = CliRunner().invoke(app, ["requirements", "--issue", str(path), "--json"])
    assert out.exit_code == 0, out.exception
    data = json.loads(out.stdout)
    assert data["needs_review"] and data["rule"] == "clamp_min:0"
    assert {c["input"]: c["expected"] for c in data["cases"]}[-2] == 0
    assert req.propose(TEXT.replace("negative", "negative except some"))["rule"] is None
    assert req.propose(TEXT.replace("== 0", "== 1"), rule="clamp_min:0")["rule"] is None
    assert "above:2" not in req.candidates(TEXT)
    assert req.propose(TEXT.replace("== 0", "== False"), rule="clamp_min:0")["rule"] is None
    assert req.propose("assert fee(-1) == 0")["question"]


def test_model_boundary(monkeypatch):
    tag = {"name": "local", "remote_host": "offsite"}
    reply = dict(response='"unapproved"', done=True)

    def handle(request):
        if request.url.path == "/api/tags":
            body = {"models": [tag]}
        else:
            assert "remote_host" not in tag
            body = reply
        return req.httpx.Response(200, json=body)

    client = req.httpx.Client
    monkeypatch.setattr(
        req.httpx, "Client", lambda **kw: client(transport=req.httpx.MockTransport(handle), **kw)
    )
    assert req.propose(TEXT, "local")["error"] == "ValueError"
    del tag["remote_host"]
    assert req.propose(TEXT, "local")["rule"] is None
    reply["response"] = '"clamp_min:0"'
    assert req.propose(TEXT, "local")["rule"] == "clamp_min:0"
    reply["large"] = "x" * 300000
    assert req.propose(TEXT, "local")["error"] == "ValueError"


def test_deep_review_and_unsupported_statements():
    assert len(req.propose(TEXT, deep=True)["cases"]) == 40
    assert req.propose(TEXT.replace("assert fee(2)", "assert fee(x)"))["rule"] is None
    assert req.propose(TEXT.replace("assert fee(2)", "assert fee(1,2)"))["rule"] is None
    assert req.propose(TEXT.replace("assert fee(2)", "assert other.fee(2)"))["rule"] is None
    with pytest.raises(ValueError, match="approved"):
        automatic.verify(None, deep=True)


def test_ambiguous_or_conflicting_checks_block():
    c = Check(id="existing", role="control", call="fees.fee", args=[2], expected=1, rule="sample")
    with pytest.raises(Blocked, match="conflicts"):
        req.apply_rule(TEXT, "clamp_min:0", [c])
    with pytest.raises(Blocked, match="unambiguous"):
        req.apply_rule(TEXT, "clamp_min:0", [c, c.model_copy(update={"call": "other.fee"})])
    with pytest.raises(ValueError, match="Shortlisting"):
        automatic.screen(None, None, None, shortlist=True, rule="clamp_min:0")


def test_gaps_and_guidance():
    c = Check(id="demo", role="control", call="fees.fee", args=[2], expected=2, rule="sample")
    scope = {"fees.py": [2, 3]}
    missing = gaps(
        [dict(finding="STABLE", hits=dict(base=scope, head={"fees.py": [2]}))], [scope, scope]
    )
    assert missing == [set(), {("fees.py", 3)}]
    files = {"fees.py": b"def fee(x):\n    if x > 40: return 3\n    return x\n"}
    probes = generate(files, [c], missing)
    assert any(q.args == [41] for q in probes)
    assert len(probes) <= 8 and all(q.id.startswith("observe_") for q in probes)
    assert not generate(files, [c], [set(), set()])


def test_no_verdict_without_per_example_evidence():
    def row(name, finding, head):
        return dict(id="req_" + name, finding=finding, head=head, hits={"head": {"f": [3]}})

    symptom = row("example_a", "NOW_MATCHES", "PASS")
    control = row("example_b", "STABLE", "PASS")
    miss = row("generated_c", "PERSISTENT_MISMATCH", "FAIL")
    assert req.assess([symptom, miss])[0] == "NEEDS_CONTROL"
    assert req.assess([control, miss])[0] == "NOT_REPRODUCED"
    assert req.assess([control, symptom, miss]) == ("INCOMPLETE_FIX", ["req_generated_c"])
    miss["hits"]["head"] = {}
    assert req.assess([control, symptom, miss])[0] == "INSUFFICIENT_COVERAGE"
    miss["finding"] = "INCONCLUSIVE"
    assert req.assess([control, symptom, miss])[0] == "INCONCLUSIVE"


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="requires Docker")
def test_real_requirement_and_guidance(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_JOBS", "2")
    git(tmp_path, "init", "-q")

    def commit(expr):
        (tmp_path / "fees.py").write_text("def fee(n: int):\n    " + expr + "\n")
        git(tmp_path, "add", "fees.py")
        git(
            tmp_path,
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=demo@example.invalid",
            "commit",
            "-qm",
            "fixture",
        )
        return git(tmp_path, "rev-parse", "HEAD").decode().strip()

    base = commit("return n")
    issue = tmp_path / "report.md"
    issue.write_text(TEXT)
    for expression, state in [
        ("return 0 if n == -1 else n", "INCOMPLETE_FIX"),
        ("return max(0,n)", "SAMPLED_REQUIREMENTS_MET"),
    ]:
        head = commit(expression)
        out = CliRunner().invoke(
            app,
            [
                "verify",
                "--base",
                base,
                "--head",
                head,
                "--issue",
                str(issue),
                "--rule",
                "clamp_min:0",
                "--repo",
                str(tmp_path),
                "--json",
            ],
        )
        assert out.exit_code in {1, 3}, (out.stdout, out.exception)
        result = json.loads(out.stdout)
        assert result["decision"] == state, result
        assert result["trials_per_revision"] == 2
        if state == "INCOMPLETE_FIX":
            assert result["requirement"]["counterexamples"]
    # Input 2 is now covered by automatic discovery before the feedback pass.
    head = commit("if n == 10:\n        return 99\n    return n")
    result = automatic.verify(tmp_path, base=base, head=head, guide=True)
    assert result["feedback"]["added"] > 0
    assert result["feedback"]["initial"]["head"]["hit"] < result["coverage"]["head"]["hit"]
    assert any(
        r["origin"] == "guided" and r["finding"] == "BEHAVIOR_CHANGED" for r in result["rows"]
    )
