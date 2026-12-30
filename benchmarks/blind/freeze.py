"""No Git access or runner calls in the selection stage."""

import json
from pathlib import Path

from reprova.batteries import battery
from reprova.domain import canonical, digest
from reprova.selector import select

ROOT = Path(".reprova/blind")


def pool_id(checks):
    return digest(canonical([c.model_dump() for c in checks]))


if __name__ == "__main__":
    pins = json.loads((ROOT / "pins.json").read_bytes())
    if len(pins) != 66:
        raise ValueError("Incomplete cohort")
    choices = []
    for i, row in enumerate(pins):
        checks = battery(row["package"])
        identity = pool_id(checks)
        path = ROOT / (digest(canonical([row, identity])) + ".choice")
        if not path.exists():
            selection = select(row["title"], checks, "qwen3:1.7b")
            path.write_bytes(canonical(selection))
        choice = json.loads(path.read_bytes())
        choices.append(dict(**row, pool=identity, choice=choice))
        print(i + 1, choice.get("fallback", "ok"), choice["seconds"], flush=True)
    with (ROOT / "frozen.json").open("xb") as stream:
        stream.write(canonical(choices))
    print(digest(canonical(choices)))
