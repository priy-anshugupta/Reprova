"""Finite domains are fixed before verification. Reduction uses only observed rows."""

import itertools

from pydantic import Field, JsonValue

from .domain import Case, Check, Strict, canonical, digest


class Domain(Strict):
    seed: str
    rule: str = Field(min_length=3, max_length=500)
    alphabet: list[str] = Field(min_length=1, max_length=8)
    max_length: int = Field(ge=1, le=8)
    # Keys are distinct one-character symbols in alphabet order.
    expected: dict[str, JsonValue]


def enumerate_case(case: Case, domain: Domain):
    seed = next((c for c in case.checks if c.id == domain.seed), None)
    if not seed or not seed.call or len(seed.args) != 1 or not isinstance(seed.args[0], list):
        raise ValueError("Select a call with one positional list")
    symbols = domain.alphabet
    if len(set(symbols)) != len(symbols) or any(len(x) != 1 for x in symbols):
        raise ValueError("Use distinct one-character symbols")
    if sum(len(symbols) ** i for i in range(domain.max_length + 1)) > 100:
        raise ValueError("Choose a domain of at most 100 sequences")
    known = {}
    for c in case.checks:
        if c.call == seed.call and canonical(c.kwargs) == canonical(seed.kwargs):
            key = canonical(c.args)
            if key in known and known[key] != canonical(c.expected):
                raise ValueError("Inconsistent seed cases")
            known[key] = canonical(c.expected)
    extra = []
    covered = set()
    used = set()
    for size in range(domain.max_length + 1):
        for items in itertools.product(symbols, repeat=size):
            subset = "".join(x for x in symbols if x in items)
            used.add(subset)
            if subset not in domain.expected:
                raise ValueError(f"Missing approved result for subset {subset!r}")
            expected = domain.expected[subset]
            args = [list(items)]
            key = canonical(args)
            covered.add(key)
            if key in known:
                if known[key] != canonical(expected):
                    raise ValueError("Property contradicts an existing requirement")
                continue
            extra.append(
                Check(
                    id=f"sequence_{len(extra) + 1}",
                    role="companion",
                    call=seed.call,
                    rule=domain.rule,
                    args=args,
                    kwargs=seed.kwargs,
                    expected=expected,
                )
            )
    if set(domain.expected) != used:
        raise ValueError("Unexpected subset in expected table")
    obj = case.model_dump(exclude_unset=True)
    obj["checks"].extend(c.model_dump(exclude_unset=True) for c in extra)
    property_id = digest(canonical(domain.model_dump()))
    for c in obj["checks"]:
        if (
            c.get("call") == seed.call
            and canonical(c.get("kwargs", {})) == canonical(seed.kwargs)
            and canonical(c.get("args", [])) in covered
        ):
            c["property_id"] = property_id
    if case.proposal:
        obj["approved"] = False
    return Case.model_validate(obj)


def reductions(case, rows):
    """Pick the shortest same-finding subsequence. Claim minimality only with complete evidence."""
    groups = {}
    for c, row in zip(case.checks, rows, strict=True):
        if not c.call or len(c.args) != 1 or not isinstance(c.args[0], list) or len(c.args[0]) > 8:
            continue
        group = groups.setdefault(canonical([c.call, c.kwargs, c.property_id or c.rule]), {})
        group.setdefault(canonical(c.args[0]), []).append(row)
    results = []
    for group in groups.values():
        failing = [row for matches in group.values() for row in matches if row["finding"]]
        for kind in sorted({row["finding"] for row in failing}):
            examples = [row for row in failing if row["finding"] == kind]
            original = max(examples, key=lambda row: len(row["input"]["args"][0]))
            values = original["input"]["args"][0]
            complete = True
            for length in range(len(values) + 1):
                matches = []
                passed = True
                for sequence in itertools.combinations(values, length):
                    subset = group.get(canonical(sequence), [])
                    matches.extend(
                        row
                        for row in subset
                        if row["finding"] == kind
                        and canonical(row.get("expected")) == canonical(original.get("expected"))
                        and canonical(row.get("actual")) == canonical(original.get("actual"))
                    )
                    if not subset or any(
                        row["candidate"] != "PASS" or row["base"] not in ("PASS", "FAIL")
                        for row in subset
                    ):
                        passed = False
                if matches:
                    smallest = matches[0]
                    results.append(
                        dict(
                            finding=kind,
                            original=original["id"],
                            smallest=smallest["id"],
                            input=smallest["input"]["args"][0],
                            all_shorter_passed=complete,
                        )
                    )
                    break
                complete &= passed
    return results
