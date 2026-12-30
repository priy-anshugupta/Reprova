import ast
import json
import os
from pathlib import Path

import pytest

from reprova import bootstrap, requirements, routes, scenarios
from reprova.domain import Blocked
from reprova.screen import execute

REPORT = """Preserve the first occurrence of each number in the original order.
~~~python
assert clean([1,1]) == [1]
assert clean([2,1]) == [2,1]
assert clean([1,2,1]) == [1,2]
~~~
"""


def test_abstention_and_explicit_examples(monkeypatch):
    def forbidden(*args):
        pytest.fail("An unsupported policy must not be sent for inference")

    monkeypatch.setattr(requirements, "local_choice", forbidden)
    text = REPORT.replace("original order", "original order except for consecutive duplicates")
    assert requirements.propose(text, "local")["rule"] is None
    assert len(requirements.expand(text, "examples")) == 3
    with pytest.raises(Blocked):
        requirements.expand(text, "examples", deep=True)
    with pytest.raises(Blocked):
        requirements.expand(text.replace("[1,2,1]", "[1,1]"), "examples")


def test_type_and_arity_filter():
    fn = ast.parse("def total(n:int, /, *, unit: Literal['day','hour']): pass").body[0]
    assert routes.accepts(fn, ([1], {"unit": "day"}))
    for args in [
        ([True], {"unit": "day"}),
        ([1], {}),
        ([1], {"unit": "year"}),
        ([1, 2], {"unit": "hour"}),
    ]:
        assert not routes.accepts(fn, args)


def test_only_local_reviewed_dependency_image(monkeypatch):
    with pytest.raises(ValueError):
        bootstrap.dependency_runner("registry/name:latest")
    image = "sha256:" + "a" * 64
    monkeypatch.setattr(bootstrap, "runtime", lambda *args: dict(image=image))
    assert bootstrap.dependency_runner(image)["image"] == image
    with pytest.raises(Blocked):
        bootstrap.dependency_runner("sha256:" + "b" * 64)


def test_scenarios_need_approval():
    paths = ["src/packaging/tags.py"]
    raw, _ = scenarios.plan("src/packaging", paths)
    assert all(c.expected is None and c.id.startswith("observe_") for c in raw)
    explicit, _ = scenarios.plan("src/packaging", paths, "abi_compatibility")
    assert all(c.id.startswith("req_") and type(c.expected) is bool for c in explicit)
    with pytest.raises(Blocked):
        scenarios.plan("src/packaging", paths, "copy_preserves_state")


def test_contextual_operations_are_scoped():
    for package, (entry, _, values, _) in scenarios.CONTEXT.items():
        assert scenarios.contextual(package, {"other.call"}) == ([], {})
        checks, helpers = scenarios.contextual(package, {entry})
        assert [c.args[0] for c in checks] == values
        assert all(c.expected is None and c.id.startswith("observe_") for c in checks)
        compile(helpers["rv_context.py"], "rv_context.py", "exec")


def test_readiness_measurements():
    folder = Path(__file__).resolve().parents[1] / "benchmarks" / "readiness"
    for name in ("initial", "coverage"):
        report = json.loads((folder / (name + ".json")).read_bytes())
        assert len({row["pr"] for row in report["records"]}) == 130
        for arm, counts in report["totals"].items():
            rows = [row[arm] for row in report["records"]]
            assert counts["reached"] == sum(r.get("lines", 0) > 0 for r in rows)
            for metric in ("valid", "invalid", "lines"):
                assert counts[metric] == sum(r.get(metric, 0) for r in rows)
    records = json.loads((folder / "reviewed.json").read_bytes())
    for r in records:
        if r["decision"] == "INCOMPLETE_FIX":
            assert r["trials_per_revision"] == 2 and r["requirement"]["counterexamples"]
            for key in r["requirement"]["counterexamples"]:
                finding = next(x for x in r["rows"] if x["id"] == key)
                assert finding["head"] == "FAIL" and finding["hits"]["head"]


FILES = {
    "store.py": b"""class Store:
    def __init__(self): self.values=[]
    def add(self,x): self.values.append(x)
    def total(self,n): return sum(self.values)+n
"""
}
FIXTURE = b"""import pytest
from store import Store

@pytest.fixture(scope="module")
def cart():
    s=Store()
    s.add(3)
    s.add(5)
    yield s
"""
SCOPE = {"store.py": [4]}


def planned(setup=FIXTURE):
    tests = {
        "tests/conftest.py": setup,
        "tests/test_store.py": b"def test_cart(cart): assert cart.total(2)==10",
    }
    checks, meta = routes.discover_routes(FILES, ".", SCOPE, {}, tests)
    return [c for c in checks if c.id in meta and meta[c.id].get("setup")]


def test_setup_excludes_unknown_calls_and_teardown():
    assert len(planned()) == 1
    assert not planned(FIXTURE.replace(b"s.add(3)", b"s.unknown(3)"))
    assert not planned(FIXTURE + b"    s.add(4)\n")


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="needs Docker")
def test_setup_is_per_call():
    seed = planned()[0]
    control = seed.model_copy(update={"id": "observe_control", "role": "control"})
    tree = FILES.copy()
    routes.attach([tree], fixtures=True)
    backend = bootstrap.dependency_runner(bootstrap.ensure()["image"])
    pair = execute(tree, [control, seed], ".", backend, targets=SCOPE)
    assert all(row["actual"] == 10 and row["hits"] == SCOPE for row in pair["checks"].values())
