"""Static adapter copied into both Docker snapshots for discovered calls only."""

from collections.abc import Iterator
from importlib import import_module
from itertools import islice
from pathlib import Path


def sample(value, depth=0):
    if depth > 5:
        raise ValueError("Result too deep")
    if value is None or type(value) in (bool, int, float, str):
        return value
    if isinstance(value, str):
        return ["str", str(value)]
    if type(value) is bytes:
        return ["bytes", value.hex()]
    if type(value) in (list, tuple) and len(value) <= 64:
        return [type(value).__name__, [sample(x, depth + 1) for x in value]]
    if type(value) is dict and len(value) <= 48 and all(type(k) is str for k in value):
        return ["dict", {k: sample(v, depth + 1) for k, v in value.items()}]
    if isinstance(value, Iterator):
        # The observation describes a prefix. Never exhaust an unbounded iterator.
        values = list(islice(value, 13))
        return ["iterator", len(values) > 12, [sample(v, depth + 1) for v in values[:12]]]
    if type(value).__module__ != "builtins" and "__str__" in vars(type(value)):
        return ["string_form", str(value)]
    raise TypeError("Unsupported observation")


def probe(module, path, owner, member, kind, constructor, arguments):
    loaded = import_module(module)
    if Path(loaded.__file__).resolve() != Path(path).resolve():
        raise ImportError("Unexpected source for discovered API")
    if member.startswith("_") or owner.startswith("_"):
        raise ValueError("Public calls only")
    target = loaded
    if owner:
        target = getattr(loaded, owner)
        if kind in {"instance", "property"}:
            target = target(*constructor[0], **constructor[1])
    value = getattr(target, member)
    if kind != "property":
        value = value(*arguments[0], **arguments[1])
    return sample(value)
