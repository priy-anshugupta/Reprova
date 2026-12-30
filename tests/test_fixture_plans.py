import os

import pytest

from reprova import routes
from reprova.bootstrap import ensure
from reprova.screen import execute

FILES = {
    "shop.py": b"""class Item:
    def __init__(self,price): self.price=price
class Cart:
    def __init__(self,item): self.item=item
    def total(self,qty): return self.item.price*qty
def quote(item,other): return item is other
"""
}
TESTS = {
    "conftest.py": b"""import pytest
from shop import Item
raise RuntimeError('never execute tests')
@pytest.fixture
def price(): return 7
@pytest.fixture()
def item(price): return Item(price=price)
""",
    "tests/test_order.py": b"""from pytest import fixture
from shop import Cart, quote
@fixture
def cart(item): return Cart(item)
def test_checkout(cart,item):
    assert cart.total(3)==21
    assert quote(item,item)
""",
}
SCOPE = {"shop.py": [5, 6]}


def plans(tests=TESTS):
    checks, meta = routes.discover_routes(FILES, ".", SCOPE, {}, tests)
    selected = [c for c in checks if c.call == "rv_fixtures.probe"]
    return sorted(selected, key=lambda c: c.args[3] != "total"), meta


def test_builds_dependencies_and_reuses_objects():
    checks, meta = plans()
    assert len(checks) == 2
    assert checks[0].args[7] == [
        ["shop", "shop.py", "Item", [[], {"price": 7}]],
        ["shop", "shop.py", "Cart", [[{"$object": 0}], {}]],
    ]
    assert meta[checks[0].id]["receiver"] == 1
    assert checks[1].args[6][0] == [{"$object": 0}, {"$object": 0}]
    assert not plans(
        {
            "other/conftest.py": TESTS["conftest.py"],
            "tests/test_order.py": TESTS["tests/test_order.py"],
        }
    )[0]


@pytest.mark.parametrize(
    "replacement", [b"open('file')", b"Item(price=open('file'))", b"unknown()", b"{'$object':0}"]
)
def test_unsupported_setup_stays_out(replacement):
    assert not plans(
        {**TESTS, "conftest.py": TESTS["conftest.py"].replace(b"Item(price=price)", replacement)}
    )[0]


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="needs Docker")
def test_real_fixture_calls():
    checks, _ = plans()
    checks[0] = checks[0].model_copy(update={"role": "control"})
    tree = FILES.copy()
    routes.attach([tree], fixtures=True)
    result = execute(tree, checks, ".", ensure(), targets=SCOPE)
    for check, value, line in zip(checks, [21, True], [5, 6], strict=True):
        item = result["checks"][check.id]
        assert item["actual"] == value
        assert item["hits"] == {"shop.py": [line]}
