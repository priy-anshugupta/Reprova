import ast
import json
from types import SimpleNamespace

import pytest

from reprova import draft, engine
from reprova.analysis import evaluate, expand, mutants, strength
from reprova.demo import fixture
from reprova.domain import Blocked, canonical, digest
from reprova.trees import hashes


def test_repeat():
    c, _, _ = fixture("coupons")
    other = expand(c, "distinct", "repeat")
    assert len(other.checks) == 8
    assert all(x.expected == 850 for x in other.checks[5:])
    assert len(expand(c, "distinct", "permute").checks) == 6
    with pytest.raises(ValueError):
        expand(c, "single", "repeat")


def test_mutations():
    source = b"def price(n):\n    return n-1 if n>1 else n\n"
    changes = list(mutants(source))
    assert len(changes) == 2
    for info, body in changes:
        ast.parse(body)
        assert body != source and digest(body) == info["digest"]


def test_unapproved_draft_cannot_run():
    c, f, _ = fixture("defaults")
    c.proposal = digest(canonical(hashes(f)))
    with pytest.raises(Blocked, match="Review"):
        engine.run(c, f)
    with pytest.raises(Blocked):
        strength(c, f, None, True, 3)
    c.approved = True
    f["events.py"] += b"\n"
    with pytest.raises(Blocked, match="source changed"):
        engine.run(c, f)


def test_draft_retry(monkeypatch):
    c, f, _ = fixture("coupons")
    answer = {}
    for idx, key in enumerate(("control", "primary", "companion")):
        answer[key] = c.checks[idx].model_dump(exclude_unset=True)
    prompts = []

    class Fake:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, path):
            self.response = {"models": [dict(name="offline", digest="example")]}
            return self

        def post(self, path, **kwargs):
            prompts.append(kwargs["json"]["prompt"])
            self.response = {"response": json.dumps(answer if len(prompts) == 2 else {})}
            return self

        def raise_for_status(self):
            return self

        def json(self):
            return self.response

    monkeypatch.setattr(draft.httpx, "Client", lambda **kw: Fake())
    case, receipt = draft.propose({"cart.py": f["cart.py"]}, c.issue, "offline")
    assert receipt["attempts"] == 2 and case.checks[0].observed == 800
    assert all("correct.diff" not in p for p in prompts)
    assert all("text" not in s for s in receipt["context"]["snippets"])


def test_atlas_spans(monkeypatch):
    monkeypatch.setattr(draft.shutil, "which", lambda x: "codeatlas")

    def invoke(args, **kwargs):
        data = (
            dict(state="enabled", fresh=True, indexed=True, root=str(kwargs["cwd"]))
            if args[1] == "status"
            else {
                "stale_sources": 0,
                "blocks": [
                    dict(
                        file="cart.py",
                        lines=[1, 3],
                        source_ranges=[[1, 1], [3, 3]],
                        source="excerpt",
                    )
                ],
            }
        )
        return SimpleNamespace(returncode=0, stdout=json.dumps(data).encode())

    monkeypatch.setattr(draft.subprocess, "run", invoke)
    result = draft.context({"cart.py": b"one\nomitted\nthree\n"}, "cart", "atlas")
    assert [s["text"] for s in result["snippets"]] == ["one\n", "three\n"]


def test_eval_keeps_blocked(tmp_path):
    path = tmp_path / "cases.jsonl"
    path.write_text(json.dumps(dict(case="missing.json", patch="missing.diff", label="incorrect")))
    result = evaluate(path, True)
    assert result["counts"]["incorrect"] == dict(total=1, accepted=0, rejected=0, unresolved=1)


def test_mutation_does_not_reject_reference(monkeypatch):
    c, f, d = fixture("coupons")

    def fake_trial(case, files, nodes, backend):
        return {"example": {"status": "FAIL" if b"1000 +" in files["cart.py"] else "PASS"}}

    monkeypatch.setattr("reprova.analysis.trial", fake_trial)
    result = strength(c, f, d["correct"], True, 1)
    assert result["advisory"] and result["killed"] == 1
