"""Exercise a wheel installed in a clean environment, from outside the source checkout."""

import json
import os
import subprocess
import sys
import tempfile
from importlib.metadata import distribution
from pathlib import Path


def run(directory, *args, expected=0, input=None):
    cli = Path(sys.executable).parent / ("reprova.exe" if os.name == "nt" else "reprova")
    proc = subprocess.run(
        [str(cli), *args],
        cwd=directory,
        text=True,
        input=input,
        capture_output=True,
        env={**os.environ, "REPROVA_HOME": str(directory / ".reprova"), "PYTHONUTF8": "1"},
        encoding="utf8",
        timeout=1500,
    )
    if proc.returncode != expected:
        raise RuntimeError(
            f"{args} exited {proc.returncode}: {proc.stdout[-600:]} {proc.stderr[-600:]}"
        )
    return proc.stdout


def smoke():
    from reprova.bootstrap import resources

    dist = distribution("reprova-cli")
    source = Path(__file__).resolve().parents[1]
    for profile in ("runner", "node", "java", "go"):
        for name, content in resources(profile).items():
            folder = source / "runner"
            path = (folder if profile == "runner" else folder / profile) / name
            assert content == path.read_bytes(), f"Runner resource mismatch: {profile}/{name}"
    assert dist.locate_file("reprova/review.yml").is_file()
    print(f"Wheel {dist.version} contains every runner profile and workflow", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        assert run(root, "--version").strip() == f"reprova-cli {dist.version}"
        for args in (("--patch", "missing.diff"), ("--case", "missing.json"), ("--unknown",)):
            error = json.loads(run(root, "verify", *args, "--json", expected=2))
            assert error["exit_code"] == 2 and error["error"]
            assert error["schema"] == "reprova.error.v1" and error["reason_code"] == "INVALID_INPUT"
        run(root, "setup")
        run(root, "doctor", "--json")
        run(root, "workflow")
        assert (root / ".github/workflows/reprova.yml").is_file()
        # Fresh setup should never need to import application code from the host.
        (root / "fees.py").write_text("def fee(n):\n    return n\n")
        run(
            root,
            "init",
            "--auto",
            "--file",
            "fees.py",
            "--function",
            "fee",
            input="Clamp negative fees to zero\n[-1]\n-1\n0\n[1]\n1\ny\ny\n",
        )

        def git(*args):
            return (
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "core.autocrlf=false",
                        "-c",
                        "commit.gpgsign=false",
                        "-c",
                        "user.name=Smoke",
                        "-c",
                        "user.email=smoke@example.invalid",
                        *args,
                    ],
                    cwd=root,
                    stdout=subprocess.PIPE,
                    check=True,
                    timeout=30,
                )
                .stdout.decode()
                .strip()
            )

        git("init", "-q", "-b", "main")
        git("add", "fees.py", "reprova.json")
        git("commit", "-qm", "Original")
        target = git("rev-parse", "HEAD")
        assert json.loads(run(root, "schema"))["$id"] == "urn:reprova:case:v1"
        validated = json.loads(run(root, "validate", "--case", "reprova.json", "--json"))
        assert validated["exit_code"] == 0 and validated["checks"]

        def check_ci(name, decision, exit_code):
            head = git("rev-parse", "HEAD")
            summary = root / f"{name}.md"
            raw = run(
                root,
                "ci",
                "--json",
                "--mixed",
                "--case",
                "reprova.json",
                "--target",
                target,
                "--head",
                head,
                "--summary",
                str(summary),
                expected=exit_code,
            )
            receipt = json.loads(raw)
            assert receipt["schema"] == "reprova.ci.v1" and receipt["scoped"]
            assert receipt["decision"] == decision and receipt["exit_code"] == exit_code
            assert receipt["target"] == target and receipt["head"] == head
            assert len(receipt["case_sha256"]) == 64
            assert all(
                set(row) == {"id", "base", "candidate", "finding"} for row in receipt["checks"]
            )
            report = summary.read_text(encoding="utf8")
            assert all(token in report for token in (decision, target, head))
            print(f"Installed CI summary for {name}: {decision}", flush=True)

        git("switch", "-qc", "proposed")
        (root / "fees.py").write_text("def fee(n):\n    return 0 if n == -1 else n\n")
        weak = json.loads(run(root, "verify", "--json", expected=1))
        assert weak["decision"] == "CHANGES_REQUIRED"
        from reprova import sdk

        assert sdk.validate(root / "reprova.json") == validated
        assert weak["producer"] == dist.version
        assert any(
            row["input"]["args"] == [-2] and row["finding"] == "PARTIAL_FIX" for row in weak["rows"]
        )
        assert Path(run(root, "report").strip()).is_file()
        key = next(row["id"] for row in weak["rows"] if row["finding"] == "PARTIAL_FIX")
        run(root, "export-test", weak["run_id"], "--check", key, "--out", "test_saved.py")

        def check_export(expected):
            test = subprocess.run(
                [sys.executable, "-I", "-m", "pytest", "-q", "test_saved.py"],
                cwd=root,
                env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
                capture_output=True,
                timeout=90,
            )
            assert test.returncode == expected, (test.stdout, test.stderr)
            if expected:
                assert b"reprova: expected output" in test.stdout

        check_export(1)
        git("commit", "-qam", "Handle only the reported input")
        check_ci("partial", "CHANGES_REQUIRED", 1)
        (root / "fees.py").write_text("def fee(n):\n    return max(0, n)\n")
        git("commit", "-qam", "Clamp fees")
        good = json.loads(run(root, "review", "--base", "main", "--head", "HEAD", "--json"))
        assert good["decision"] == "VERIFIED_FOR_SCOPE"
        assert good["review"]["ready"]
        check_ci("complete", "VERIFIED_FOR_SCOPE", 0)
        check_export(0)
        print("Installed CLI rejected the partial fix and accepted the complete fix.", flush=True)
        preview = json.loads(run(root, "preserve", good["run_id"], "--json"))
        assert preview["saved"] is None
        run(root, "preserve", good["run_id"], "--approve", "--out", "next.json")
        assert json.loads((root / "next.json").read_bytes()) == preview["case"]
        # Only this temporary example repository is changed.
        (root / "reprova.json").write_bytes((root / "next.json").read_bytes())
        git("commit", "-qam", "Keep verified behavior")
        fixed = git("rev-parse", "HEAD")
        for code, expected, decision in (
            ("max(n, 0)", 0, "NO_REGRESSION_OBSERVED"),
            ("0 if n == -1 else n", 1, "CHANGES_REQUIRED"),
        ):
            (root / "fees.py").write_text(f"def fee(n):\n    return {code}\n")
            git("commit", "-qam", "Exercise subsequent change")
            result = json.loads(
                run(root, "verify", "--base", fixed, "--head", "HEAD", "--json", expected=expected)
            )
            assert result["decision"] == decision
            if expected:
                assert any(r["id"] == key and r["finding"] == "REGRESSION" for r in result["rows"])
        print("Exported test and both subsequent PR comparisons passed.", flush=True)


if __name__ == "__main__":
    smoke()
