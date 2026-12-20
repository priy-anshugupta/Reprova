import json
from pathlib import Path

import pytest

from reprova import engine, gallery
from reprova.demo import fixture
from reprova.domain import Blocked
from reprova.draft import context
from reprova.retrieval import Span


def test_atlas_accounting():
    root = Path(__file__).parents[1] / "docs/examples/atlas"
    rows = [json.loads(line) for line in (root / "decisions.jsonl").read_bytes().splitlines()]
    assert len(rows) == 21
    assert len({r["scenario"] for r in rows}) == 7
    assert len({r["seal"] for r in rows}) == 7
    assert sum(r["decision"] == "VERIFIED_FOR_SCOPE" for r in rows) == 7
    assert sum("replay" in r for r in rows) == 14
    assert all(r["upstream_passed"] and r["passed"] for r in rows)
    html = (root / "index.html").read_text(encoding="utf8")
    assert html.count("<article>") == 7
    assert all(r["run_id"] in html for r in rows)


def test_dunder_and_hybrid(monkeypatch):
    files = {"a.py": b"x = all([])", "b.py": b"__all__ = ['example']"}
    assert context(files, "__all__")["snippets"][0]["path"] == "b.py"
    monkeypatch.setattr("reprova.draft.atlas", lambda *_: ([Span("a.py", 1, 1, "atlas")], {}))
    ctx = context(files, "__all__", "hybrid")
    assert ctx["used"] == "hybrid"
    assert [s["path"] for s in ctx["snippets"]] == ["b.py", "a.py"]
    monkeypatch.setattr("reprova.draft.atlas", lambda *_: ([], {}))
    with pytest.raises(Blocked):
        context(files, "__all__", "hybrid")
    assert context(files, "__all__", "hybrid", True)["used"] == "lexical"


def test_gallery_and_purge(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path))
    case, files, _ = fixture("coupons")
    monkeypatch.setattr(
        engine, "trial", lambda *_: {c.id: {"status": "PASS", "phases": []} for c in case.checks}
    )
    row = engine.run(case, files, local=True)
    token = row["run_id"]
    html = gallery.render([token], "<script>unsafe()</script>")
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert not engine.purge(token)["deleted"]
    assert engine.stored(token).exists()
    assert engine.purge(token, True)["deleted"]
    assert not (tmp_path / token).exists() and not engine.history()
    with pytest.raises(ValueError):
        engine.purge("../invalid", True)


def test_failed_comparison_keeps_base(monkeypatch, tmp_path):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path))
    case, files, _ = fixture("coupons")
    monkeypatch.setattr(
        engine, "trial", lambda *_: {c.id: {"status": "PASS", "phases": []} for c in case.checks}
    )
    with pytest.raises(Blocked):
        engine.run(case, files, local=True, patch=b"")
    record = json.loads(next(tmp_path.glob("*.blocked.json")).read_bytes())
    assert len(record["attempts"]) == 3 and record["stage"] == "comparison"
    assert not engine.history()
