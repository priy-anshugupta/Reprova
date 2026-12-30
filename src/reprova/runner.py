"""A fresh read-only Linux container per repeat, or explicitly trusted local test runs."""

import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import CancelledError
from contextvars import ContextVar
from pathlib import Path

from .domain import GENERATED, Blocked, Case, canonical, digest, parse_json
from .trees import hashes, materialize

WORKER = Path(__file__).with_name("_worker.py")
NATIVE_WORKER = Path(__file__).with_name("_native_worker.py")


def worker_path(case):
    return WORKER if case.language == "python" else NATIVE_WORKER


cancellation = ContextVar("cancellation", default=None)


class MissingRunner(Blocked):
    """Only an explicitly absent image may trigger setup."""


def runtime(case: Case, local: bool):
    worker = digest(worker_path(case).read_bytes())
    if local and case.language != "python":
        raise Blocked("Native language adapters require Docker")
    if local:
        import pytest

        return dict(
            kind="trusted-local", python=sys.version, pytest=pytest.__version__, worker=worker
        )
    try:
        inspection = subprocess.run(
            ["docker", "image", "inspect", case.runner_image, "--format", "{{.Id}}"],
            timeout=20,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        raise Blocked("Cannot launch Docker. Check the Docker CLI installation and PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise Blocked("Docker image inspection timed out. Check the Docker engine.") from exc
    if inspection.returncode and not re.search(
        r"no such (?:image|object)|image .* not found", inspection.stderr, re.I
    ):
        raise Blocked(
            "Cannot inspect the runner. Check the Docker engine, context and permissions."
        )
    if inspection.returncode:
        raise MissingRunner(
            f"Missing runner {case.runner_image}. Run reprova setup for bundled runners or prepare your custom image."
        )
    image = inspection.stdout.strip()
    if not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise Blocked("Docker returned an invalid image identity.")
    result = dict(kind="docker", image=image, worker=worker)
    if case.language != "python":
        result.update(language=case.language, framework=case.test_framework)
    return result


def execute(folder: Path, backend, timeout):
    local = backend["kind"] == "trusted-local"
    label = "rv-" + uuid.uuid4().hex
    if local:
        cmd = [sys.executable, "-I", "-B", "worker.py"]
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "TEMP", "TMP", "PATH", "WINDIR", "LANG", "TMPDIR"}
        }
    else:
        cmd = [
            "docker",
            "run",
            "--rm",
            "--name",
            label,
            "--network",
            "none",
            "--read-only",
            "--user",
            "65534:65534",
            "--cpus",
            "2",
            "--memory",
            "1g",
            "--pids-limit",
            "128",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=512m,mode=1777"
            if "language" in backend
            else "/tmp:rw,nosuid,nodev,size=96m,mode=1777",
            "--mount",
            f"type=bind,source={folder},target=/case,readonly",
            "--workdir",
            "/case",
            "--entrypoint",
            "python",
            backend["image"],
            "-I",
            "-B",
            "worker.py",
        ]
        if backend.get("language") == "go":
            # Go executes a freshly linked test binary. Keep the rest of /tmp noexec.
            cmd[cmd.index("--mount") : cmd.index("--mount")] = [
                "--tmpfs",
                "/go-build:rw,exec,nosuid,nodev,size=192m,mode=1777",
                "--env",
                "GOTMPDIR=/go-build",
            ]
        env = None
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        cwd=folder,
        env=env,
    )
    output = bytearray()

    def drain():
        for chunk in iter(lambda: proc.stdout.read(65536), b""):
            output.extend(chunk)
            if len(output) > 1_048_576:
                proc.kill()
                break

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    try:
        stop = cancellation.get()
        deadline = time.monotonic() + timeout
        while proc.poll() is None:
            if stop is not None and stop.is_set():
                raise CancelledError
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(cmd, timeout)
            try:
                proc.wait(timeout=min(0.25, remaining) if stop else remaining)
            except subprocess.TimeoutExpired:
                if not stop:
                    raise
    except subprocess.TimeoutExpired as exc:
        raise Blocked("Worker deadline exceeded") from exc
    finally:
        if proc.poll() is None or len(output) > 1_048_576:
            proc.kill()
            if not local:
                subprocess.run(["docker", "rm", "-f", label], capture_output=True, timeout=15)
            proc.wait()
        reader.join(timeout=2)
    if len(output) > 1_048_576 or reader.is_alive():
        raise Blocked("Worker exceeded output limit")
    text = output.decode("utf8", errors="replace")
    reports = [
        s.removeprefix("REPROVA_RESULT=")
        for s in text.splitlines()
        if s.startswith("REPROVA_RESULT=")
    ]
    if proc.returncode or len(reports) != 1:
        raise Blocked(
            "Missing or invalid worker report. " + text[-350:].replace(str(folder), "<case>")
        )
    return parse_report(reports[0])


