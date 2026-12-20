"""Keep the outcome on the base separate from the candidate review."""

from .domain import canonical


def score(case, base, after, base_runs, candidate_runs=None):
    primary = next((c for c in case.checks if c.role == "primary"), None)
    broken = any(
        c.role == "control" and (base[c.id] != "PASS" or (after and after[c.id] != "PASS"))
        for c in case.checks
    )
    if primary is None:
        reproduction = "PRESERVATION_ONLY"
    elif base[primary.id] == "FAIL":
        actual = base_runs[0][primary.id]["phases"][1].get("actual")
        aligned = primary.node or canonical(primary.observed) == canonical(actual)
        reproduction = "REPRODUCED" if aligned else "WRONG_SYMPTOM"
    elif base[primary.id] == "PASS":
        reproduction = "NOT_OBSERVED"
    else:
        reproduction = "INCONCLUSIVE"
    uncertain = any(status not in ("PASS", "FAIL") for status in base.values())
    uncertain |= any(c.role == "preserve" and base[c.id] != "PASS" for c in case.checks)
    if broken or uncertain:
        reproduction = "INCONCLUSIVE"
    findings = {}
    if broken:
        return reproduction, "BLOCKED", 3, findings
    if not after:
        if reproduction == "REPRODUCED":
            return reproduction, reproduction, 0, findings
        return reproduction, reproduction, 1 if reproduction == "NOT_OBSERVED" else 3, findings
    uncertain |= any(status not in ("PASS", "FAIL") for status in after.values())
    for c in case.checks:
        key = c.id
        if after[key] != "FAIL" or base[key] not in ("PASS", "FAIL"):
            continue
        if base[key] == "PASS":
            findings[key] = "REGRESSION"
        elif c.role == "primary":
            same = reproduction == "REPRODUCED"
            if c.call and candidate_runs:
                actual = candidate_runs[0][key]["phases"][1].get("actual")
                same &= canonical(actual) == canonical(c.observed)
            findings[key] = "STILL_FAILING" if same else "RULE_VIOLATION"
        elif c.role == "companion":
            findings[key] = (
                "PARTIAL_FIX" if primary and after[primary.id] == "PASS" else "RULE_VIOLATION"
            )
    if findings:
        return reproduction, "CHANGES_REQUIRED", 1, findings
    if uncertain or reproduction not in ("PRESERVATION_ONLY", "REPRODUCED"):
        return reproduction, "REVIEW_REQUIRED", 3, findings
    return (
        reproduction,
        "NO_REGRESSION_OBSERVED" if not primary else "VERIFIED_FOR_SCOPE",
        0,
        findings,
    )
