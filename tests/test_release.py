import json
from pathlib import Path

import httpx
import pytest

from reprova import study
from reprova.analysis import strength
from reprova.demo import fixture
from reprova.domain import Blocked
from reprova.followup import select
from reprova.intake import clarify
from reprova.publisher import send
from reprova.trees import impact


def test_clarify_versioned(tmp_path):
    out = tmp_path / "draft.json"
    with pytest.raises(Blocked, match="NEEDS_INFO"):
        clarify("Total returns 800", {}, out)
    answer = tmp_path / "draft.question.json"
    data = json.loads(answer.read_bytes())
    data["answer"] = "Should return 900"
    answer.write_text(json.dumps(data))
    assert "900" in clarify("Total returns 800", {}, out, answer)[0]
    with pytest.raises(Blocked):
        clarify("Different", {}, out, answer)
    with pytest.raises(Blocked):
        clarify("should pass\ndiff --git a/z b/z", {}, out)


def test_symbol_deltas():
    result = impact(
        {"f.py": b"def old(): return 1\ndef gone(): return 2"}, {"f.py": b"def new(): return 1\n"}
    )[0]
    assert result["possible_renames"] == {"old": "new"}
    assert result["removed"] == ["gone"]
    assert result["ranges"]["gone"]["candidate"] is None


def test_wider_selection():
    c, files, _ = fixture("coupons")
    files["test_other.py"] = b"def test_cart(): assert True"
    ranking = dict(tests=[dict(path="test_existing.py")], unlinked=["test_other.py"], warnings=[])
    checks = select(c, files, ranking)
    assert [x.node for x in checks] == ["test_other.py::test_cart"]


@pytest.mark.parametrize(
    "state,status",
    [
        ("new", "SUPERSEDED"),
        ("denied", "NO_ACCESS"),
        ("ready", "PUBLISHED"),
        ("duplicate", "ALREADY_REPORTED"),
    ],
)
def test_github(state, status):
    calls = []

    def route(request):
        calls.append(request.method)
        if request.method == "POST":
            assert json.loads(request.content)["head_sha"] == "head"
            return httpx.Response(403 if state == "denied" else 201, json={"head_sha": "head"})
        if "/pulls/" in request.url.path:
            return httpx.Response(
                200,
                json=dict(
                    state="open",
                    base=dict(sha="target"),
                    head=dict(sha="other" if state == "new" else "head"),
                ),
            )
        return httpx.Response(
            200,
            json=dict(
                check_runs=[dict(external_id="id", head_sha="head")] if state == "duplicate" else []
            ),
        )

    with httpx.Client(
        base_url="https://api.github.com", transport=httpx.MockTransport(route)
    ) as client:
        assert (
            send(client, "example/repo", 1, "target", dict(head_sha="head", external_id="id"))
            == status
        )
    assert calls.count("POST") == int(state in ("denied", "ready"))


def test_mutation_denominator(monkeypatch):
    c, f, d = fixture("coupons")
    count = iter(["PASS", "FAIL", "timeout"])

    def fake(*args):
        value = next(count)
        if value == "timeout":
            raise Blocked("timeout")
        return {"example": {"status": value}}

    monkeypatch.setattr("reprova.analysis.trial", fake)
    monkeypatch.setattr(
        "reprova.analysis.mutants", lambda raw: [(dict(digest=str(i)), raw) for i in range(3)]
    )
    result = strength(c, f, d["correct"], True, 3, {"0": "equivalent on all approved inputs"})
    assert result["fraction"] == 0.5 and result["eligible"] == 2 and result["unresolved"] == 1


def assignment(key, label):
    return study.Assignment(
        issue="i",
        patch=key * 64,
        arm="S3",
        reviewers={"r1": label, "r2": label},
        baseline_passed=True,
        baseline_evidence="record",
        run_id=key,
        confirmed_checks=["distinct"],
    )


def test_accounting(monkeypatch):
    good, bad = assignment("a", "correct"), assignment("b", "incorrect")
    unknown = assignment("c", "unsure")

    def read(k):
        if k == "a":
            raise Blocked("no bundle")
        return dict(
            patch=k * 64,
            backend=dict(kind="docker"),
            base="base",
            seal="seal",
            decision="CHANGES_REQUIRED",
            rows=[dict(id="distinct", finding="REGRESSION")],
        )

    monkeypatch.setattr(study, "read", read)
    report = study.analyze([good, bad, unknown])
    assert report["labels"]["unscored"] == 1
    score = report["scores"]["S3"]
    assert score["abstained_correct"]["rate"] == 1 and score["detection"]["rate"] == 1
    bad.confirmed_checks = []
    assert study.analyze([good, bad])["scores"]["S3"]["detection"]["rate"] == 0
    with pytest.raises(ValueError):
        study.analyze([good, good])


def test_fixture_gate():
    path = Path(__file__).parents[1] / "docs/examples/release.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 8 and all(row["passed"] for row in rows)
    assert sum("replay" in r for r in rows) == 5


def test_v2_fixture_gate():
    import runpy

    root = Path(__file__).parents[1]
    expected = runpy.run_path(str(root / "benchmarks/release.py"))["EXPECTED"]
    rows = [
        json.loads(line)
        for line in (root / "docs/examples/release-v2.jsonl").read_text().splitlines()
    ]
    assert len(rows) == sum(map(len, expected.values()))
    assert len({r["run_id"] for r in rows}) == len(rows)
    for name, variants in expected.items():
        assert variants.keys() == fixture(name)[2].keys()
        for change, findings in variants.items():
            (row,) = [r for r in rows if (r["case"], r["change"]) == (name, change)]
            assert row["runner"] == "docker" and row["passed"]
            assert row["expected"] == row["findings"] == findings
            assert row["decision"] == ("CHANGES_REQUIRED" if findings else "VERIFIED_FOR_SCOPE")
            assert bool(row.get("replay")) == bool(findings)


def test_drift_retries_once(monkeypatch):
    from reprova import draft

    calls = []

    def scan(files, issue):
        calls.append(issue)
        if len(calls) == 1:
            raise draft.StaleIndex("Stale CodeAtlas index")
        return draft.parse_packet(
            files,
            {"stale_sources": 0, "blocks": [{"file": "cart.py", "lines": [1, 1], "source": "x=1"}]},
        )

    monkeypatch.setattr(draft, "atlas", scan)
    assert draft.context({"cart.py": b"x=1"}, "test", "atlas")["used"] == "atlas"
    assert len(calls) == 2


def test_mutant_followup(monkeypatch):
    from reprova.properties import Domain

    case, files, patches = fixture("coupons")
    domain = Domain.model_validate_json(
        (Path(__file__).parents[1] / "benchmarks/coupons.json").read_bytes()
    )

    def trial(c, tree, nodes, backend):
        mutant = b"1000 +" in tree["cart.py"]
        return {k: dict(status="FAIL" if mutant and k == "sequence_1" else "PASS") for k in nodes}

    monkeypatch.setattr("reprova.analysis.trial", trial)
    result = strength(case, files, patches["correct"], True, 1, domain=domain)
    assert result["mutations"][0]["outcome"] == "survived"
    assert result["mutations"][0]["followup"][0]["check"] == "sequence_1"


def test_preflight_failure(monkeypatch):
    from reprova import intake

    monkeypatch.setattr(intake, "runtime", lambda *args: {})
    monkeypatch.setattr(
        intake, "execute", lambda *args: dict(errors=["dependency unavailable"], exit=1, events=[])
    )
    with pytest.raises(Blocked, match="ENV_BLOCKED"):
        intake.probe({"cart.py": b"import unavailable"}, "reprova-runner:local")
