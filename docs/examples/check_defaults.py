"""Offline illustration for the Reprova PRD. Run with Python 3.10+ and pytest.
Only executes the fixed example strings below. No user code or network is needed.
This is a fixture check, not Reprova's proposed execution sandbox.
"""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

SOURCE = """from copy import deepcopy

def invoke(default, supplied=None):
    config = supplied if supplied is not None else {expression}
    config["events"].append("call")
    return tuple(config["events"])
"""
TESTS = """from demo import invoke

def test_empty():
    default = {"events": []}
    assert [invoke(default) for _ in range(2)] == [("call",)] * 2
    assert default == {"events": []}

def test_seeded():
    default = {"events": ["existing"]}
    want = ("existing", "call")
    assert [invoke(default) for _ in range(2)] == [want, want]
    assert default == {"events": ["existing"]}

def test_explicit():
    default = {"events": ["existing"]}
    supplied = {"events": ["given"]}
    assert invoke(default, supplied) == ("given", "call")
    assert default == {"events": ["existing"]}
"""
VARIANTS = {
    "shared": ("default", "FFP"),
    "shallow": ("default.copy()", "FFP"),
    "reset": ('{"events": []}', "PFP"),
    "copy": ("deepcopy(default)", "PPP"),
    "rebuild": ('{"events": list(default["events"])}', "PPP"),
}
NODES = ["test_empty", "test_seeded", "test_explicit"]


def run_once(expression):
    with tempfile.TemporaryDirectory(prefix="reprova-demo-") as directory:
        root = Path(directory)
        (root / "demo.py").write_bytes(SOURCE.format(expression=expression).encode())
        (root / "test_demo.py").write_bytes(TESTS.encode())
        (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
        env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONPATH=str(root))
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-c", "pytest.ini",
             "--confcutdir=.", "test_demo.py", "--junitxml=out.xml"],
            env=env, cwd=root, timeout=30, capture_output=True, text=True,
        )
        if proc.returncode not in (0, 1) or not (root / "out.xml").exists():
            raise RuntimeError(proc.stdout + proc.stderr)
        cases = ET.parse(root / "out.xml").findall(".//testcase")
        if sorted(c.get("name") for c in cases) != sorted(NODES):
            raise RuntimeError("Unexpected test inventory")
        results = {}
        for case in cases:
            if case.find("skipped") is not None or case.find("error") is not None:
                raise RuntimeError(proc.stdout)
            failure = case.find("failure")
            if failure is not None and "assert " not in failure.get("message", ""):
                raise RuntimeError(proc.stdout)
            results[case.get("name")] = "P" if failure is None else "F"
        row = "".join(results[name] for name in NODES)
        if proc.returncode != int("F" in row):
            raise RuntimeError("Inconsistent test report")
        return row


if __name__ == "__main__":
    print("test SHA-256", hashlib.sha256(TESTS.encode()).hexdigest())
    print("Order: empty, seeded, explicit. P = pass, F = assertion failure.")
    for name, (expression, expected) in VARIANTS.items():
        rows = [run_once(expression) for _ in range(3)]
        print(name.ljust(10), *rows, flush=True)
        if rows != [expected] * 3:
            raise SystemExit(f"{name} expected {expected}, received {rows}")
