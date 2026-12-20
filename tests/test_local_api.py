import asyncio
import json
import os
from contextlib import closing

import httpx
import pytest

from reprova import engine
from reprova.demo import fixture
from reprova.jobs import Journal
from reprova.service import Service, register
from reprova.trees import materialize


def test_lost_worker(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROVA_HOME", str(tmp_path))
    journal = Journal({"case": "demo"})
    job = journal.claim("key", "job_a", "change", None)
    journal.record({"run_id": job, "state": "queued"})
    with closing(engine.db()) as db, db:
        db.execute("UPDATE jobs SET expires=1")
    assert journal.latest(job)["state"] == "blocked"
    assert len(journal.events(job)) == 2
    assert journal.claim("key", "other", "change", None) == job
    with pytest.raises(ValueError):
        journal.record({"run_id": job, "state": "completed"})
    with pytest.raises(ValueError):
        Journal({"case": "other"}).latest(job)


def test_api(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    asyncio.run(exercise_api(tmp_path, monkeypatch))


async def exercise_api(tmp_path, monkeypatch):

    from reprova.api import create

    monkeypatch.setenv("REPROVA_HOME", str(tmp_path / "evidence"))
    live = os.getenv("REPROVA_TEST_DOCKER") == "1"
    if not live:
        monkeypatch.setattr(engine, "runtime", lambda *args: dict(kind="docker", image="test"))
        monkeypatch.setattr(
            engine, "trial", lambda *args: (_ for _ in ()).throw(ValueError("unavailable"))
        )
    case, files, diffs = fixture("coupons")
    materialize(tmp_path, files)
    path = tmp_path / "case.json"
    path.write_text(case.model_dump_json(exclude_unset=True), encoding="utf8")
    diff = tmp_path / "correct.diff"
    diff.write_bytes(diffs["correct"])
    registry = tmp_path / "catalog.json"
    cfg = register(path, [diff], registry)
    secret = "x" * 48
    headers = {"Authorization": "Bearer " + secret, "Idempotency-Key": "issue1"}
    data = dict(case_id=case.id, revision=cfg["revision"], mode="verify", change_id="correct")
    service = Service(registry)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create(service, secret)), base_url="http://127.0.0.1"
        ) as client:
            assert (await client.get("/v1/catalog")).status_code == 401
            client.headers.update(headers)
            assert (
                await client.get("/v1/catalog", headers={"Origin": "https://example.com"})
            ).status_code == 401
            assert (await client.post("/v1/runs", json={**data, "repo": "/"})).status_code == 422
            response = await client.post("/v1/runs", json=data)
            assert response.status_code == 202
            job = response.json()["run_id"]
            assert (
                await client.post("/v1/runs", json={**data, "mode": "reproduce", "change_id": None})
            ).status_code == 409
            events = (await client.get(f"/v1/runs/{job}/events")).text
            states = [
                json.loads(line[6:]) for line in events.splitlines() if line.startswith("data: ")
            ]
            assert states[0]["state"] == "queued"
            assert states[-1]["state"] == ("completed" if live else "blocked")
            assert len(
                (
                    await client.get(f"/v1/runs/{job}/events", headers={"Last-Event-ID": "1"})
                ).text.split("data: ")
            ) == len(states)
            if live:
                evidence = (await client.get("/v1/artifacts/" + job)).json()
                assert evidence["decision"] == "VERIFIED_FOR_SCOPE"
                assert "input" not in str(evidence)
                token = (
                    await client.post(
                        "/v1/runs", headers={"Idempotency-Key": "cancelme"}, json=data
                    )
                ).json()["run_id"]
                await asyncio.sleep(1)
                (await client.post("/v1/runs/" + token + "/cancel"))
                assert (
                    '"state": "cancelled"'
                    in (await client.get("/v1/runs/" + token + "/events")).text
                )
    finally:
        service.close()
    restored = Service(registry)
    try:
        response = restored.submit(case.id, cfg["revision"], "docker", "issue1", "correct")
        assert response == states[-1] and not restored.jobs
    finally:
        restored.close()
