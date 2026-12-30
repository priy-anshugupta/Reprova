"""Next steps for scoped comparisons. Never change the verdict or evidence."""


def guidance(result):
    decision = result["decision"]
    reason = decision
    command = None
    run = result["run_id"]
    failed = next((row for row in result["rows"] if row["finding"]), None)
    if failed:
        reason = failed["finding"]
        key = failed["id"]
        action = f"Review check {key} against the original and proposed code."
        if isinstance(failed["input"], str):
            action += " Keep the existing test with its fixtures."
        elif result["backend"].get("language", "python") == "python":
            command = f"reprova export-test {run} --check {key} --out test_{key}.py"
    elif decision == "VERIFIED_FOR_SCOPE":
        action = "After applying the fix, preview these checks for the next change."
        command = f"reprova preserve {run}"
    elif decision == "NO_REGRESSION_OBSERVED":
        action = "The registered behaviors still pass. Run the rest of the project tests."
    elif decision == "REPRODUCED":
        action = "Compare the proposed repair against this recorded symptom."
    elif result["reproduction"] == "NOT_OBSERVED":
        reason = "NOT_OBSERVED"
        action = (
            "The original example already passes. Check the base revision. "
            "If the fix has landed, use reprova preserve with its verified repair run."
        )
    elif result["reproduction"] == "WRONG_SYMPTOM":
        reason = "WRONG_SYMPTOM"
        action = "Check the observed value and original revision before retrying."
    else:
        action = "Inspect the control checks and trial results before retrying."
    return dict(reason_code=reason, next_action=action, suggested_command=command)
