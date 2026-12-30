import json
import os
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from reprova import agent, draft, engine, evidence, gallery, review
from reprova.challenge import challenge, suggest
from reprova.cli import app
from reprova.demo import fixture
from reprova.domain import Blocked, Case
from reprova.trees import apply, git, materialize, snapshot


def test_priority_and_conflict():
    case, _, _ = fixture("coupons")
    assert suggest(case)["args"] == [["A", "B", "B"]]
    extra = challenge(case, "distinct", "repeat", 1)
    assert len(extra.checks) == 6 and extra.checks[-1].expected == 850
    assert len(challenge(case, "distinct", "repeat").checks) == 8
    assert len(case.checks) == 5
    case.checks[3].expected = 999
    with pytest.raises(Blocked, match="contradicts"):
        challenge(case, "distinct", "repeat", 1)
    case.proposal = "1" * 64
    with pytest.raises(Blocked, match="approve"):
        challenge(case, "distinct", "repeat", 1)


def test_grounded_agent(tmp_path, monkeypatch):
    import httpx

    case, files, _ = fixture("coupons")
    materialize(tmp_path, files)
    issue = tmp_path / "issue.md"
    issue.write_text(case.issue)
    out = tmp_path / "case.json"

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": "local", "digest": "demo"}]})
        payload = json.loads(request.content)
        assert "policy" in payload["format"]["properties"]
        assert "first-code" not in payload["prompt"]
        return httpx.Response(
            200, json={"response": json.dumps({"policy": "repeat", "evidence": 3})}
        )

    client = httpx.Client
    monkeypatch.setattr(
        draft.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handler), **kw)
    )
    monkeypatch.setattr(agent, "probe", lambda *_: {"kind": "docker"})

    def base(c, tree, nodes, backend):
        assert files["cart.py"] == tree["cart.py"]
        assert c.checks[0].args == [["A", "A"]]
        return dict(
            primary=dict(status="FAIL", phases=[{}, {"actual": 800}]),
            control=dict(status="PASS"),
            companion=dict(status="PASS"),
        )

    monkeypatch.setattr(agent, "trial", base)
    result = agent.investigate(tmp_path, issue, ["cart.py"], "local", out)
    assert result["next_check"]["args"] == [["A", "B", "B"]]
    assert "exactly once" in result["next_check"]["evidence"]
    saved = Case.load(out)
    assert not saved.approved and saved.proposal
    assert result["status"] == "REVIEW_REQUIRED"


def test_prompt_only_uses_input_before_approval(tmp_path, branch, monkeypatch):
    c, head, _ = branch
    path = tmp_path / "case.json"
    path.write_text(c.model_dump_json(exclude_unset=True))
    args = ["review", "--case", str(path), "--head", head, "--interactive"]

    def blocked(*args):
        raise AssertionError("Unexpected candidate access")

    monkeypatch.setattr(review, "plan", blocked)
    monkeypatch.setattr(review, "run", blocked)
    declined = CliRunner().invoke(app, args, input="n\n")
    assert isinstance(declined.exception, Blocked) and "declined" in str(declined.exception)


def test_generic_agent_retries_bad_control_only(monkeypatch):
    import httpx

    requests = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": "model"}]})
        requests.append(json.loads(request.content))

        def example(x, want):
            return dict(call="fees.add", args=[x], expected=want, rule="Add one")

        proposal = {
            "primary": {**example(2, 3), "observed": 2},
            "control": example(4, 5) if len(requests) == 1 else example(0, 1),
            "companion": example(5, 6),
        }
        return httpx.Response(200, json={"response": json.dumps(proposal)})

    client = httpx.Client
    monkeypatch.setattr(
        draft.httpx, "Client", lambda **opts: client(transport=httpx.MockTransport(handler), **opts)
    )
    sources = {"fees.py": b"def add(n):\n    return n if n>0 else 1\n"}

    def outcome(case, *_):
        return {
            "primary": {"status": "FAIL", "phases": [{}, {"actual": 2}]},
            "control": {"status": "PASS" if case.checks[1].args == [0] else "FAIL"},
            "companion": {"status": "FAIL"},
        }

    monkeypatch.setattr(agent, "trial", outcome)
    c, receipt = draft.propose(
        sources,
        "Add 1 to 0, 2, 4 and 5. Observed 2 for 2, expected 3.",
        "model",
        assess=agent.investigator(sources, {}),
    )
    assert len(requests) == receipt["attempts"] == 2
    assert "control did not pass" in requests[-1]["prompt"]
    assert c.checks[0].expected == 3 and c.checks[1].args == [0]


