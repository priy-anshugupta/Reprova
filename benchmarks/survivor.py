"""Demonstrate a boundary mutant missed by short examples."""

from pathlib import Path

from reprova.analysis import strength
from reprova.demo import diff, fixture
from reprova.properties import Domain


def screen(local=False):
    case, files, _ = fixture("coupons")
    original = files["cart.py"].decode()
    # The short path handles three items. Changing < to <= silently drops the fourth.
    candidate = original.replace(
        "    return 1000", "    if len(codes) < 4:\n        codes = codes[:3]\n    return 1000"
    ).replace("in codes)", "in set(codes))")
    domain = Domain.model_validate_json(Path(__file__).with_name("coupons.json").read_bytes())
    return strength(case, files, diff("cart.py", original, candidate), local, 5, domain=domain)


if __name__ == "__main__":
    import json

    print(json.dumps(screen(), indent=2))
