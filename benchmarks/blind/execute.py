"""Run frozen checks once per revision and independently repeat changed assertions."""

import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from freeze import ROOT, pool_id

from reprova.bootstrap import ensure
from reprova.domain import Blocked, canonical, digest
from reprova.screen import execute, package_tree, paired, profile


def one(item, backend):
    checks, root = profile(item["package"])
    if item["pool"] != pool_id(checks):
        raise ValueError("Option set changed")
    repo = ROOT / item["package"].split("/")[-1]
    result_path = ROOT / (digest(canonical([item, backend])) + ".result")
    if result_path.exists():
        saved = json.loads(result_path.read_bytes())
        if "Tests and runtime configuration cannot be patch targets" not in saved.get("error", ""):
            return saved
        first = result_path.with_suffix(".preflight")
        if not first.exists():
            first.write_bytes(result_path.read_bytes())
    result = {}
    try:

        def run(rev):
            files = package_tree(repo, item[rev], item["package"])
            return execute(files, checks, root, backend)

        for label in ("base", "head"):
            result[label] = run(label)
        rows = paired(result["base"], result["head"], checks)
        if any(r["finding"] in ("NEW_MISMATCH", "NOW_MATCHES") for r in rows):
            result["repeat"] = {rev: run(rev) for rev in ("base", "head")}
            result["stable"] = all(result[k] == result["repeat"][k] for k in ("base", "head"))
    except (Blocked, ValueError, OSError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)[:380]
    result_path.write_bytes(canonical(result))
    return result


def main():
    frozen = (ROOT / "frozen.json").read_bytes()
    items = json.loads(frozen)
    if len(items) != 66 or len({(r["project"], r["number"]) for r in items}) != 66:
        raise ValueError("Incomplete or duplicated cohort")
    backend = ensure()
    backend.pop("built")
    print("cohort", digest(frozen), backend, flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = []
        for i, r in enumerate(pool.map(lambda item: one(item, backend), items)):
            results.append(r)
            print(i + 1, "error" if "error" in r else "done", flush=True)
    (ROOT / "raw.json").write_bytes(
        canonical(dict(frozen=digest(frozen), backend=backend, results=results))
    )


if __name__ == "__main__":
    import sys

    if "--wait" in sys.argv:
        deadline = time.monotonic() + 1800
        while not (ROOT / "frozen.json").exists():
            if time.monotonic() > deadline:
                raise SystemExit("No frozen input")
            time.sleep(3)
    main()
