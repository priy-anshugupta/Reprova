"""Time line targeting without running checkout code. Run from the repository root."""

import json
import statistics
import tempfile
import time
from pathlib import Path

from reprova.reach import changed_lines, coordinates
from reprova.trees import git


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        git(root, "init", "-q")

        def commit(label):
            git(root, "add", ".")
            git(
                root,
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=demo@example.invalid",
                "commit",
                "-qm",
                label,
            )
            return git(root, "rev-parse", "HEAD").decode().strip()

        def populate(offset):
            (root / "core.py").write_text(
                f"def total(x):\n    return x + {offset}\n", encoding="utf8"
            )
            for i in range(500):
                (root / f"asset{i}.txt").write_text(
                    "".join(f"{i} field {n} value {offset}\n" for n in range(300)), encoding="utf8"
                )

        populate(0)
        base = commit("before")
        populate(1)
        head = commit("after")
        selected = ["core.py"]
        times = {"all": [], "targeted": []}
        for mode in ["all", "targeted", "targeted", "all", "targeted", "all"]:
            start = time.monotonic()
            if mode == "all":
                raw = git(
                    root,
                    "diff",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--no-color",
                    "--no-renames",
                    "--src-prefix=a/",
                    "--dst-prefix=b/",
                    "--unified=0",
                    "--inter-hunk-context=0",
                    base,
                    head,
                    "--",
                )
                result = coordinates(raw, selected)
            else:
                result = changed_lines(root, base, head, selected)
            times[mode].append(round(time.monotonic() - start, 4))
            if result != ({"core.py": [2]}, {"core.py": [2]}):
                raise RuntimeError("Scope changed")
        report = dict(times=times, medians={k: statistics.median(v) for k, v in times.items()})
        print(report)
        Path(__file__).with_name("diff_speed.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf8"
        )


if __name__ == "__main__":
    main()
