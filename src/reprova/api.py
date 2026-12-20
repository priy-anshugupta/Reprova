"""Local, authenticated API over the same registered Docker inputs as MCP."""

import asyncio
import json
import secrets
import sys
from typing import Literal

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse

from .domain import Strict
from .service import Service


class Submission(Strict):
    mode: Literal["verify", "reproduce"]
    case_id: str
    revision: str
    policy: Literal["docker"] = "docker"
    change_id: str | None = None


class Comparison(Strict):
    change_id: str


def problem(status, reason, stage="request", run_id=None):
    return JSONResponse(
        dict(code=status, stage=stage, reason=reason, run_id=run_id, retryable=status == 429),
        status_code=status,
        headers={"Retry-After": "3"} if status == 429 else {},
    )


def create(service, token):
    if len(token) < 32:
        raise ValueError("Use a fresh random session secret")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    cfg = service.config

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        auth = request.headers.get("authorization", "")
        if "origin" in request.headers or not secrets.compare_digest(
            auth.encode(), ("Bearer " + token).encode()
        ):
            return problem(401, "Session authentication required")
        if request.method == "POST":
            size = request.headers.get("content-length", "0")
            if (
                "transfer-encoding" in request.headers
                or not size.isdecimal()
                or len(size) > 5
                or int(size) > 8192
            ):
                return problem(413, "Request exceeds 8 KiB")
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return problem(422, "Check request fields and Idempotency-Key")

    @app.exception_handler(ValueError)
    async def failed(request, exc):
        message = str(exc)
        status = (
            404
            if "Unknown session" in message
            else 429
            if "queue full" in message
            else 409
            if any(
                x in message
                for x in ("Key already", "earlier check", "No completed", "active worker")
            )
            else 422
        )
        return problem(status, message, run_id=request.path_params.get("run_id"))

    @app.get("/v1/catalog")
    def catalog():
        return dict(
            case_id=cfg["case_id"],
            revision=cfg["revision"],
            changes=list(cfg["changes"]),
            policy="docker",
        )

    @app.post("/v1/runs", status_code=202)
    def begin(body: Submission, idempotency_key: str = Header()):
        if (body.mode == "verify") != (body.change_id is not None):
            raise ValueError("Only verify requires a change_id")
        return service.submit(
            body.case_id, body.revision, body.policy, idempotency_key, body.change_id
        )

    @app.post("/v1/runs/{run_id}/verify", status_code=202)
    def verify(run_id: str, body: Comparison, idempotency_key: str = Header()):
        return service.submit(
            cfg["case_id"], cfg["revision"], "docker", idempotency_key, body.change_id, run_id
        )

    @app.post("/v1/runs/{run_id}/cancel")
    def cancel(run_id: str):
        return service.cancel(run_id)

    @app.get("/v1/runs/{run_id}")
    def status(run_id: str):
        return service.status(run_id)

    @app.get("/v1/artifacts/{run_id}")
    def evidence(run_id: str):
        return service.evidence(run_id)

    @app.get("/v1/runs/{run_id}/events")
    async def events(run_id: str, last_event_id: int = Header(default=0, ge=0, le=1000000)):
        service.status(run_id)

        async def stream():
            cursor = last_event_id
            while True:
                batch = await asyncio.to_thread(service.log.events, run_id, cursor)
                for seq, data in batch:
                    yield f"id: {seq}\ndata: {json.dumps(data)}\n\n"
                    cursor = seq
                    if data["state"] in ("completed", "blocked", "cancelled"):
                        return
                if not batch and service.status(run_id)["state"] in (
                    "completed",
                    "blocked",
                    "cancelled",
                ):
                    if not service.log.events(run_id, cursor):
                        return
                await asyncio.sleep(0.4)

        return StreamingResponse(stream(), media_type="text/event-stream")

    return app


def serve(registry, port):
    import uvicorn

    token = secrets.token_urlsafe(32)
    service = Service(registry)
    try:
        print(f"Local session token (keep private)  {token}", file=sys.stderr, flush=True)
        uvicorn.run(
            create(service, token),
            host="127.0.0.1",
            port=port,
            access_log=False,
            proxy_headers=False,
        )
    finally:
        service.close()
