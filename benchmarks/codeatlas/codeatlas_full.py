"""Optional whole-suite check for an operator-reviewed CodeAtlas patch set."""

import argparse
import subprocess
import tempfile
from pathlib import Path

from codeatlas_run import COMMIT

from reprova.trees import git

DOCKERFILE = """FROM reprova-runner:local
USER root
RUN apt-get update && apt-get install -y --no-install-recommends git
WORKDIR /code
ADD source.tar /code/
RUN pip install -e . mcp==2.3.0 pytest-xdist==3.9.0 && pip check && chown -R 65534:65534 /code
COPY *.diff /review/
ENV HOME=/tmp
USER 65534:65534
"""


def run(repo, patches, launcher):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        git(repo, "archive", "--format=tar", "-o", str(root / "source.tar"), COMMIT)
        (root / "Dockerfile").write_text(DOCKERFILE, encoding="ascii")
        for name in ("parser.diff", "parser-tests.diff"):
            (root / name).write_bytes((patches / name).read_bytes())
        if launcher:
            (root / "launcher.diff").write_bytes(launcher.read_bytes())
        subprocess.run(
            ["docker", "build", "-t", "reprova-codeatlas:review", "."],
            cwd=root,
            check=True,
            timeout=600,
        )
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--cpus",
            "3",
            "--memory",
            "3g",
            "--pids-limit",
            "320",
            "reprova-codeatlas:review",
            "sh",
            "-c",
            "git apply --whitespace=error /review/*.diff && python -m pytest -n 3 --dist loadscope --tb=short -r fs",
        ],
        check=True,
        timeout=1200,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("patches", type=Path)
    parser.add_argument("--launcher", type=Path)
    args = parser.parse_args()
    run(args.repo, args.patches, args.launcher)
