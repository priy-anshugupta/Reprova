"""Budgeted companion checks from explicit behavioral rules."""

import itertools
import re
from collections import Counter

from .domain import Blocked, Case, Check, canonical, digest

POLICIES = ("repeat", "permute", "trim", "casefold", "threshold")


def suggest(case):
    """Offer a concrete, reviewable choice. Never authorize a rule from prose."""
    hints = []
    for check in case.checks:
        if not check.call or len(check.args) != 1 or check.role == "primary":
            continue
        value = check.args[0]
        if isinstance(value, list) and 1 <= len(value) <= 5:
            if re.search(r"\b(once|distinct|duplicate\w*|unique)\b", case.issue, re.I):
                hints.append(("repeat", check))
            if re.search(r"order (?:does not matter|independent)|any order", case.issue, re.I):
                hints.append(("permute", check))
        if isinstance(value, str):
            if re.search(r"\b(?:trim|whitespace)\b", case.issue, re.I):
                hints.append(("trim", check))
            if re.search(r"case.insensitive|ignore case", case.issue, re.I):
                hints.append(("casefold", check))

    def priority(pair):
        seed = pair[1]
        value = seed.args[0]
        diversity = len(set(map(canonical, value))) if isinstance(value, list) else 1
        return (seed.role == "preserve", diversity, -len(value))

    hints.sort(key=priority, reverse=True)
    for policy, seed in hints:
        try:
            extra = challenge(case, seed.id, policy, 1, preview=True).checks[-1]
        except (Blocked, ValueError):
            continue
        return dict(
            policy=policy,
            seed=seed.id,
            call=extra.call,
            args=extra.args,
            kwargs=extra.kwargs,
            expected=extra.expected,
            question="Can we apply this rule? " + extra.rule,
        )
    return None


def challenge(case, seed, policy, budget=3, *, preview=False):
    if not 1 <= budget <= 20 or policy not in POLICIES:
        raise ValueError("Choose 1–20 checks and one of " + ", ".join(POLICIES))
    if case.proposal and not case.approved and not preview:
        raise Blocked("Review and approve the original proposal before deriving checks")
    origin = next((c for c in case.checks if c.id == seed), None)
    if not origin or not origin.call or len(origin.args) != 1:
        raise ValueError("Select a check with a single positional argument")
    peers = [
        c
        for c in case.checks
        if c.call == origin.call and canonical(c.kwargs) == canonical(origin.kwargs)
    ]
    known = {}
    for c in peers:
        key = canonical(c.args)
        if key in known and known[key] != canonical(c.expected):
            raise Blocked("Conflicting expectations for the same call. Clarify the requirement.")
        known[key] = canonical(c.expected)
    value = origin.args[0]
    candidates = []
    if policy in ("repeat", "permute"):
        # Generate the complete relation to catch contradictions before truncating.
        if not isinstance(value, list) or not 1 <= len(value) <= 5:
            raise ValueError("Choose a list of one to five items")

        if policy == "repeat":
            seen = set()
            for c in peers:
                if len(c.args) == 1 and isinstance(c.args[0], list):
                    seen.update(k for k, n in Counter(map(canonical, c.args[0])).items() if n > 1)
            for item in sorted(value, key=lambda v: canonical(v) in seen):
                for i in reversed(range(len(value) + 1)):
                    candidates.append((value[:i] + [item] + value[i:], origin.expected))
            rule = "Repeating any existing item preserves the result"
        else:
            candidates = [(list(v), origin.expected) for v in itertools.permutations(value)]
            rule = "Reordering these items preserves the result"
    elif policy in ("trim", "casefold") and isinstance(value, str):
        if policy == "trim":
            candidates = [
                (s, origin.expected)
                for s in (" " + value, value + " ", "\t" + value + "\t", value.strip())
            ]
            rule = "Surrounding whitespace preserves the result"
        else:
            candidates = [
                (s, origin.expected) for s in (value.casefold(), value.upper(), value.swapcase())
            ]
            rule = "Changing letter case preserves the result"
    elif policy == "threshold" and type(value) is int and type(origin.expected) is bool:
        # The selected value is the first integer of a new boolean interval.
        candidates = [(value - 1, not origin.expected), (value + 1, origin.expected)]
        rule = "The boolean flips at this integer and stays unchanged one step above it"
    else:
        raise ValueError("The policy requires a matching string or integer/boolean example")
    rule = f"{rule} (seed {origin.id}, policy {policy})"
    prop = digest(canonical([policy, origin.model_dump(exclude_unset=True), rule]))
    extra = []
    ids = {c.id for c in case.checks}
    for arg, want in candidates:
        key = canonical([arg])
        if key in known:
            if known[key] != canonical(want):
                raise Blocked(
                    "The selected policy contradicts an existing example. Clarify the rule."
                )
            continue
        known[key] = canonical(want)
        if len(extra) >= budget:
            continue
        index = len(extra) + 1
        while f"{policy}_{index}" in ids:
            index += 1
        name = f"{policy}_{index}"
        ids.add(name)
        extra.append(
            Check(
                id=name,
                call=origin.call,
                role="companion",
                args=[arg],
                kwargs=origin.kwargs,
                expected=want,
                rule=rule,
                property_id=prop,
            )
        )
    if not extra:
        raise ValueError("No new inputs for that seed")
    obj = case.model_dump(exclude_unset=True)
    obj["checks"].extend(c.model_dump(exclude_unset=True) for c in extra)
    if case.proposal:
        obj["approved"] = False
    return Case.model_validate(obj)
