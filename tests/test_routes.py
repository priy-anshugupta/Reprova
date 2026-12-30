import json
import os
import runpy
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reprova import routes
from reprova._route_worker import sample
from reprova.call_graph import Graph
from reprova.cli import app
from reprova.domain import Blocked, canonical
from reprova.guidance import follow_up, generate
from reprova.reach import coordinates
from reprova.trees import git

FILES = {
    "src/shop/__init__.py": b"from .api import total as invoice\n",
    "src/shop/api.py": b"from .fees import _fee as cost\ndef total(amount):\n    return cost(amount)\n",
    "src/shop/fees.py": b"def _fee(x):\n    return x\n",
    "src/shop/unrelated.py": b"def total(amount):\n    return 0\n",
}
TESTS = {
    "tests/test_api.py": b"""from shop import invoice as compute
raise RuntimeError('test source must never run')
@pytest.mark.parametrize('amount,expected',[(37,0),(-18,0)])
def test_invoice(amount,expected):
    assert compute(amount)==expected
    compute(run_something())
"""
}
SCOPE = {"src/shop/fees.py": [2]}


def test_follows_aliases_reexports_and_private_callees():
    checks, info = routes.discover_routes(FILES, "src", SCOPE, {}, TESTS)
    assert checks and all(c.id.startswith("observe_route_") and c.expected is None for c in checks)
    assert [c.args[-1][0] for c in checks[:2]] == [[37], [-18]]
    assert info[checks[0].id] == dict(
        chain=["shop.api.total", "shop.fees._fee"], kind="function", source="tests/test_api.py"
    )
    assert all(c.args[0] == "shop.api" for c in checks)
    assert not generate(FILES, checks, [{("src/shop/fees.py", 2)}, set()])
    assert len(checks) <= 12
    reordered = dict(reversed(list(FILES.items())))
    assert routes.discover_routes(reordered, "src", SCOPE, {}, TESTS) == (checks, info)


def test_insertions_are_hints_only():
    raw = b"diff --git a/f.py b/f.py\n--- a/f.py\n+++ b/f.py\n@@ -1,0 +2,2 @@\n+    if x:\n+        return 2\n"
    hints = {}
    base, head = coordinates(raw, ["f.py"], hints)
    assert base == {} and head == {"f.py": [2, 3]} and hints == {"f.py": [1]}
    graph = Graph({"f.py": b"def fee(x):\n    return 0\n"}, ".")
    assert graph.routes(base, {}) == {}
    assert graph.routes(base, hints) == {"f.fee": ("f.fee",)}


def test_feedback_uses_valid_inputs_and_never_changes_route():
    files = {**FILES, "src/shop/fees.py": b"def _fee(x):\n    return 2 if x>73 else x\n"}
    checks, meta = routes.discover_routes(files, "src", SCOPE, {}, TESTS)
    rows = [dict(id=c.id, finding="INCONCLUSIVE") for c in checks]
    gaps = [{("src/shop/fees.py", 2)}, set()]
    assert follow_up(files, checks, rows, gaps, meta) == ([], {})
    rows[0]["finding"] = "STABLE"
    more, details = follow_up(files, checks, rows, gaps, meta)
    assert 1 <= len(more) <= 8
    assert any(c.args[6][0] == [74] for c in more)
    assert all(
        c.args[:6] == checks[0].args[:6] and details[c.id]["seed"] == checks[0].id for c in more
    )


def test_instances_extract_only_literal_construction_and_supported_calls():
    files = {
        "bill.py": b"""class Bill:
    def __init__(self, rate):
        self.rate=rate
    def _rate(self, n):
        return n*self.rate
    def cost(self,n):
        return self._rate(n)
"""
    }
    tests = {
        "test_bill.py": b"""from bill import Bill
def test_total():
    bill=Bill(4)
    assert bill.cost(19)==0
    assert Bill(rate=5).cost(21)==0
    assert Bill(open('something')).cost(42)==99
"""
    }
    probes, info = routes.discover_routes(files, ".", {"bill.py": [5]}, {}, tests)
    assert info[probes[0].id]["chain"] == ["bill.Bill.cost", "bill.Bill._rate"]
    assert probes[0].args[-2:] == [[[4], {}], [[19], {}]]
    assert probes[1].args[-2:] == [[[], {"rate": 5}], [[21], {}]]
    assert all(c.args[6][0] != [42] for c in probes)


