"""Exercise read-only verification steps with synthetic GitHub and PyPI responses."""

import hashlib
import json
import os
import subprocess
import tempfile
import textwrap
from pathlib import Path

TARGET = "a" * 40
HEAD = "b" * 40
OTHER = "c" * 40


def exercise(template):
    content = template.read_text(encoding="utf8")
    step = textwrap.dedent(content.split("id: fresh", 1)[1].split("run: |", 1)[1])
    # No credentials, checkout or remote API. Only the output of gh api is substituted.
    script = 'gh() { printf "%s\\n" "$PR_STATE"; }\n' + step
    cases = [
        ("approved", "open", "main", TARGET, HEAD, "VERIFIED_FOR_SCOPE", 0, True),
        ("rejected", "open", "main", TARGET, HEAD, "CHANGES_REQUIRED", 1, True),
        ("inconclusive", "open", "main", TARGET, HEAD, "REVIEW_REQUIRED", 3, True),
        ("blocked", "open", "main", TARGET, HEAD, "BLOCKED", 3, True),
        ("preserved", "open", "main", TARGET, HEAD, "NO_REGRESSION_OBSERVED", 0, True),
        ("wrong-code", "open", "main", TARGET, HEAD, "CHANGES_REQUIRED", 0, False),
        ("unknown", "open", "main", TARGET, HEAD, "UNKNOWN", 0, False),
        ("bad-block", "open", "main", TARGET, HEAD, "BLOCKED", 3, False),
        ("multiple", "open", "main", TARGET, HEAD, "VERIFIED_FOR_SCOPE", 0, False),
        ("wrong-process", "open", "main", TARGET, HEAD, "VERIFIED_FOR_SCOPE", 0, False),
        ("wrong-mode", "open", "main", TARGET, HEAD, "VERIFIED_FOR_SCOPE", 0, False),
        ("closed", "closed", "main", TARGET, HEAD, "VERIFIED_FOR_SCOPE", 0, False),
        ("retargeted", "open", "other", TARGET, HEAD, "VERIFIED_FOR_SCOPE", 0, False),
        ("moved-base", "open", "main", OTHER, HEAD, "VERIFIED_FOR_SCOPE", 0, False),
        ("moved-head", "open", "main", TARGET, OTHER, "VERIFIED_FOR_SCOPE", 0, False),
        ("missing", "open", "main", TARGET, HEAD, "VERIFIED_FOR_SCOPE", 0, False),
        ("wrong-receipt", "open", "main", TARGET, HEAD, "VERIFIED_FOR_SCOPE", 0, False),
    ]
    for label, state, branch, target, head, decision, code, show in cases:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "outputs"
            summary = root / "job-summary"
            receipt = dict(schema="reprova.ci.v1", mode="ci", decision=decision, exit_code=code)
            if decision != "BLOCKED":
                receipt.update(target=TARGET, head=OTHER if label == "wrong-receipt" else HEAD)
            if label == "bad-block":
                receipt.update(target=OTHER, head=HEAD)
            if label == "wrong-mode":
                receipt["mode"] = "plan"
            if label != "missing":
                (root / "reprova.md").write_text("SAMPLE REPORT\n")
                payload = json.dumps(receipt) + "\n"
                (root / "reprova.json").write_text(payload * (2 if label == "multiple" else 1))
                (root / "reprova.exit").write_text(str(1 if label == "wrong-process" else code))
            proc = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", script],
                cwd=root,
                text=True,
                capture_output=True,
                timeout=15,
                env=dict(
                    PATH=os.environ["PATH"],
                    RUNNER_TEMP=tmp,
                    GITHUB_SHA=TARGET,
                    HEAD_SHA=HEAD,
                    PR="1",
                    GITHUB_REPOSITORY="example/demo",
                    GITHUB_REF_NAME="main",
                    GITHUB_OUTPUT=str(output),
                    GITHUB_STEP_SUMMARY=str(summary),
                    PR_STATE="\t".join((state, branch, target, head)),
                ),
            )
            assert (proc.returncode == 0) == show, (label, proc.stderr)
            if show:
                assert output.read_text().splitlines() == [
                    f"decision={decision}",
                    f"exit_code={code}",
                ]
                assert "SAMPLE REPORT" in summary.read_text()
            else:
                assert not output.exists()
                assert not summary.exists() or "SAMPLE REPORT" not in summary.read_text()
    print(f"{template.name} ({template.parent}) passed {len(cases)} synthetic PR checks")


def check_registry():
    content = Path(".github/workflows/publish.yml").read_text(encoding="utf8")
    step = content.split("Confirm both published SHA-256 digests", 1)[1]
    step = textwrap.dedent(step.split("run: |", 1)[1].split("\n      - name:", 1)[0])
    script = (
        """
    curl() {
        echo lookup >> attempts
        if [[ "$attempt" -lt "$FIRST_AVAILABLE" ]]; then return 1; fi
        cp response.json metadata.json
    }
    sleep() { :; }
    """
        + step
    )
    for scenario, first, expected in [
        ("match", 1, True),
        ("retry", 24, True),
        ("unavailable", 25, False),
        ("other-version", 1, False),
        ("partial", 1, False),
        ("mismatch", 1, False),
        ("withdrawn", 1, False),
    ]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "dist").mkdir()
            files = []
            for name in ("example.whl", "example.tar.gz"):
                data = name.encode()
                (root / "dist" / name).write_bytes(data)
                files.append(
                    dict(
                        filename=name,
                        yanked=False,
                        digests=dict(sha256=hashlib.sha256(data).hexdigest()),
                    )
                )
            info = dict(name="reprova-cli", version="1.0.0")
            if scenario == "other-version":
                info["version"] = "0.1.0"
            if scenario == "partial":
                files.pop()
            if scenario == "mismatch":
                files[0]["digests"]["sha256"] = "bad"
            if scenario == "withdrawn":
                files[1]["yanked"] = True
            (root / "response.json").write_text(json.dumps(dict(info=info, urls=files)))
            proc = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", script],
                cwd=root,
                capture_output=True,
                timeout=30,
                env=dict(PATH=os.environ["PATH"], VERSION="1.0.0", FIRST_AVAILABLE=str(first)),
            )
            assert (proc.returncode == 0) == expected, (scenario, proc.stderr)
            count = 24 if scenario in {"other-version", "partial"} else min(first, 24)
            assert len((root / "attempts").read_text().splitlines()) == count, scenario
    print("publish.yml passed 7 synthetic registry checks")


if __name__ == "__main__":
    for path in ("src/reprova/review.yml", "docs/examples/review.yml"):
        exercise(Path(path))
    check_registry()
