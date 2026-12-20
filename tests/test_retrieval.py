import json
from contextlib import contextmanager
from types import SimpleNamespace

import httpx
import pytest

from reprova import draft, impact
from reprova.domain import Blocked, digest
from reprova.publisher import send
from reprova.retrieval import parse_packet

FILES = {"cart.py": b"one\r\ntwo\r\nthree\r\nfour\r\nfive\r\n"}


def test_adaptive_search_prioritizes_named_operation_and_test():
    files = {
        "cart.py": b"def total(value, fee):\n    return value + fee\n",
        "tests/test_cart.py": b"@fixture\ndef test_sum():\n    assert total(2, 1) == 3\n",
    }
    result = draft.context(files, "total fee", adaptive=True)
    assert result["roles_covered"] == ["operation", "test_call"]
    assert result["snippets"][1]["text"].startswith("@fixture")
    assert result["characters"] == sum(len(v) for v in files.values())
    assert draft.context(files, "total fee")["roles_covered"] == []


def test_adaptive_search_skips_nested_scope_and_bad_syntax():
    files = {
        "cart.py": b"def total():\n    def nested():\n        return 5\n",
        "test_cart.py": b"def total(",
    }
    result = draft.context(files, "total", adaptive=True)
    assert not result["roles_covered"]


def test_provider_followups_share_adaptive_budget(monkeypatch):
    files = {"cart.py": b"def total():\n    return 1\n\n# extra\n"}
    provider(
        monkeypatch,
        [
            dict(
                stale_sources=0,
                blocks=[dict(file="cart.py", lines=[1, 1], source="x")],
                read_next=[dict(file="cart.py", lines=[2, 2]), dict(file="cart.py", lines=[4, 4])],
            )
        ],
    )
    result = draft.context(files, "total", "atlas", adaptive=True)
    assert result["roles_covered"] == ["read_next"]


def packet(**extra):
    return dict(
        stale_sources=0,
        blocks=[
            dict(
                file="cart.py",
                lines=[1, 3],
                source_ranges=[[1, 1], [3, 3]],
                source="provider text",
                role="definition",
                symbol="cart.total",
                truncated=True,
            )
        ],
        **extra,
    )


def provider(monkeypatch, responses, state="enabled", change=False):
    history = []

    def invoke(args, cwd, **kwargs):
        history.append(args[1])
        if args[1] == "status":
            data = dict(state=state, indexed=True, fresh=True, root=str(cwd))
        elif args[1] == "task":
            if change:
                (cwd / "other.py").write_bytes(b"modified")
            data = responses.pop(0)
        else:
            data = {}
        return SimpleNamespace(returncode=0, stdout=json.dumps(data).encode())

    monkeypatch.setattr(draft.shutil, "which", lambda _: "codeatlas")
    monkeypatch.setattr(draft.subprocess, "run", invoke)
    return history


def test_recovers_stale_packet_and_records_local_provenance(monkeypatch):
    history = provider(
        monkeypatch,
        [
            {"stale_sources": 1},
            packet(
                confidence="medium",
                sufficient=False,
                budget={"used_est": 450},
                read_next=[dict(file="cart.py", lines=[i, i]) for i in (2, 4, 5)],
            ),
        ],
    )
    result = draft.context(FILES, "total", "atlas")
    assert history == ["init", "status", "task"] * 2
    assert result["atlas_attempts"] == 2
    assert result["status"] == "PARTIAL"
    assert "followup_limit" in result["unresolved"]
    assert result["atlas"]["estimated_tokens"] == 450
    assert result["atlas"]["followups"] == 2
    assert "provider text" not in json.dumps(result)
    assert sorted(s["start"] for s in result["snippets"]) == [1, 2, 3, 4]
    for s in result["snippets"]:
        assert s["file_digest"] == digest(FILES["cart.py"])
        assert s["digest"] == digest(s["text"].encode())
        assert "\r" not in s["text"]


def test_stale_retry_is_bounded(monkeypatch):
    history = provider(monkeypatch, [{"stale_sources": 1}] * 2)
    result = draft.context(FILES, "one", "hybrid", fallback=True)
    assert history.count("task") == 2
    assert result["requested"] == "hybrid" and result["used"] == "lexical"
    assert result["status"] == "PARTIAL" and "Stale" in result["warning"]


@pytest.mark.parametrize(
    "bad", [[[0, 1]], [[True, 2]], [[1, 2], [2, 3]], [[1, 4]], [[3, 3], [1, 1]], []]
)
def test_invalid_ranges_are_rejected(bad):
    data = packet()
    data["blocks"][0]["source_ranges"] = bad
    with pytest.raises(Blocked):
        parse_packet(FILES, data)


