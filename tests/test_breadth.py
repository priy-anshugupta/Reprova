import json
import runpy
from pathlib import Path

import pytest

from reprova.domain import digest
from reprova.requirements import expand

ROOT = Path(__file__).resolve().parents[1] / "benchmarks" / "breadth"


@pytest.mark.parametrize("name", ["first-interpretations", "interpretations", "holdout"])
def test_interpretation_artifacts(name):
    data = json.loads((ROOT / (name + ".json")).read_bytes())
    for method in ("agent", "rules"):
        values = data["rows"]
        result = data["summary"][method]
        for row in values:
            assert row[method]["report_hash"] == digest(row["report"].encode())
            if row["label"]:
                assert expand(row["report"], row["label"])
        answers = [r for r in values if r[method]["rule"]]
        assert result["abstentions"] == len(values) - len(answers)
        assert result["correct"] == sum(r[method]["rule"] == r["label"] for r in answers)
        assert result["wrong"] == len(answers) - result["correct"]


@pytest.mark.parametrize("name", ["comparison", "deep"])
def test_comparison_artifacts(name):
    data = json.loads((ROOT / (name + ".json")).read_bytes())
    assert len(data["results"]) == 35
    for group, totals in data["summary"].items():
        items = [v for k, v in data["results"].items() if k.endswith("_" + group)]
        assert len(items) == 7
        for method in ("examples", "same_inputs", "hypothesis"):
            assert totals[method] == sum(v[method] for v in items)
        for item in items:
            assert bool(item["counterexamples"]) == (item["status"] == "INCOMPLETE_FIX")
            assert totals[item["status"]] == sum(v["status"] == item["status"] for v in items)
            if group != "unchanged":
                assert item["same_inputs"] == bool(item["counterexamples"])


def test_recompute_breadth():
    prior = runpy.run_path(str(ROOT / "collect.py"))["prior"]
    evaluate = runpy.run_path(str(ROOT / "score.py"))["evaluate"]
    pins = json.loads((ROOT / "pins.json").read_bytes())["items"]
    ids, heads = prior()
    assert len(pins) == len({i["head"] for i in pins}) == 130
    assert len({i["project"] for i in pins}) == 13
    assert not any((i["project"], i["number"]) in ids or i["head"] in heads for i in pins)
    evidence = json.loads((ROOT / "measured.json").read_bytes())
    assert evaluate(evidence) == json.loads((ROOT / "results.json").read_bytes())
    evidence["rows"][0]["key"] = "stale"
    with pytest.raises(ValueError, match="mismatch"):
        evaluate(evidence)


def test_trial_feedback():
    summarize = runpy.run_path(str(ROOT.parents[1] / "scripts" / "field_results.py"))["summarize"]
    trial = dict(
        id="abcdef123456",
        commit="a" * 40,
        installed=True,
        finished=True,
        decision="unsure",
        minutes=12,
        kept_test=False,
        reused=False,
        consent=True,
    )
    assert summarize([])["median_minutes_finished"] is None
    assert summarize([trial])["participants"] == 1
    for records in ([trial, trial], [dict(trial, consent=False)], [dict(trial, name="personal")]):
        with pytest.raises(ValueError):
            summarize(records)
