# Local job API

The API and MCP server use the same approved registry and Docker runner. An HTTP client can request a registered comparison, reconnect to the event stream and read a summary. It cannot upload a patch, select a host path, change a rule, use host execution or publish a GitHub check.

## Start a session

Use a new directory for the demo. The final command prints a fresh bearer token to the local terminal and listens on 127.0.0.1. Keep the token private. The API rejects browser Origin headers and does not enable cross-origin requests.

~~~sh
uv run reprova demo --change correct --out api-lab
uv run reprova register --case api-lab/case.json --patch api-lab/correct.diff --patch api-lab/adjacent.diff --out .reprova/api.json
uv run --extra api reprova api --registry .reprova/api.json --port 8765
~~~

Use a separate terminal for the client. This Python example prompts for the token without echoing it or writing it to the command history. It needs httpx, included with Reprova.

~~~python
import getpass
import httpx

headers = {"Authorization": "Bearer " + getpass.getpass("Local token ")}
with httpx.Client(base_url="http://127.0.0.1:8765", headers=headers, trust_env=False, timeout=240) as api:
    catalog = api.get("/v1/catalog").raise_for_status().json()
    request = {"mode": "verify", "change_id": "adjacent",
               "case_id": catalog["case_id"], "revision": catalog["revision"]}
    job = api.post("/v1/runs", headers={"Idempotency-Key": "demo-1"},
                   json=request).raise_for_status().json()
    run_id = job["run_id"]
    with api.stream("GET", f"/v1/runs/{run_id}/events") as events:
        events.raise_for_status()
        for line in events.iter_lines():
            print(line)
    status = api.get(f"/v1/runs/{run_id}").raise_for_status().json()
    if status["state"] == "completed":
        print(api.get(f"/v1/artifacts/{run_id}").raise_for_status().json())
~~~

## Endpoints

| Request | Behavior |
| --- | --- |
| GET /v1/catalog | Lists case ID, sealed revision, policy and approved change IDs. |
| POST /v1/runs | Starts reproduce without a change ID or verify with a change ID. Returns 202. |
| GET /v1/runs/{id} | Shows trial counts, decision, persistent evidence ID and next action. |
| GET /v1/runs/{id}/events | Streams ordered server-sent events. Resume with Last-Event-ID. |
| POST /v1/runs/{id}/verify | Pass a change_id and a new Idempotency-Key to reuse a completed seal. |
| POST /v1/runs/{id}/cancel | Stops upcoming trials and requests termination of an active container. A completed run keeps its result. |
| GET /v1/artifacts/{id} | Returns verified outcomes for the job ID. Input values, source, paths and logs stay local. |

Use the job ID in all HTTP calls. The evidence ID is for CLI commands such as inspect and export. Creation requests require an Idempotency-Key containing up to 80 letters, digits, underscores or hyphens. Repeating the same request returns the earlier job. A conflicting key returns 409. Scope includes the registry paths and digests. HTTP and MCP clients sharing an identical registry and evidence directory also share history. A fresh token protects each server session.

A worker renews its 60-second lease every 15 seconds. After an interrupted process, a status lookup on a new server marks an expired lease blocked. Inspect history and Docker before retrying with a new key. No work is automatically resubmitted. Hard termination may require local cleanup. There is no distributed scheduling or remote access.

## Local evidence

Evidence defaults to .reprova under the launch directory. Set REPROVA_HOME consistently if starting the server and CLI in different directories. To build an offline comparison, pass several stored IDs to `reprova gallery RUN_A RUN_B --out review.html`. It verifies each bundle before rendering. Inspect run details for sensitive data before sharing. When a comparison fails after the base runs, a local .blocked.json diagnostic may contain raw observations.

Use `reprova purge RUN_ID` to preview the exact files and `reprova purge RUN_ID --confirm` to delete the verified local bundle and history entry. Exports, job event metadata, registries and blocked diagnostics remain separate. Purging evidence makes a previously linked job's detailed evidence unavailable.
