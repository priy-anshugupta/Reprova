"""Optional local MCP adapter. Only the operator can register inputs."""

import json
import re
import threading
import uuid
from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import engine
from .domain import Blocked, Case, canonical, digest
from .jobs import Journal
from .runner import cancellation
from .trees import snapshot


def read_patch(path):
    with path.open("rb") as stream:
        raw = stream.read(2_000_001)
    if not 0 < len(raw) <= 2_000_000:
        raise Blocked("Patch outside size limit")
    return raw


def register(case_path, patches, out):
    """Only called by the CLI in a separate, operator-authorized step."""
    case = Case.load(case_path)
    files = snapshot(case, case_path.parent / case.repo_path)
    seal, _ = engine.prepare(case, files)
    changes = {}
    for path in patches:
        key = path.stem
        if not re.fullmatch("[A-Za-z0-9_-]{1,64}", key) or key in changes:
            raise ValueError("Use unique simple patch names")
        changes[key] = dict(path=str(path.resolve()), sha256=digest(read_patch(path)))
    registry = dict(
        case=str(case_path.resolve()),
        case_id=case.id,
        revision=digest(canonical(seal)),
        policy="docker",
        changes=changes,
    )
    with out.open("x", encoding="utf8") as stream:
        json.dump(registry, stream, indent=2)
    return dict(
        case_id=case.id, revision=registry["revision"], policy="docker", changes=list(changes)
    )


@dataclass
class Job:
    change: str | None
    parent: str | None
    state: str = "queued"
    completed: int = 0
    record: str | None = None
    decision: str | None = None
    stop: threading.Event = field(default_factory=threading.Event)


class Service:
    def __init__(self, registry: Path):
        self.config = json.loads(registry.read_bytes())
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.lock = threading.RLock()
        self.jobs: dict[str, Job] = {}
        self.keys = {}
        self.log = Journal(self.config)
        self.shutdown = threading.Event()
        self.heartbeat = threading.Thread(target=self.renew, daemon=True)
        self.heartbeat.start()

    def renew(self):
        while not self.shutdown.wait(15):
            self.log.heartbeat()

    def submit(self, case_id, revision, policy, key, change=None, parent=None):
        cfg = self.config
        if (case_id, revision, policy) != (cfg["case_id"], cfg["revision"], "docker"):
            raise ValueError("Unknown case revision or policy")
        if change is not None and change not in cfg["changes"]:
            raise ValueError("Unknown change")
        if not re.fullmatch("[A-Za-z0-9_-]{1,80}", key):
            raise ValueError("Specify an idempotency key")
        with self.lock:
            if parent is not None and self.status(parent)["state"] != "completed":
                raise ValueError("Finish the earlier check first")
            if key in self.keys:
                token = self.keys[key]
                job = self.jobs[token]
                if (job.change, job.parent) != (change, parent):
                    raise ValueError("Key already used for another request")
                return self.status(token)
            if (
                len(self.jobs) >= 100
                or sum(j.state in ("queued", "running", "cancelling") for j in self.jobs.values())
                >= 4
            ):
                raise ValueError("Session budget exhausted or queue full")
            token = "job_" + uuid.uuid4().hex[:16]
            existing = self.log.claim(key, token, change, parent)
            if existing != token:
                return self.status(existing)
            self.keys[key] = token
            self.jobs[token] = job = Job(change, parent)
            self.log.record(self.status(token))
            self.pool.submit(self.execute, token, job)
            return self.status(token)

    def execute(self, token, job):
        cfg = self.config

        def progress(count):
            with self.lock:
                job.completed = count
                if job.stop.is_set():
                    raise CancelledError
                job.state = "running"
                self.log.record(self.status(token))

        def read_change():
            entry = cfg["changes"][job.change]
            patch = read_patch(Path(entry["path"]))
            if digest(patch) != entry["sha256"]:
                raise Blocked("Change digest mismatch")
            return patch

        with self.lock:
            if job.stop.is_set():
                return
            job.state = "running"
        context = cancellation.set(job.stop)
        try:
            progress(0)
            path = Path(cfg["case"])
            case = Case.load(path)
            if case.preservation and job.change is None:
                raise Blocked("Cannot reproduce a preservation-only case")
            files = snapshot(case, path.parent / case.repo_path)
            prior = self.result(job.parent) if job.parent else None
            result = engine.run(
                case,
                files,
                patch=read_change if job.change else None,
                required_seal=cfg["revision"],
                prior=prior,
                progress=progress,
                label=job.change,
            )
            with self.lock:
                job.completed = 6 if job.change else 3
                job.record = result["run_id"]
                job.decision = result["decision"]
                job.state = "completed"
        except CancelledError:
            with self.lock:
                job.state = "cancelled"
        except Exception:
            # Never send exceptions, paths, repository output or tracebacks over MCP.
            with self.lock:
                job.state = "blocked"
        finally:
            cancellation.reset(context)
            with self.lock:
                try:
                    self.log.record(self.status(token))
                except ValueError:
                    job.state = "blocked"
                    job.decision = job.record = None

    def get(self, token):
        if token not in self.jobs:
            raise ValueError("Unknown session run ID")
        return self.jobs[token]

    def status(self, token):
        with self.lock:
            if token not in self.jobs:
                return self.log.latest(token)
            job = self.get(token)
            return dict(
                run_id=token,
                state=job.state,
                completed_trials=job.completed,
                total_trials=6 if job.change else 3,
                decision=job.decision,
                evidence_id=job.record,
                next_action={
                    "completed": "Read evidence",
                    "blocked": "Check registration, runner and inputs locally",
                    "cancelled": "Submit a new request if needed",
                }.get(job.state, "Poll status"),
            )

    def result(self, token):
        record = self.status(token)["evidence_id"]
        if not record:
            raise ValueError("No completed evidence")
        try:
            return json.loads((engine.stored(record) / "result.json").read_bytes())
        except Exception:
            raise ValueError("Evidence unavailable or changed") from None

    def evidence(self, token):
        result = self.result(token)
        fields = ("id", "role", "base", "candidate", "finding")
        return dict(
            decision=result["decision"],
            reproduction=result["reproduction"],
            seal=result["seal"],
            patch=result["patch"],
            rows=[{k: row[k] for k in fields} for row in result["rows"]],
        )

    def cancel(self, token):
        with self.lock:
            if token not in self.jobs:
                snapshot = self.status(token)
                if snapshot["state"] in ("running", "queued", "cancelling"):
                    raise ValueError("Cancel through the active worker")
                return snapshot
            job = self.get(token)
            if job.state in ("queued", "running"):
                job.stop.set()
                job.state = "cancelled" if job.state == "queued" else "cancelling"
                self.log.record(self.status(token))
            return self.status(token)

    def close(self):
        with self.lock:
            for token in self.jobs:
                self.cancel(token)
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.shutdown.set()
        self.heartbeat.join()


