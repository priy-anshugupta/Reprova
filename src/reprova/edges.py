"""Bounded, pre-fix proposals. A predicted result needs an explicit human decision."""

import re

from .challenge import challenge, suggest
from .domain import Blocked, Case, Check, canonical, digest


def _number_rule(case, seed):
    if len(seed.args) != 1 or type(seed.args[0]) is not int:
        return
    text = case.issue.lower()
    if re.search(r"\b(?:unless|except|never|not|don't|instead|sometimes|only if)\b", text):
        return
    floor = re.search(r"\bclamp negative(?: [a-z]+){0,3} to (?:zero|0)\b", text)
    threshold = re.search(r"\b(?:at least|greater than or equal to)\s+(-?\d{1,12})\b", text)
    if floor and type(seed.expected) is int:
        return (
            "Clamp negative inputs to zero and preserve nonnegative integers",
            0,
            lambda n: max(n, 0),
        )
    if threshold and type(seed.expected) is bool:
        boundary = int(threshold[1])
        return f"Return true at or above {boundary}", boundary, lambda n: n >= boundary


def _known(case, seed):
    values = {}
    for c in case.checks:
        if c.call != seed.call or canonical(c.kwargs) != canonical(seed.kwargs):
            continue
        key = canonical(c.args)
        if key in values and values[key] != canonical(c.expected):
            raise Blocked("Conflicting results for one input. Resolve the case first.")
        values[key] = canonical(c.expected)
    return values


def _numeric(case, seed, rule):
    description, boundary, predict = rule
    matches = [
        c
        for c in case.checks
        if c.call == seed.call and canonical(c.kwargs) == canonical(seed.kwargs)
    ]
    for c in matches:
        if (
            len(c.args) != 1
            or type(c.args[0]) is not int
            or canonical(c.expected) != canonical(predict(c.args[0]))
        ):
            raise Blocked("The suggested numeric rule contradicts a declared example.")
    n = seed.args[0]
    points = [n - 1, boundary - 1, boundary, boundary + 1, n + 1, boundary - 2, boundary + 2]
    for value in dict.fromkeys(points):
        yield value, predict(value), description


def proposals(case: Case, budget: int = 3) -> list[Check]:
    """Use only the issue and frozen examples. Never inspect the model's patch or the repository."""
    if not 1 <= budget <= 20:
        raise ValueError("Choose a budget from 1 to 20")
    if case.proposal and not case.approved:
        raise Blocked("Review the existing proposal before expanding it.")
    seed = next((c for c in case.checks if c.role == "primary" and c.call), None)
    if not seed or len(seed.args) != 1:
        return []
    known = _known(case, seed)
    room = min(budget, 200 - len(case.checks))
    if not room:
        return []
    if rule := _number_rule(case, seed):
        additions = []
        ids = {c.id for c in case.checks}
        for arg, want, description in _numeric(case, seed, rule):
            if canonical([arg]) in known:
                continue
            identity = digest(canonical([case.issue, seed.call, seed.kwargs, description, arg]))
            name = "edge_" + identity[:12]
            if name in ids:
                continue
            additions.append(
                Check(
                    id=name,
                    role="companion",
                    rule=description + " (from reported requirement)",
                    call=seed.call,
                    args=[arg],
                    kwargs=seed.kwargs,
                    expected=want,
                    property_id=identity,
                )
            )
            if len(additions) == room:
                break
        return additions
    # Prefer an existing preservation example to testing the reported input again.
    if hint := suggest(case):
        return challenge(case, hint["seed"], hint["policy"], room).checks[len(case.checks) :]
    return []


def unanswered(case: Case, budget: int = 3):
    """Boundary prompts for unsupported requirements. No inferred expected output."""
    seed = next((c for c in case.checks if c.role == "primary" and c.call), None)
    if not seed or not 1 <= budget <= 20:
        return []
    known = set(_known(case, seed))
    result = []
    for index, value in enumerate(seed.args):
        if type(value) is int:
            candidates = [value - 1, value + 1, 0, -1, 1]
        elif isinstance(value, str):
            candidates = ["", value.strip(), " " + value + " ", value.swapcase()]
        elif isinstance(value, list):
            candidates = [[], value[:1], value[::-1], value + value[:1]]
        elif isinstance(value, bool):
            candidates = [not value]
        else:
            continue
        for candidate in candidates:
            args = list(seed.args)
            args[index] = candidate
            key = canonical(args)
            if key not in known:
                known.add(key)
                result.append(dict(call=seed.call, args=args, kwargs=seed.kwargs))
                if len(result) == budget:
                    return result
    return result


def expanded(case, extra):
    data = case.model_dump(exclude_unset=True)
    data["checks"].extend(c.model_dump(exclude_unset=True) for c in extra)
    data["approved"] = False
    return Case.model_validate(data)
