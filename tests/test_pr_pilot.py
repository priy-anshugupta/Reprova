"""Recalculate the published pilot from its compact evidence without GitHub, Docker or Ollama."""

import importlib
import json
from pathlib import Path

import pytest

from reprova.domain import canonical, digest

PILOT = Path(__file__).resolve().parents[1] / "benchmarks" / "pr_pilot"


@pytest.fixture
def results():
    return json.loads((PILOT / "results.json").read_bytes())


def test_pr_pins_and_comparisons(results):
    cases = results["cases"]
    pins = json.loads((PILOT / "pins.json").read_bytes())
    assert cases.keys() == pins.keys()
    assert sum(c["original"]["live"] for c in cases.values()) == 5
    for n, item in cases.items():
        assert pins[n].items() <= item.items()
        original = item["original"]
        assert original["live"] == (item["state"] == "open")
        assert original["review"]["head"] == item["head"]
        assert original["review"]["base"] == item["base"]
        assert original["reproduction"] == "REPRODUCED"
        assert original["attempts"] == 3 and original["backend"]["kind"] == "docker"
        assert original["rows"][0]["base"] == "FAIL"
        if n == "393":
            assert original["decision"] == "CHANGES_REQUIRED"
            assert "weak" not in item
            continue
        weak = item["weak"]
        assert original["decision"] == "VERIFIED_FOR_SCOPE"
        assert weak["seal"] == original["seal"] and weak["patch"] != original["patch"]
        assert weak["attempts"] == 3
        assert all(check["candidate"] == "PASS" for check in weak["rows"][:2])
        assert item["exposing"] == [
            i for i, row in enumerate(weak["rows"][2:]) if row["candidate"] == "FAIL"
        ]


def test_pilot_rescore(results, monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(PILOT))
    report = importlib.import_module("report")
    cases = results["cases"]

    def read(n, mode):
        return cases[str(n)]["original" if mode == "head" else "weak"]

    monkeypatch.setattr(report, "read", read)
    monkeypatch.setattr(report, "ROOT", tmp_path)
    for n, case in cases.items():
        if "author" in case:
            (tmp_path / f"author-{n}.json").write_bytes(canonical(case["author"]))
    for study in (results, results["reordered"]):
        choices = {int(n): item["choices"] for n, item in study["cases"].items()}
        assert digest(canonical(list(choices.values()))) == study["selection_digest"]
        data = report.evaluate(choices)
        assert report.metrics(data) == study["metrics"]
        for n, item in data.items():
            saved = study["cases"][str(n)]
            assert saved["selected"] == item["selected"]
            assert saved.get("caught") == item.get("caught")
            assert saved["choices"]["digest"] == cases[str(n)]["choices"]["digest"]
        study["cases"] = data
    text = (PILOT / "results.md").read_text(encoding="utf8")
    assert text.startswith(report.render(results["cases"], results["metrics"]))
    assert text.endswith(report.author_comparison(results))
    choices[1408]["reviewer"]["selected"] = [0, 0]
    with pytest.raises(ValueError, match="Selected IDs"):
        report.evaluate(choices)


def test_lexer_independent_confirmation(results):
    case = results["cases"]["393"]
    primary = case["original"]["rows"][0]
    assert (primary["before"], primary["actual"], primary["expected"]) == (2, 6, 7)
    evidence = json.loads((PILOT / "upstream.json").read_bytes())
    for revision in ("base", "head"):
        run = evidence[revision]
        assert run["sha"] == case[revision] and run["repeats"] == 3
        assert run["image"] == case["original"]["backend"]["image"]
        assert len(run["failures"]) == 3
        assert all(f["exception"] == "AssertionError" for f in run["failures"].values())