def test_regression_export_preserves_base_behavior(tmp_path, monkeypatch):
    c, files, variants = fixture("coupons")
    monkeypatch.setattr(
        evidence, "load", lambda _: (c, {"rows": [{"id": "distinct", "finding": "REGRESSION"}]})
    )
    out = tmp_path / "test_distinct.py"
    evidence.export_test("fixture", "distinct", out)
    for patch, want in [(None, 0), ("first-only", 1)]:
        materialize(tmp_path, files if not patch else apply(files, variants[patch], c.source))
        res = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-q", out.name],
            cwd=tmp_path,
            capture_output=True,
            timeout=90,
            env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        )
        assert res.returncode == want, res.stdout
        if want:
            assert b"reprova: expected output" in res.stdout


def test_pr_moved_before_commit(tmp_path, branch, monkeypatch):
    case, head, _ = branch

    def run(c, files, *, patch, label, review):
        assert patch()
        return review()

    monkeypatch.setattr(engine, "run", run)
    monkeypatch.setattr(review, "github", lambda pr: (case.base_sha, "2" * 40))
    with pytest.raises(Blocked, match="during review"):
        review.run(case, tmp_path, head, case.base_sha, "owner/repo#1")


@pytest.mark.parametrize(
    "policy,arg,expected,first,want",
    [
        ("permute", ["Q", "Z"], 13, ["Z", "Q"], 13),
        ("threshold", 18, True, 17, False),
        ("casefold", "TEXT", 4, "text", 4),
        ("trim", "A", 1, " A", 1),
    ],
)
def test_explicit_rules(policy, arg, expected, first, want):
    c, _, _ = fixture("coupons")
    c.checks[2].args = [arg]
    c.checks[2].expected = expected
    val = challenge(c, "distinct", policy, 1).checks[-1]
    assert val.args == [first] and val.expected == want


def test_proposal_is_bound_and_requires_review(tmp_path):
    c, files, _ = fixture("coupons")
    materialize(tmp_path, files)
    out = tmp_path / "proposal.json"
    raw = tmp_path / "case.json"
    raw.write_text(c.model_dump_json(exclude_unset=True))
    args = [
        "challenge",
        "--case",
        str(raw),
        "--policy",
        "repeat",
        "--seed",
        "distinct",
        "--out",
        str(out),
    ]
    assert CliRunner().invoke(app, args).exit_code == 0
    assert CliRunner().invoke(app, args).exit_code != 0
    proposed = Case.load(out)
    assert not proposed.approved and proposed.proposal
    with pytest.raises(Blocked, match="Review"):
        engine.prepare(proposed, files, True)
    proposed.approved = True
    with pytest.raises(Blocked, match="changed"):
        engine.prepare(proposed, {**files, "cart.py": b""}, True)


def test_feedback_rejects_changed_target(monkeypatch):
    c, files, _ = fixture("coupons")
    c.checks = c.checks[1:4]
    for row in c.checks:
        row.id = row.role
    c.checks[1].id = c.checks[1].role = "control"
    evaluate = agent.investigator(files, {})
    data = {
        "primary": {"status": "FAIL", "phases": [{}, dict(actual=800)]},
        "control": {"status": "FAIL"},
        "companion": {"status": "PASS"},
    }
    monkeypatch.setattr(agent, "trial", lambda *_: data)
    with pytest.raises(ValueError, match="control"):
        evaluate(c, {})
    data["control"]["status"] = "PASS"
    receipt = {}
    evaluate(c, receipt)
    assert receipt["base"]["control"] == "PASS"
    c.checks[0].expected = 810
    with pytest.raises(Blocked, match="changed"):
        evaluate(c, {})


@pytest.fixture
def branch(tmp_path):
    c, files, d = fixture("coupons")
    git(tmp_path, "init", "-q")

    def commit(tree):
        materialize(tmp_path, tree)
        git(tmp_path, "add", "--all")
        git(
            tmp_path,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "example",
        )
        return review.resolve_commit(tmp_path, "HEAD")

    c.base_sha = commit(files)
    changed = apply(files, d["correct"], c.source)
    head = commit(
        {
            **changed,
            "docs/change.md": b"changed",
            "test_existing.py": b"from cart import total\n\ndef test_duplicate():\n    assert total(['A','A'])==900\n",
        }
    )
    return c, head, commit


