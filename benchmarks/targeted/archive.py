"""Bind worker receipts to redacted metadata. Do not copy issue text or PR source."""

import json

from collect import HERE, ROOT
from freeze import manifest
from score import score

from reprova.domain import canonical, digest


def archive():
    data = json.loads((ROOT / "measured.json").read_bytes())
    raw = (ROOT / "frozen.json").read_bytes()
    items = json.loads(raw)
    lock = json.loads((HERE / "cohort.json").read_bytes())
    if digest(raw) != lock["cohort"] or manifest(items) != lock["items"]:
        raise ValueError("Wrong frozen inputs")
    for item, metadata, out in zip(items, lock["items"], data["results"], strict=True):
        if out["key"] != digest(canonical(item)):
            raise ValueError("Mismatched PR receipts")
        out["binding"] = digest(canonical([metadata, out["key"]]))
    score(lock, data)
    # One pair per line. Retain changed-line proof, status, tree and value hashes.
    prefix = canonical({k: v for k, v in data.items() if k != "results"})[:-1]
    payload = prefix + b', "results":[\n' + b",\n".join(map(canonical, data["results"])) + b"\n]}\n"
    (HERE / "measured.json").write_bytes(payload)


if __name__ == "__main__":
    archive()
