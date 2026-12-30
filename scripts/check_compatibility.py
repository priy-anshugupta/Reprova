"""Exercise a clean installed wheel using only the built-in trusted Python example."""

import json
import os
import platform
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path


def check():
    cli = Path(sys.executable).parent / ("reprova.exe" if os.name == "nt" else "reprova")
    with tempfile.TemporaryDirectory(prefix="Reprova check é ") as folder:
        root = Path(folder)

        def run(*args, expected=0):
            proc = subprocess.run(
                [str(cli), *args],
                cwd=root,
                text=True,
                encoding="utf8",
                env={**os.environ, "PYTHONUTF8": "1", "REPROVA_HOME": str(root / "store")},
                capture_output=True,
                timeout=300,
            )
            if proc.returncode != expected:
                raise RuntimeError(
                    f"{args} exited {proc.returncode}. {proc.stdout[-500:]} {proc.stderr[-500:]}"
                )
            return json.loads(proc.stdout)

        assert run("schema")["$id"] == "urn:reprova:case:v1"
        from reprova import sdk

        assert set(sdk.__all__) == {
            "Blocked",
            "inspect_run",
            "replay",
            "reproduce",
            "validate",
            "verify",
            "verify_suite",
        }
        bad = run("verify", "--case", "missing.json", "--json", expected=2)
        assert bad["exit_code"] == 2 and bad["reason_code"] == "INVALID_INPUT"
        rejected = run(
            "demo",
            "--change",
            "adjacent",
            "--trusted-local",
            "--out",
            "example",
            "--json",
            expected=1,
        )
        assert (
            rejected["reason_code"] == "PARTIAL_FIX" and rejected["decision"] == "CHANGES_REQUIRED"
        )
        exported = run("export", rejected["run_id"], "--out", "bundle", "--json")
        replay = run(
            "replay",
            "bundle",
            "--repo",
            "example",
            "--patch",
            "example/adjacent.diff",
            "--manifest",
            exported["manifest"],
            "--trusted-local",
            "--json",
        )
        assert replay["exit_code"] == 0 and replay["result"]["exit_code"] == 1
        assert replay["result"]["rows"] == rejected["rows"]
        assert sdk.validate(root / "example/case.json")["language"] == "python"
        fixed = run(
            "verify",
            rejected["run_id"],
            "--repo",
            "example",
            "--patch",
            "example/correct.diff",
            "--trusted-local",
            "--json",
        )
        assert fixed["decision"] == "VERIFIED_FOR_SCOPE" and fixed["seal"] == rejected["seal"]
        assert Path(fixed["report"]).is_file()
        print(
            json.dumps(
                dict(
                    system=platform.system(),
                    python=platform.python_version(),
                    package=version("reprova-cli"),
                    rejected=rejected["decision"],
                    matched=replay["replayed"],
                    fixed=fixed["decision"],
                )
            )
        )


if __name__ == "__main__":
    check()