def test_depth_cycles_budget_and_reserved_name():
    graph = Graph(
        {
            "x.py": b"""def _x(n): return y(n)
def y(n): return _x(n)
def z(n): return y(n)
def top(n): return z(n)
def outside(n): return top(n)
"""
        },
        ".",
    )
    assert set(graph.routes({"x.py": [1]}, {})) == {"x.y", "x.z", "x.top"}
    assert not graph.resolve("outside.sys")
    with pytest.raises(Blocked, match="Reserved"):
        routes.attach([{}, {"rv_discovered.py": b"unknown"}])
    with pytest.raises(Blocked, match="Reserved"):
        routes.attach([{}, {"src/rv_discovered.py": b"unknown"}])
    with pytest.raises(ValueError):
        routes.discover_routes({}, ".", {}, {}, {}, budget=17)
    few, _ = routes.discover_routes(FILES, "src", SCOPE, {}, TESTS, budget=2)
    assert len(few) == 2 and len({canonical(c.args) for c in few}) == 2


def test_iterator_sample_is_typed_and_bounded():
    assert sample(iter(range(1000000))) == ["iterator", True, list(range(12))]
    assert sample(iter([1, 2])) == ["iterator", False, [1, 2]]
    assert sample((1, 2)) != sample([1, 2])
    with pytest.raises(TypeError):
        sample(object())


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="needs Docker")
def test_automatic_discovers_unmodified_public_entrypoint(tmp_path):
    git(tmp_path, "init", "-qb", "main")

    def commit():
        git(tmp_path, "add", ".")
        git(
            tmp_path,
            "-c",
            "user.name=Replay",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "fixture",
        )
        return git(tmp_path, "rev-parse", "HEAD").decode().strip()

    for path, raw in {**FILES, **TESTS}.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    base = commit()
    (tmp_path / "src/shop/fees.py").write_bytes(b"def _fee(x):\n    return max(0,x)\n")
    (tmp_path / "tests/test_api.py").write_text(
        "from shop import invoice\ndef test_pr(): invoice(-9999)"
    )
    head = commit()
    args = ["verify", "--base", base, "--head", head, "--repo", str(tmp_path), "--json"]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 1, (result.stdout, result.exception)
    report = json.loads(result.stdout)
    assert report["decision"] == "BEHAVIOR_CHANGED"
    assert report["trials_per_revision"] == 2
    assert report["discovery"]["reached"] > 0
    assert not any(r["args"] == [-9999] for r in report["rows"])
    row = next(r for r in report["rows"] if r["args"] == [-18])
    assert row["hits"]["head"] == SCOPE and row["call"] == "shop.api.total"
    assert row["route"]["chain"] == ["shop.api.total", "shop.fees._fee"]
    assert (row["before"], row["after"]) == (-18, 0)
    previous = CliRunner().invoke(app, args + ["--no-discovery"])
    assert isinstance(previous.exception, Blocked)

    # A boundary in an internal dependency can guide probes of the unchanged public API.
    (tmp_path / "src/shop/fees.py").write_bytes(
        b"def _fee(x):\n    if x > 73:\n        return x+1\n    return x\n"
    )
    base = commit()
    (tmp_path / "src/shop/fees.py").write_bytes(
        b"def _fee(x):\n    if x > 73:\n        return x+2\n    return x\n"
    )
    head = commit()
    result = CliRunner().invoke(
        app,
        ["verify", "--base", base, "--head", head, "--repo", str(tmp_path), "--guide", "--json"],
    )
    assert result.exit_code == 1, (result.stdout, result.exception)
    report = json.loads(result.stdout)
    assert report["feedback"]["initial"]["head"]["hit"] == 0
    assert report["coverage"]["head"]["hit"] == 1
    changed = next(r for r in report["rows"] if r["args"] == [74])
    assert changed["route"]["source"] == "coverage" and changed["after"] == 76


def test_replay_and_held_out_results():
    root = Path(__file__).resolve().parents[1] / "benchmarks" / "routes"
    scorer = runpy.run_path(str(root / "score.py"))
    ids, heads = runpy.run_path(str(root.parent / "breadth" / "collect.py"))["prior"]()
    for folder, size in ((root, 130), (root / "holdout", 26)):
        report = scorer["evaluate"](folder)
        assert report == scorer["read"](folder / "results.json")
        assert report["overall"]["attempted"] == size
        if folder == root:
            assert report["overall"]["shared_checks_match"] == size
        for item in scorer["read"](folder / "plans.json"):
            project, number = item["pr"].split("#")
            assert (project, int(number)) not in ids and item["head"] not in heads
            heads.add(item["head"])
            ids.add((project, int(number)))
