"""Small offline projects with intentionally incorrect and valid changes."""

import difflib

from .domain import Case, Check

CART = '''VALUES = {"A": 100, "B": 50}


def total(codes):
    """Subtract each distinct valid coupon exactly once from 1000."""
    return 1000 - sum(VALUES[code] for code in codes)
'''
DEFAULTS = """from copy import deepcopy


def counts(seed):
    default = {"events": list(seed)}
    result = []
    for i in range(2):
        config = default
        config["events"].append("new")
        result.append(list(config["events"]))
    return result
"""


def diff(path, base, change):
    return "".join(
        difflib.unified_diff(
            base.splitlines(True), change.splitlines(True), fromfile="a/" + path, tofile="b/" + path
        )
    ).encode()


def fixture(name):
    if name == "coupons":
        issue = (
            "Cart.total applies code A twice. total(['A','A']) returns 800 instead of 900. "
            "A saves 100 and B saves 50. Both codes may be used together, each exactly once, "
            "on a 1000 cart. total(['A']) should return 900. total(['A','B']) should return 850."
        )
        items = [
            ("empty", "control", "", 1000, "No discount on an empty list"),
            ("duplicate", "primary", "AA", 900, "Ignore a repeated code"),
            ("distinct", "preserve", "AB", 850, "Allow two different coupons"),
            ("separated", "companion", "ABA", 850, "Ignore nonadjacent repeats"),
        ]
        checks = [
            Check(
                id=k,
                role=role,
                call="cart.total",
                args=[list(seq)],
                expected=want,
                rule=rule,
                **({"observed": 800} if role == "primary" else {}),
            )
            for k, role, seq, want, rule in items
        ]
        source = CART
        path = "cart.py"
        variants = {
            k: source.replace("in codes)", f"in {expr})")
            for k, expr in {
                "first-only": "codes[:1]",
                "first-code": "(codes[:1] + [x for x in codes[1:] if x != codes[0]])",
                "adjacent": "[x for i, x in enumerate(codes) if not i or codes[i - 1] != x]",
                "correct": "set(codes)",
                "alternative": "dict.fromkeys(codes)",
            }.items()
        }
        variants["unfixed"] = source.replace("1000 -", "(1000) -")
        test = "from cart import total\n\ndef test_single():\n    assert total(['B']) == 950\n"
        checks.append(
            Check(
                id="single",
                role="preserve",
                rule="Single B remains valid",
                node="test_existing.py::test_single",
                failure="assert",
            )
        )
    elif name == "defaults":
        source = DEFAULTS
        path = "events.py"
        issue = "Repeated calls must preserve existing events and never share the list."
        variants = {
            k: source.replace("config = default", f"config = {expr}")
            for k, expr in {
                "shallow": "default.copy()",
                "reset": '{"events": []}',
                "correct": "deepcopy(default)",
            }.items()
        }
        test = "from events import counts\n\ndef test_count():\n    assert len(counts([])) == 2\n"
        checks = [
            Check(
                id="count", role="control", rule="Two calls", node="test_existing.py::test_count"
            ),
            Check(
                id="empty",
                role="primary",
                rule="No shared state",
                call="events.counts",
                args=[[]],
                expected=[["new"], ["new"]],
                observed=[["new"], ["new", "new"]],
            ),
            Check(
                id="seeded",
                role="companion",
                rule="Retain original value",
                call="events.counts",
                args=[["old"]],
                expected=[["old", "new"], ["old", "new"]],
            ),
        ]
    else:
        raise ValueError("Choose coupons or defaults")
    files = {path: source.encode(), "test_existing.py": test.encode()}
    case = Case(id=name, issue=issue, files=list(files), source=[path], checks=checks)
    return case, files, {k: diff(path, source, v) for k, v in variants.items()}