def parse_report(payload):
    try:
        report = parse_json(payload)
    except (ValueError, RecursionError) as exc:
        raise Blocked("Malformed worker JSON") from exc
    if (
        not isinstance(report, dict)
        or type(report.get("exit")) is not int
        or not isinstance(report.get("errors"), list)
        or not isinstance(report.get("events"), list)
        or not all(
            isinstance(event, dict)
            and isinstance(event.get("node"), str)
            and event.get("phase") in ("setup", "call", "teardown")
            and event.get("outcome") in ("passed", "failed", "skipped", "xfail")
            and (event["outcome"] != "passed" or not {"error", "exception"}.intersection(event))
            and isinstance(event.get("error", ""), str)
            and (event["outcome"] != "failed" or "error" in event)
            for event in report["events"]
        )
    ):
        raise Blocked("Malformed worker report")
    return report


def classify(check, phases, generated=GENERATED):
    if [p["phase"] for p in phases] != ["setup", "call", "teardown"]:
        return "INVALID"
    setup, call, end = phases
    if setup["outcome"] != "passed" or end["outcome"] != "passed":
        return "INVALID"
    if call["outcome"] == "passed":
        return "PASS"
    if call["outcome"] != "failed" or call.get("exception") != "AssertionError":
        return "INVALID"
    expected_file = check.node.split("::")[0].split("/")[-1] if check.node else generated
    if call.get("test_file") is not None:
        if call["test_file"] != (check.node.split("::")[0] if check.node else generated):
            return "UNRELATED"
    elif not str(call.get("where", "")).startswith(expected_file + ":"):
        return "UNRELATED"
    if check.node:
        return "FAIL" if check.failure and check.failure in call["error"] else "UNRELATED"
    if (
        "actual" not in call
        or "expected" not in call
        or "reprova: expected output" not in call["error"]
    ):
        return "UNRELATED"
    if canonical(call["expected"]) != canonical(check.expected):
        return "UNRELATED"
    return "FAIL"


def trial(case, files, nodes, backend, *, targets=None):
    worker = worker_path(case).read_bytes()
    if digest(worker) != backend["worker"]:
        raise Blocked("Worker changed after the run was sealed")
    with tempfile.TemporaryDirectory(prefix="reprova-") as tmp:
        d = Path(tmp)
        d.chmod(0o755)
        if "worker.py" in files:
            raise ValueError("worker.py is reserved")
        materialize(d, files)
        request = dict(
            nodes=list(nodes.values()),
            import_root=case.import_root,
            modules=sorted({c.call.rsplit(".", 1)[0] for c in case.checks if c.call}),
        )
        if targets is not None:
            request["targets"] = targets
        if case.language != "python":
            request.update(
                expected={nodes[c.id]: c.expected for c in case.checks if c.call},
                language=case.language,
                framework=case.test_framework,
                typescript_strict=case.typescript_strict,
                files=list(files),
                generated=case.adapter.generated,
            )
        (d / "request.json").write_bytes(canonical(request))
        (d / "worker.py").write_bytes(worker)
        result = execute(d, backend, case.timeout)
        if hashes({k: (d / k).read_bytes() for k in files}) != hashes(files):
            raise Blocked("Worker modified the snapshot")
    records = result["events"]
    if result["errors"] and case.adapter.image == "node":
        details = str(result["errors"])
        for reason in ("unsafe integer result", "result cannot round-trip through JSON"):
            if "Reprova: " + reason in details:
                raise Blocked(f"JavaScript {reason}. Use a supplied test for this value.")
    if result["errors"] or result["exit"] not in (0, 1):
        raise Blocked("Collection or import failure: " + str(result["errors"])[:700])
    if set(nodes.values()) != {r["node"] for r in records}:
        raise Blocked("Unexpected test inventory")
    if case.language == "python" and [r["node"] for r in records if r["phase"] == "setup"] != list(
        nodes.values()
    ):
        raise Blocked("pytest changed the requested test order or repeated a node")
    if bool(result["exit"]) != any(r.get("outcome") == "failed" for r in records):
        raise Blocked("Inconsistent test report")
    by_node = {name: [] for name in nodes.values()}
    for item in records:
        by_node[item["node"]].append(item)
    row = {}
    for c in case.checks:
        phases = by_node[nodes[c.id]]
        for item in phases:
            if case.language != "python" and c.call and item["phase"] == "call":
                if "actual" not in item or "expected" not in item:
                    raise Blocked("Missing native call evidence")
                if canonical(item["expected"]) != canonical(c.expected):
                    raise Blocked("Worker expectation differs from the reviewed case")
                same = canonical(item["actual"]) == canonical(c.expected)
                if same != (item["outcome"] == "passed"):
                    raise Blocked("Native assertion and recorded value disagree")
            if "error" in item:
                item["error"] = item["error"].replace(tmp, "<case>")
        row[c.id] = dict(status=classify(c, phases, case.adapter.generated), phases=phases)
    return row


def summarize(trials):
    summary = {}
    for key in trials[0]:
        values = [row[key] for row in trials]
        signatures = {
            canonical(
                (
                    v["status"],
                    [{k: x for k, x in p.items() if k != "duration"} for p in v["phases"]],
                )
            )
            for v in values
        }
        summary[key] = values[0]["status"] if len(signatures) == 1 else "FLAKY"
    return summary
