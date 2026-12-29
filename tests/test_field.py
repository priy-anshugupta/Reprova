import json
import threading
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reprova import engine
from reprova.cli import app
from reprova.demo import fixture
from reprova.domain import Blocked, Case, canonical
from reprova.edges import proposals, unanswered

NATURAL = Path(__file__).resolve().parents[1] / "benchmarks/natural"


def fees():
    return Case(
        id="fees",
        issue="Clamp negative fees to zero",
        files=["fees.py"],
        source=["fees.py"],
        checks=[
            dict(
                id="primary",
                role="primary",
                call="fees.fee",
                rule="Floor",
                args=[-1],
                expected=0,
                observed=-1,
            ),
            dict(
                id="control", role="control", call="fees.fee", rule="Control", args=[1], expected=1
            ),
        ],
    )


def test_auto_init_requires_explicit_acceptance(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "fees.py").write_text("def fee(n): return n\n")
    runner = CliRunner()
    result = runner.invoke(
        app, ["init", "--auto"], input="\nClamp negative fees to zero\n[-1]\n-1\n0\n[1]\n1\nn\ny\n"
    )
    assert result.exit_code == 0, result.output
    assert "[-2]" in result.output
    case = Case.load(Path("reprova.json"))
    assert len(case.checks) == 2
    preview = runner.invoke(app, ["challenge", "--auto", "--budget", "1"])
    assert json.loads(preview.stdout)["suggestions"][0]["args"] == [-2]
    save = runner.invoke(app, ["challenge", "--auto", "--out", "extra.json"])
    assert save.exit_code == 0, save.output
    extended = Case.load(Path("extra.json"))
    assert extended.proposal and not extended.approved
    with pytest.raises(Blocked, match="approved"):
        engine.prepare(extended, {})


def test_automatic_examples():
    c = fees()
    items = proposals(c)
    assert [(v.args, v.expected) for v in items] == [([-2], 0), ([0], 0), ([2], 2)]
    assert items == proposals(c) and len(c.checks) == 2
    c.issue = "Allow ages of at least 18"
    c.checks[0].args, c.checks[0].expected = [18], True
    c.checks[1].args, c.checks[1].expected = [16], False
    assert [(v.args, v.expected) for v in proposals(c, 2)] == [([17], False), ([19], True)]
    c.checks[1].expected = True
    with pytest.raises(Blocked, match="contradicts"):
        proposals(c)
    c.issue = "Do not require ages of at least 18"
    assert not proposals(c)
    assert all("expected" not in x for x in unanswered(c))
    assert proposals(fixture("coupons")[0], 1)[0].args == [["A", "B", "B"]]


def test_unanswered_preserves_other_arguments():
    case = fees()
    case.checks[0].args = [1, "a"]
    options = unanswered(case, 10)
    assert not proposals(case)
    assert len(options) == len({canonical(x["args"]) for x in options})
    assert all(
        sum(x != y for x, y in zip(row["args"], [1, "a"], strict=True)) == 1 for row in options
    )


def test_parallel_repeats_preserve_trial_order_and_barrier(tmp_path, monkeypatch):
    case, files, patches = fixture("coupons")
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path))
    monkeypatch.setenv("REPROVA_JOBS", "3")
    monkeypatch.setattr(engine, "runtime", lambda *_: dict(kind="docker", image="fixture"))
    gate = threading.Barrier(3, timeout=10)
    completed = []

    def fake(c, tree, nodes, backend):
        gate.wait()
        completed.append(True)
        return {
            k: dict(status="PASS", phases=[dict(duration=0, first=next(iter(nodes)))])
            for k in nodes
        }

    def change():
        assert len(completed) == 3
        return patches["correct"]

    monkeypatch.setattr(engine, "trial", fake)
    result = engine.run(case, files, patch=change)
    assert len(completed) == 6
    assert result["timing"]["parallel_trials"] == 3
    saved = json.loads((engine.stored(result["run_id"]) / "runs.json").read_bytes())
    for group in saved.values():
        assert [r["empty"]["phases"][0]["first"] for r in group] == ["empty", "single", "empty"]


@pytest.mark.parametrize("number", [1555, 1504])
def test_natural_evidence(number):
    results = json.loads((NATURAL / f"{number}-cases.json").read_bytes())
    runs = json.loads((NATURAL / f"{number}-ci.json").read_bytes())
    first, second = results["earlier"], results["later"]
    assert len(runs) == 5 and all(
        r["conclusion"] == "success" and r["head_sha"] == first["review"]["head"] for r in runs
    )
    assert len(next(r for r in runs if r["name"] == "Test")["jobs"]) == 55
    assert first["seal"] == second["seal"] and first["patch"] != second["patch"]
    assert first["reproduction"] == second["reproduction"] == "REPRODUCED"
    assert [r["candidate"] for r in first["rows"]] == ["PASS", "PASS", "FAIL"]
    assert first["rows"][2]["finding"] == "PARTIAL_FIX"
    assert second["decision"] == "VERIFIED_FOR_SCOPE"
