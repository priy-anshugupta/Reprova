"""An explicit publisher process. Never execute reviewed code or start a worker here."""

import json
import os
import re

import httpx

from . import engine
from .ci import inputs, summary
from .domain import Blocked, canonical, digest
from .trees import hashes, revision_diff, snapshot


def payload(result, target, head):
    conclusion = {
        "VERIFIED_FOR_SCOPE": "success",
        "NO_REGRESSION_OBSERVED": "success",
        "CHANGES_REQUIRED": "failure",
    }.get(result["decision"], "neutral")
    key = digest(canonical([target, head, result["seal"], result["patch"], result["decision"]]))
    return dict(
        name="Reprova",
        head_sha=head,
        external_id=key,
        status="completed",
        conclusion=conclusion,
        output=dict(title=result["decision"], summary=summary(result, target, head)),
    )


def send(client, repository, number, target, body):
    prefix = f"/repos/{repository}"
    head = body["head_sha"]
    # A rerun can have moved off the first page. Build each request locally
    # and never submit a new check if we could not finish the lookup.
    duplicate = False
    for page in range(1, 11):
        previous = client.get(
            f"{prefix}/commits/{head}/check-runs",
            params={"check_name": "Reprova", "filter": "all", "per_page": 100, "page": page},
        )
        if previous.status_code in (401, 403, 404):
            return "NO_ACCESS"
        data = previous.raise_for_status().json()
        checks = data["check_runs"]
        duplicate = any(
            row.get("external_id") == body["external_id"] and row.get("head_sha") == head
            for row in checks
        )
        if duplicate or ("next" not in previous.links and data.get("total_count", 0) <= page * 100):
            break
    else:
        raise Blocked("Incomplete GitHub check history")
    current = client.get(f"{prefix}/pulls/{number}")
    if current.status_code in (401, 403, 404):
        return "NO_ACCESS"
    pr = current.raise_for_status().json()
    if pr["state"] != "open" or pr["head"]["sha"] != head or pr["base"]["sha"] != target:
        return "SUPERSEDED"
    if duplicate:
        return "ALREADY_REPORTED"
    response = client.post(f"{prefix}/check-runs", json=body)
    if response.status_code in (401, 403, 404):
        return "NO_ACCESS"
    if response.raise_for_status().json()["head_sha"] != head:
        raise Blocked("Unexpected publication revision")
    return "PUBLISHED"


def publish(run_id, repo, path, pr, target, head, submit):
    match = re.fullmatch(r"([A-Za-z0-9_-]+/[A-Za-z0-9_.-]+)#([1-9][0-9]*)", pr)
    if not match or ".." in pr:
        raise ValueError("Expected owner/repository#number")
    folder = engine.stored(run_id)
    result = json.loads((folder / "result.json").read_bytes())
    seal = json.loads((folder / "seal.json").read_bytes())
    case = inputs(repo, path, target, head)
    if (
        result["label"] != f"target {target} / head {head}"
        or result["backend"]["kind"] != "docker"
        or result.get("parent")
        or result["base"] != case.base_sha
        or result["patch"] != digest(revision_diff(case, repo, head))
        or seal["source"] != hashes(snapshot(case, repo))
        or seal["case"] != {**case.model_dump(exclude_unset=True), "repo_path": "."}
    ):
        raise Blocked("Only a matching complete CI comparison can be published")
    body = payload(result, target, head)
    if not submit:
        return dict(status="PREVIEW", check=body)
    token = os.environ.get("REPROVA_CHECKS_TOKEN")
    if not token:
        return dict(status="NO_ACCESS")
    with httpx.Client(
        base_url="https://api.github.com",
        timeout=20,
        trust_env=False,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    ) as client:
        return dict(status=send(client, *match.groups(), target, body))
