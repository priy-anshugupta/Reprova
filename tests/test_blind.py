"""The unblinded compatibility corrections must not rewrite the first round."""

import json
from pathlib import Path

from reprova.domain import canonical, digest
from reprova.screen import paired, profile

EVIDENCE = Path(__file__).resolve().parents[1] / "benchmarks/blind/evidence"


def test_frozen_inventory_and_scores():
    frozen = (EVIDENCE / "frozen.json").read_bytes()
    pins = json.loads(frozen)
    raw = json.loads((EVIDENCE / "raw.json").read_bytes())
    scores = json.loads((EVIDENCE / "results.json").read_bytes())
    assert (
        digest(frozen)
        == raw["frozen"]
        == "157c903865871d20c91ef39b1aa2eece19a0bad5604ae8f5e5a4dbbc15250bfd"
    )
    assert len({(p["project"], p["number"]) for p in pins}) == 66
    for pin, result, row in zip(pins, raw["results"], scores["rows"], strict=True):
        assert row["pr"] == f"{pin['project']}#{pin['number']}"
        checks, _ = profile(pin["package"])
        assert digest(canonical([c.model_dump() for c in checks])) == pin["pool"]
        ids = {c.id for c in checks}
        assert result["base"]["tree"] != result["head"]["tree"]
        assert ids == set(result["base"]["checks"]) == set(result["head"]["checks"])
        pairs = paired(result["base"], result["head"], checks)
        for arm, metric in (("rule", "rule_hit"), ("selected", "agent_hit")):
            pair = set(pin["choice"][arm])
            assert len(pair) == 2 and pair <= ids
            assert row[metric] == any(
                r["finding"] in ("NEW_MISMATCH", "NOW_MATCHES") and r["id"] in pair for r in pairs
            )
