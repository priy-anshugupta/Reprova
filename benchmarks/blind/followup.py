"""Post-study diagnostic. The author projection has no influence on the blind results."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

from freeze import ROOT

from reprova.author_examples import added
from reprova.automatic import changed_paths, projected
from reprova.batteries import current_battery
from reprova.bootstrap import ensure
from reprova.domain import Blocked, canonical, digest
from reprova.screen import execute, package_tree, paired


def run(item, backend):
    package = item["package"]
    folder = ROOT / package.split("/")[-1]
    base, head = item["base"], item["head"]
    row = {"pr": item["project"] + "#" + str(item["number"])}
    if package == "src/dotenv":
        return dict(row, unchanged_profile=True, author="unsupported")
    try:
        extra = added(folder, base, head, changed_paths(folder, base, head), package)
        probes = current_battery(package)
        paths = [package_tree(folder, rev, package) for rev in (base, head)]
        a, b = [execute(tree, probes, ".", backend) for tree in paths]
        row.update(
            test=a["test"],
            trees=[a["tree"], b["tree"]],
            profile=[r["finding"] for r in paired(a, b, probes)],
        )
        authors = projected(*paths, extra, package, backend)
        row["examples"] = [
            dict(
                source=r["source"],
                finding=r["finding"],
                call=r["call"],
                digest=digest(canonical(r)),
            )
            for r in authors
        ]
    except (Blocked, ValueError, OSError, subprocess.SubprocessError) as exc:
        row["error"] = str(exc)[:250]
    return row


if __name__ == "__main__":
    backend = ensure()
    pins = json.loads((ROOT / "frozen.json").read_bytes())
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = []
        for i, r in enumerate(pool.map(lambda x: run(x, backend), pins)):
            print(i + 1, len(r.get("examples", [])), r.get("error", "")[:70], flush=True)
            rows.append(r)
    (ROOT / "followup.json").write_text(
        json.dumps(dict(backend=backend, rows=rows), indent=2) + "\n", encoding="utf8"
    )
