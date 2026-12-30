"""Only the same probe reaching the edit may earn a repeatable detection."""

import importlib.util
import json
from pathlib import Path

from pytest import raises

SPEC = importlib.util.spec_from_file_location(
    "targeted_scoring", Path(__file__).resolve().parents[1] / "benchmarks/targeted/score.py"
)
score = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(score)


def test_stored_evidence_recomputes_without_network():
    folder = Path(__file__).resolve().parents[1] / "benchmarks/targeted"

    def load(name):
        return json.loads((folder / name).read_bytes())

    lock = load("cohort.json")
    prior = load("../blind/evidence/frozen.json")
    assert not {r["head"] for r in prior}.intersection(r["head"] for r in lock["items"])
    assert not {(r["project"], r["number"]) for r in prior}.intersection(
        (r["project"], r["number"]) for r in lock["items"]
    )
    results = score.score(lock, load("measured.json"))
    assert results == load("results.json")
    assert results["summary"]["fixed"]["detected"] == 0
    assert results["summary"]["issue"]["head_detected"] == 21


def sample(value, line):
    return {
        "checks": {
            "probe": {"status": "FAIL", "value": value, "hits": {"x.py": [line]} if line else {}},
            "control": {"status": "PASS", "value": "constant", "hits": {"x.py": [2]}},
        }
    }


def test_unrelated_control_cannot_earn_coverage_for_changed_observation():
    pair = [sample("a", None), sample("b", None)]
    stats = score.score_arm(["probe", "control"], dict(pair=pair, repeat=pair))
    assert stats["both"] and not stats["detected"] and stats["uncovered_changes"] == 1


def test_repeat_must_hit_the_same_line_and_value():
    pair = [sample("a", None), sample("b", 3)]
    with raises(ValueError, match="Missing"):
        score.score_arm(["probe"], dict(pair=pair))
    stats = score.score_arm(["probe"], dict(pair=pair, repeat=[sample("a", None), sample("b", 4)]))
    assert not stats["detected"]
    stats = score.score_arm(["probe"], dict(pair=pair, repeat=[sample("a", None), sample("c", 3)]))
    assert stats["unstable"] == 1 and not stats["detected"]
    stats = score.score_arm(["probe"], dict(pair=pair, repeat=pair))
    assert stats["head_detected"] and not stats["both_detected"]


def test_original_deleted_lines_and_empty_arm_are_separate():
    pair = [sample("a", 2), sample("b", None)]
    stats = score.score_arm(["probe"], dict(pair=pair, repeat=pair))
    assert stats["detected"] and not stats["head_detected"]
    assert not score.score_arm([], dict(pair=pair, repeat=pair))["detected"]
    pair[0]["checks"]["probe"]["status"] = "INVALID"
    assert score.score_arm(["probe"], dict(pair=pair, repeat=pair))["invalid"] == 1
