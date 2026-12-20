import json
import threading
from pathlib import Path

import pytest

from reprova import engine
from reprova.demo import fixture
from reprova.impact import nearby
from reprova.properties import Domain, enumerate_case, reductions
from reprova.scoring import score
from reprova.service import Service, register
from reprova.trees import materialize


def domain():
    return Domain.model_validate_json(
        (Path(__file__).parents[1] / "benchmarks" / "coupons.json").read_bytes()
    )


def test_matrix():
    case, _, _ = fixture("coupons")
    result = enumerate_case(case, domain())
    assert len(result.checks) == 32
    assert len({tuple(c.args[0]) for c in result.checks if c.call}) == 31
    assert len(case.checks) == 5
    for change in (
        dict(max_length=8),
        dict(expected={"": 1000, "A": 200}),
        dict(alphabet=["A", "A"]),
    ):
        with pytest.raises(ValueError):
            enumerate_case(case, domain().model_copy(update=change))


def test_smaller_evidence():
    case = enumerate_case(fixture("coupons")[0], domain())
    rows = []
    for c in case.checks:
        bad = c.call and "".join(c.args[0]) in ("ABA", "AABA")
        rows.append(
            dict(
                id=c.id,
                input=dict(args=c.args),
                base="PASS",
                candidate="FAIL" if bad else "PASS",
                finding="REGRESSION" if bad else None,
            )
        )
    result = reductions(case, rows)[0]
    assert result["input"] == ["A", "B", "A"] and result["all_shorter_passed"]
    rows[0]["candidate"] = "FLAKY"
    assert not reductions(case, rows)[0]["all_shorter_passed"]


def test_different_failure():
    case, _, _ = fixture("coupons")
    base = {c.id: "PASS" for c in case.checks}
    base["duplicate"] = "FAIL"

    def evidence(n):
        return [dict(duplicate=dict(phases=[{}, dict(actual=n)]))]

    for n, expected in ((800, "STILL_FAILING"), (600, "RULE_VIOLATION")):
        assert score(case, base, base, evidence(800), evidence(n))[-1]["duplicate"] == expected


def test_import_graph():
    files = {
        "src/shop/cart.py": b"def price(): pass",
        "src/shop/checkout.py": b"from .cart import price as total",
        "tests/test_billing.py": b"import shop.checkout as orders",
        "tests/test_cart.py": b"from shop.cart import price",
        "broken.py": b"def #",
    }
    tests = {"tests/test_billing.py", "tests/test_cart.py"}
    paths, errors = nearby(files, "src", {"src/shop/cart.py"}, tests)
    assert errors == ["broken.py"]
    assert paths["tests/test_billing.py"] == [
        "src/shop/cart.py",
        "src/shop/checkout.py",
        "tests/test_billing.py",
    ]
    assert len(paths["tests/test_cart.py"]) == 2


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "store"))
    monkeypatch.setattr(engine, "runtime", lambda case, local: dict(kind="docker", image="fixture"))
    case, files, variants = fixture("coupons")
    materialize(tmp_path, files)
    path = tmp_path / "case.json"
    path.write_text(case.model_dump_json(exclude_unset=True), encoding="utf8")
    patch = tmp_path / "fix.diff"
    patch.write_bytes(variants["correct"])
    registry = tmp_path / "registry.json"
    catalog = register(path, [patch], registry)
    service = Service(registry)
    yield service, (case.id, catalog["revision"], "docker"), patch
    service.close()


def test_session_rejects_unknown_inputs(api):
    service, args, _ = api
    for request in [
        (*args, "test", "../file"),
        (args[0], "stale", "docker", "id"),
        (*args[:2], "local", "id"),
    ]:
        with pytest.raises(ValueError):
            service.submit(*request)
    with pytest.raises(ValueError):
        service.evidence("../../x")
    assert not service.jobs


def test_changed_patch_is_blocked(api, monkeypatch):
    service, args, patch = api
    patch.write_bytes(b"changed")
    count = []

    def trial(*a):
        count.append(1)
        return {"mock": {"phases": [], "status": "PASS"}}

    monkeypatch.setattr(engine, "trial", trial)
    token = service.submit(*args, "request", "fix")["run_id"]
    service.pool.shutdown()
    assert len(count) == 3 and service.status(token)["state"] == "blocked"
    assert str(patch) not in json.dumps(service.status(token))


def test_registration_seal(api, monkeypatch):
    service, args, patch = api
    (patch.parent / "cart.py").write_bytes(b"# wrong base")
    calls = []
    monkeypatch.setattr(engine, "trial", lambda *a: calls.append(1))
    token = service.submit(*args, "key")["run_id"]
    service.pool.shutdown()
    assert not calls and service.status(token)["state"] == "blocked"


def test_cancel_and_retry(api, monkeypatch):
    service, args, _ = api
    started = threading.Event()
    release = threading.Event()

    def trial(*a):
        started.set()
        release.wait(5)
        return {}

    monkeypatch.setattr(engine, "trial", trial)
    token = service.submit(*args, "request", "fix")["run_id"]
    assert started.wait(3)
    assert service.submit(*args, "request", "fix")["run_id"] == token
    with pytest.raises(ValueError):
        service.submit(*args, "request")
    queued = service.submit(*args, "queued")["run_id"]
    assert service.cancel(queued)["state"] == "cancelled"
    assert service.cancel(token)["state"] == "cancelling"
    release.set()
    service.pool.shutdown()
    assert service.status(token)["state"] == "cancelled"
    assert service.status(token)["completed_trials"] == 1