def serve(registry):
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:
        raise Blocked("Install reprova-cli[mcp] or run uv run --extra mcp reprova mcp") from None

    service = Service(registry)
    server = FastMCP("Reprova")

    @server.tool()
    def reprova_catalog() -> dict[str, Any]:
        """List registered identifiers. Only Docker execution is available."""
        cfg = service.config
        return dict(
            case_id=cfg["case_id"],
            revision=cfg["revision"],
            policy="docker",
            changes=list(cfg["changes"]),
        )

    @server.tool()
    def reprova_reproduce(
        case_id: str, revision: str, policy: str, idempotency_key: str
    ) -> dict[str, Any]:
        """Start three trials against the registered base."""
        return service.submit(case_id, revision, policy, idempotency_key)

    @server.tool()
    def reprova_verify(
        case_id: str,
        revision: str,
        policy: str,
        change_id: str,
        idempotency_key: str,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """Compare a registered change, optionally reusing a completed session seal."""
        return service.submit(case_id, revision, policy, idempotency_key, change_id, run_id)

    @server.tool()
    def reprova_status(run_id: str) -> dict[str, Any]:
        """Poll a session job and find the persistent evidence ID on completion."""
        return service.status(run_id)

    @server.tool()
    def reprova_evidence(run_id: str) -> dict[str, Any]:
        """Return verified outcomes without logs, input values or repository paths."""
        return service.evidence(run_id)

    @server.tool()
    def reprova_cancel(run_id: str) -> dict[str, Any]:
        """Cancel pending trials. An active final trial can still finish."""
        return service.cancel(run_id)

    try:
        server.run(transport="stdio")
    finally:
        service.close()
