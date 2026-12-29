"""Offline fixtures for pinned public PRs. Runtime evaluation always uses Docker."""

import argparse
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cases import CASES

from reprova import engine, review
from reprova.demo import diff
from reprova.domain import Case, Check, canonical
from reprova.trees import apply, git

ROOT = Path(".reprova/p3")
HERE = Path(__file__).parent
PINS = json.loads((HERE / "pins.json").read_bytes())
# Changes to the actual candidate production code. These are local negative controls.
EDITS = {
    1408: (
        "else index\n                    )",
        "else min(index, len(self._cache) + 1)\n                    )",
    ),
    1397: ("return map(truediv, iterator, repeat(1))", "return (abs(x) / 1 for x in iterator)"),
    1389: (
        "return self._target[index]\n        except TypeError:",
        "if not isinstance(self._target, (list, str)):\n                raise TypeError\n            return self._target[index]\n        except TypeError:",
    ),
    1413: (
        "if not reservoir:\n        return []",
        "if not reservoir and k == 1:\n        return []",
    ),
    1368: (
        "windows = windowed(it, window_size, fillvalue=_marker)",
        "windows = windowed(it, window_size, fillvalue=_marker if window_size == 2 else None)",
    ),
    411: (
        "and not (isinstance(item, bool) ^ isinstance(search, bool))",
        "and not (isinstance(search, bool) and not isinstance(item, bool))",
    ),
    393: (
        "'type': 'literal', 'value': lexeme,\n                'start': start, 'end': start + token_len",
        "'type': 'literal', 'value': lexeme,\n                'start': start, 'end': token_len",
    ),
    567: (
        "if abs(value) % 100 in (11, 12, 13) else abs(value) % 10",
        "if value % 100 in (11, 12, 13) else abs(value) % 10",
    ),
    579: ('if unit and unit not in ("°", "′", "″"):', "if unit:"),
    1643: (
        'return [keyword for part in data.split(",") if (keyword := part.strip())]',
        'return [part.strip() for part in data.split(",") if part]',
    ),
}


def folder(n):
    return ROOT / PINS[str(n)]["repo"].replace("/", "-")


def fetch(numbers):
    for repo in sorted({PINS[str(n)]["repo"] for n in numbers}):
        path = ROOT / repo.replace("/", "-")
        path.mkdir(parents=True, exist_ok=True)
        if not (path / "HEAD").exists():
            git(path, "init", "--bare", "-q")
        refs = {p[k] for p in PINS.values() if p["repo"] == repo for k in ("base", "head")}
        subprocess.run(
            [
                "git",
                "-C",
                str(path),
                "fetch",
                "--no-tags",
                "--depth=6",
                f"https://github.com/{repo}.git",
                *sorted(refs),
            ],
            check=True,
            timeout=300,
        )


def prepare(n):
    info = CASES[n]
    pin = PINS[str(n)]
    repo = folder(n)
    base = pin["base"]
    if review.merge_base(repo, base, pin["head"]) != base:
        raise ValueError("Unexpected merge base")
    package = info["package"]
    target = package + "/" + info["target"]
    names = git(repo, "ls-tree", "-r", "--name-only", base, "--", package).decode().splitlines()
    files = {
        path: git(repo, "cat-file", "blob", base + ":" + path)
        for path in names
        if path.endswith(".py")
    }
    if package == "src/humanize":
        files.setdefault("src/humanize/_version.py", b"__version__ = '0+pilot'\n")
    files["pilot_api.py"] = info["adapter"].encode()
    checks = []
    for i, (label, args, expected) in enumerate(
        [info["primary"], info["control"], *info["options"]]
    ):
        role = ["primary", "control"][i] if i < 2 else "companion"
        checks.append(
            Check(
                id=role if i < 2 else f"option_{i - 2}",
                role=role,
                rule=label,
                call="pilot_api.call",
                args=args,
                expected=expected,
                **({"observed": info["observed"]} if i == 0 else {}),
            )
        )
    return Case(
        id=f"pr_{n}",
        issue=info["issue"],
        base_sha=base,
        source=[target],
        files=sorted(files),
        checks=checks,
        timeout=100,
        import_root="src" if package.startswith("src/") else ".",
    ), files


def patch(n, case, files, weak):
    repo = folder(n)
    pin = PINS[str(n)]
    raw = review.scoped(case, repo, files, review.plan(case, repo, pin["head"]))
    if not weak:
        return raw
    path = case.source[0]
    production = apply(files, raw, case.source)[path].decode()
    before, after = EDITS[n]
    if production.count(before) != 1:
        raise ValueError(f"Ambiguous edit for {n}")
    return diff(path, files[path].decode(), production.replace(before, after))


def evaluate(n, mode, live=False):
    started = time.monotonic()
    pin = PINS[str(n)]
    repo = folder(n)
    name = f"{pin['repo']}#{n}"
    case, files = prepare(n)
    if mode == "head":
        if live:
            case, target, head = review.pin(case, repo, pin["base"], pin["head"], name)
        else:
            target, head = pin["base"], pin["head"]
        result = review.run(case, repo, head, target, name if live else None, files=files)
    else:
        result = engine.run(
            case,
            files,
            patch=lambda: patch(n, case, files, True),
            label="Synthetic weakened variant",
        )
    row = dict(
        number=n, mode=mode, live=live, seconds=round(time.monotonic() - started, 2), **result
    )
    (ROOT / f"{n}-{mode}.json").write_bytes(canonical(row))
    print(
        name,
        mode,
        result["decision"],
        result["reproduction"],
        [
            (r["id"], r["base"], r["candidate"], r["before"], r["actual"])
            for r in row["rows"]
            if r["finding"] or r["id"] == "primary"
        ],
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["fetch", "head", "weak", "both"])
    parser.add_argument("numbers", type=int, nargs="*")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--workers", type=int, choices=[1, 2, 3], default=1)
    args = parser.parse_args()
    numbers = args.numbers or list(CASES)
    if args.mode == "fetch":
        fetch(numbers)
        return

    def task(n):
        for mode in ["head", "weak"] if args.mode == "both" else [args.mode]:
            try:
                evaluate(n, mode, args.live and mode == "head")
            except Exception as exc:
                print(n, mode, type(exc).__name__, str(exc)[:900], flush=True)
                return False
        return True

    with ThreadPoolExecutor(args.workers) as pool:
        if not all(list(pool.map(task, numbers))):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
