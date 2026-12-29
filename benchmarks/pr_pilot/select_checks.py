"""A model can select IDs from approved probes. Never send a diff, result or variant."""

import argparse
import hashlib
import itertools
import json
import random
import time
from pathlib import Path

import httpx
from cases import CASES

ROOT = Path(".reprova/p3")
ROLES = {
    "investigator": "Find the strongest tests of whether a reported bug is completely fixed. Favor examples that exercise the rule beyond the symptom.",
    "reviewer": "Independently challenge a plausible shortcut. Favor boundary conditions, exceptions to the rule, and cases where formerly working behavior may break.",
}


def make_prompt(info, order, role, previous=None):
    data = dict(
        issue=info["issue"],
        reported=info["primary"],
        working=info["control"],
        options={chr(65 + i): info["options"][key][:2] for i, key in enumerate(order)},
    )
    if previous:
        data["earlier_recommendation"] = previous
    prompt = (
        ROLES[role]
        + " Choose two DISTINCT option letters in priority order, strongest first. Respond with the two letters only. No explanation.\n"
    )
    if previous:
        prompt += "Reconsider your earlier recommendation and return the best final pair.\n"
    return prompt + json.dumps(data, ensure_ascii=False)


def request(client, model, info, order, role, previous=None):
    prompt = make_prompt(info, order, role, previous)
    start = time.monotonic()
    payload = dict(
        model=model,
        stream=False,
        prompt=prompt,
        format={
            "type": "string",
            "enum": ["".join(x) for x in itertools.permutations("ABCDEF", 2)],
        },
        options=dict(num_ctx=2048, num_predict=12, temperature=0, seed=2026),
    )
    if model.startswith("qwen3"):
        payload["think"] = False
    response = client.post("/api/generate", json=payload).raise_for_status().json()
    letters = json.loads(response["response"])
    if (
        not isinstance(letters, str)
        or len(set(letters)) != 2
        or len(letters) != 2
        or not set(letters) <= set("ABCDEF")
    ):
        raise ValueError("Invalid selection")
    return dict(
        letters=letters,
        selected=[order[ord(k) - 65] for k in letters],
        role=role,
        seconds=round(time.monotonic() - start, 3),
        input_tokens=response["prompt_eval_count"],
        output_tokens=response["eval_count"],
        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
    )


def combine(row):
    """A duplicate first pick falls back to the reviewer's second choice."""
    first = row["investigator"]["selected"]
    second = row["reviewer"]["selected"]
    return {
        "fixed": row["order"][:2],
        "one": first,
        "reconsider": row["reconsider"]["selected"],
        "two": [first[0], next(x for x in second if x != first[0])],
        "reviewer_only": second,
        "all": sorted(row["order"]),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3:1.7b")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--out", type=Path, default=ROOT / "choices.jsonl")
    args = parser.parse_args()
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with httpx.Client(base_url="http://127.0.0.1:11434", trust_env=False, timeout=150) as client:
        local = client.get("/api/tags").raise_for_status().json()["models"]
        model = next(
            m
            for m in local
            if m["name"] == args.model and not m.get("remote_host") and "cloud" not in args.model
        )
        with args.out.open("x", encoding="utf8") as stream:
            for i, (n, info) in enumerate(CASES.items()):
                order = list(range(6))
                random.Random(args.seed + n).shuffle(order)
                row = dict(
                    number=n, order=order, seed=args.seed, model=args.model, digest=model["digest"]
                )
                row["investigator"] = request(client, args.model, info, order, "investigator")
                for role in ["reviewer", "reconsider"] if i % 2 else ["reconsider", "reviewer"]:
                    if role == "reviewer":
                        row[role] = request(client, args.model, info, order, role)
                    else:
                        row[role] = request(
                            client,
                            args.model,
                            info,
                            order,
                            "investigator",
                            row["investigator"]["letters"],
                        )
                print(json.dumps(row), file=stream, flush=True)
                print(n, combine(row), flush=True)


if __name__ == "__main__":
    main()