def test_mixed_gate(branch, tmp_path):
    c, head, commit = branch
    info = review.plan(c, tmp_path, head)
    assert info["ready"] and {p["role"] for p in info["paths"]} == {
        "production",
        "documentation",
        "author-test",
    }
    files = snapshot(c, tmp_path)
    result = apply(files, review.scoped(c, tmp_path, files, info), c.source)
    assert result["test_existing.py"] == files["test_existing.py"]
    assert result["cart.py"] == git(tmp_path, "show", head + ":cart.py")
    bad = commit({"conftest.py": b"raise RuntimeError"})
    unsafe = review.plan(c, tmp_path, bad)
    assert not unsafe["ready"]
    with pytest.raises(Blocked, match="conftest"):
        review.scoped(c, tmp_path, files, unsafe)


def test_no_silent_omissions():
    c, _, _ = fixture("coupons")
    for path in (
        "src/other.py",
        "pyproject.toml",
        "tests/conftest.py",
        ".github/ci.yml",
        "tests/helper.py",
    ):
        assert review.classify(c, path, "M", "100644", "100644") == "manual"
    for status, new in [("D", "000000"), ("A", "120000"), ("M", "100755")]:
        assert review.classify(c, "test_deleted.py", status, "100644", new) == "manual"


def test_stale_head(tmp_path, branch, monkeypatch):
    c, head, _ = branch
    monkeypatch.setattr(review, "github", lambda _: (c.base_sha, c.base_sha))
    with pytest.raises(Blocked, match="head changed"):
        review.pin(c, tmp_path, None, head, "owner/repo#1")


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="requires Docker")
def test_mixed_docker(tmp_path, branch, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "journal"))
    case, head, _ = branch
    r = review.run(case, tmp_path, head, author=["test_existing.py::test_duplicate"])
    assert r["decision"] == "VERIFIED_FOR_SCOPE"
    assert r["review"]["author"][0]["outcome"] == "ASSERTION_NOW_PASSES"
    replay = engine.rerun(engine.stored(r["run_id"]), tmp_path, None, False)
    assert replay["rows"] == r["rows"]
    assert replay["review"]["paths"] == r["review"]["paths"]
    assert "author" not in replay["review"]
    # A caller providing the exact production patch must retain the same exclusions.
    patch = review.scoped(case, tmp_path, snapshot(case, tmp_path), r["review"])
    explicit = engine.rerun(engine.stored(r["run_id"]), tmp_path, patch, False)
    assert explicit["review"] == replay["review"]
    with pytest.raises(Blocked, match="exact original patch"):
        engine.rerun(engine.stored(r["run_id"]), tmp_path, b"unrelated", False)


def test_challenge_tournament_and_export(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "journal"))
    case, files, patches = fixture("coupons")
    case = challenge(case, "distinct", "repeat", 1)
    results = [
        engine.run(case, files, patch=patches[p], local=True, label=p)
        for p in ("first-code", "correct", "alternative")
    ]
    assert [r["decision"] for r in results] == [
        "CHANGES_REQUIRED",
        "VERIFIED_FOR_SCOPE",
        "VERIFIED_FOR_SCOPE",
    ]
    assert evidence.differences(results)[0]["input"]["args"] == [["A", "B", "B"]]
    assert evidence.differences(results[1:]) == []
    ids = [r["run_id"] for r in results]
    assert "distinguish" in gallery.render(ids, "Alternatives", "")
    out = tmp_path / "test_saved.py"
    evidence.export_test(ids[0], "repeat_1", out)
    with pytest.raises(FileExistsError):
        evidence.export_test(ids[0], "repeat_1", out)
    saved = evidence.recall(fixture("coupons")[0], ids[0], "repeat_1")
    assert saved.checks[-1].role == "preserve"
    for patch, want in [(None, 1), ("first-code", 1), ("correct", 0), ("alternative", 0)]:
        materialize(tmp_path, apply(files, patches[patch], case.source) if patch else files)
        result = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-q", out.name],
            cwd=tmp_path,
            env={
                **os.environ,
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            },
            capture_output=True,
            timeout=90,
        )
        assert result.returncode == want, result.stdout
        if want:
            assert b"reprova: expected output" in result.stdout
