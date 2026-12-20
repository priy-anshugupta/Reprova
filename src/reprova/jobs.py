"""Durable, registry-scoped status for the HTTP and MCP front ends."""

import json
import time
import uuid
from contextlib import closing

from . import engine
from .domain import canonical, digest


class Journal:
    def __init__(self, config):
        self.scope = digest(canonical(config))
        self.owner = uuid.uuid4().hex
        with closing(engine.db()) as con, con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
              scope TEXT, request TEXT, id TEXT PRIMARY KEY, change_id TEXT, parent TEXT,
              owner TEXT, expires REAL, UNIQUE(scope,request));
            CREATE TABLE IF NOT EXISTS job_events (
              id TEXT, seq INTEGER, data TEXT, PRIMARY KEY(id,seq));
            """)

    def claim(self, key, token, change, parent):
        with closing(engine.db()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            entry = con.execute(
                "SELECT * FROM jobs WHERE scope=? AND request=?", (self.scope, key)
            ).fetchone()
            if entry:
                if (entry["change_id"], entry["parent"]) != (change, parent):
                    raise ValueError("Key already used for another request")
                return entry["id"]
            con.execute(
                "INSERT INTO jobs VALUES(?,?,?,?,?,?,?)",
                (self.scope, key, token, change, parent, self.owner, time.time() + 60),
            )
            return token

    def heartbeat(self):
        with closing(engine.db()) as con, con:
            con.execute(
                "UPDATE jobs SET expires=? WHERE owner=? AND expires>?",
                (time.time() + 60, self.owner, time.time()),
            )

    def record(self, status):
        token = status["run_id"]
        with closing(engine.db()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT * FROM jobs WHERE owner=? AND id=? AND expires>?",
                (self.owner, token, time.time()),
            ).fetchone()
            if not row:
                raise ValueError("Job lease expired")
            latest = con.execute(
                "SELECT seq,data FROM job_events WHERE id=? ORDER BY seq DESC LIMIT 1", (token,)
            ).fetchone()
            if latest and json.loads(latest["data"]) == status:
                return
            con.execute(
                "INSERT INTO job_events VALUES(?,?,?)",
                (token, latest["seq"] + 1 if latest else 1, json.dumps(status)),
            )
            if status["state"] in ("completed", "blocked", "cancelled"):
                con.execute("UPDATE jobs SET expires=0 WHERE id=?", (token,))

    def events(self, token, cursor=0):
        with closing(engine.db()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            job = con.execute(
                "SELECT expires,change_id FROM jobs WHERE id=? AND scope=?", (token, self.scope)
            ).fetchone()
            if not job:
                raise ValueError("Unknown session run ID")
            if 0 < job["expires"] <= time.time():
                latest = con.execute(
                    "SELECT seq,data FROM job_events WHERE id=? ORDER BY seq DESC LIMIT 1", (token,)
                ).fetchone()
                status = (
                    json.loads(latest["data"])
                    if latest
                    else dict(
                        run_id=token,
                        completed_trials=0,
                        total_trials=6 if job["change_id"] else 3,
                        evidence_id=None,
                        decision=None,
                    )
                )
                status.update(
                    state="blocked",
                    next_action="Worker interrupted. Review history and retry with a new key.",
                )
                con.execute(
                    "INSERT INTO job_events VALUES(?,?,?)",
                    (token, latest["seq"] + 1 if latest else 1, json.dumps(status)),
                )
                con.execute("UPDATE jobs SET expires=0 WHERE id=?", (token,))
            return [
                (r["seq"], json.loads(r["data"]))
                for r in con.execute(
                    "SELECT seq,data FROM job_events WHERE id=? AND seq>? ORDER BY seq",
                    (token, cursor),
                )
            ]

    def latest(self, token):
        events = self.events(token)
        if not events:
            raise ValueError("Worker is starting. Retry shortly")
        return events[-1][1]