def test_no_unapproved_followup(monkeypatch):
    provider(monkeypatch, [packet(read_next=[dict(file="../other.py", lines=[1, 1])])])
    with pytest.raises(Blocked, match="Unknown"):
        draft.context(FILES, "cart", "atlas")


def test_paused_or_changed_source_blocks_retrieval(monkeypatch):
    history = provider(monkeypatch, [], state="paused")
    with pytest.raises(Blocked, match="workspace"):
        draft.context(FILES, "cart", "atlas")
    assert "task" not in history
    provider(monkeypatch, [packet()], change=True)
    with pytest.raises(Blocked, match="Changed"):
        draft.context({**FILES, "other.py": b"original"}, "cart", "atlas")


def test_keyword_binding_does_not_execute_defaults():
    targets = draft.signatures({"pkg/__init__.py": b"def f(a, /, b=unsafe(), *, c, d=None): pass"})

    def check(args, **kwargs):
        return SimpleNamespace(call="pkg.f", args=args, kwargs=kwargs)

    draft.validate_inputs([check([1], c=2)], targets)
    for bad in [check([1]), check([], a=1, c=2), check([1, 2, 3], c=2), check([1], c=2, e=3)]:
        with pytest.raises(ValueError, match="Invalid arguments"):
            draft.validate_inputs([bad], targets)
    with pytest.raises(ValueError, match="different inputs"):
        draft.validate_inputs([check([1, 2], c=3), check([1], b=2, c=3)], targets)


@pytest.mark.parametrize("stale,expected", [(False, "ALREADY_REPORTED"), (True, "SUPERSEDED")])
def test_check_on_later_page_is_not_republished(stale, expected):
    pages = []

    def route(request):
        assert request.method == "GET"
        if request.url.path.endswith("/pulls/3"):
            return httpx.Response(
                200,
                json={
                    "state": "open",
                    "head": {"sha": "other" if stale else "h"},
                    "base": {"sha": "b"},
                },
            )
        page = int(request.url.params["page"])
        pages.append(page)
        rows = [{}] * 100 if page == 1 else [dict(external_id="id", head_sha="h")]
        return httpx.Response(200, json=dict(check_runs=rows, total_count=101))

    with httpx.Client(
        base_url="https://api.github.com", transport=httpx.MockTransport(route)
    ) as client:
        assert (
            send(client, "example/repo", 3, "b", dict(head_sha="h", external_id="id")) == expected
        )
    assert pages == [1, 2]


def test_required_keyword_in_model_schema():
    functions = draft.signatures({"billing.py": b"def total(value, *, fee, tax=0): pass"})
    schema = draft.response_schema(functions)
    for check in schema["oneOf"][0]["properties"].values():
        assert "kwargs" in check["required"]
        assert check["properties"]["kwargs"]["required"] == ["fee"]
    functions.update(draft.signatures({"discount.py": b"def apply(value): pass"}))
    check = draft.response_schema(functions)["oneOf"][0]["properties"]["primary"]
    assert "kwargs" not in check["required"]


def test_impact_rebuilds_stale_index_once(monkeypatch):
    calls = []

    @contextmanager
    def index(files):
        calls.append(files)
        if len(calls) == 1:
            raise draft.StaleIndex("Stale CodeAtlas index")
        yield None, lambda *args: {"target": {"file": "cart.py"}, "tests": ["test_cart.py"]}

    monkeypatch.setattr(impact, "atlas_index", index)
    files = {**FILES, "test_cart.py": b""}
    assert impact.atlas_links(files, {"cart.py"}, {"test_cart.py"}) == {"test_cart.py"}
    assert len(calls) == 2


def test_invalid_packet_does_not_leak_source(monkeypatch):
    provider(monkeypatch, [{"error": "untrusted provider text"}])
    result = draft.context(FILES, "one", "atlas", fallback=True)
    assert "untrusted provider text" not in json.dumps(result)
    assert result["atlas_attempts"] == 1


def test_character_limit_is_reported():
    result = draft.context({"cart.py": b"def total(): pass\n" + b"x" * 10000}, "total")
    assert result["status"] == "PARTIAL"
    assert result["characters"] == len("def total(): pass\n")
    assert result["unresolved"] == ["character_limit"]


def test_incomplete_check_history_blocks_post():
    def route(request):
        assert request.method == "GET"
        return httpx.Response(200, json={"check_runs": [{}] * 100, "total_count": 1001})

    with httpx.Client(
        base_url="https://api.github.com", transport=httpx.MockTransport(route)
    ) as client:
        with pytest.raises(Blocked, match="history"):
            send(client, "example/repo", 3, "b", dict(head_sha="h", external_id="id"))
