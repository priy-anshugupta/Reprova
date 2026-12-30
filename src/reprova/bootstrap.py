"""Install bundled Docker runners from fixed resources, never from the user's project."""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from .adapters import ADAPTERS
from .domain import Blocked
from .runner import MissingRunner, runtime


def resources(profile):
    package = Path(__file__).resolve().parent
    root = package / "runners"
    if not root.is_dir() and package.parent.name == "src":
        root = package.parents[1] / "runner"  # Editable installation
    if profile not in {adapter.image for adapter in ADAPTERS.values()}:
        raise ValueError("Unknown runner profile")
    folder = root if profile == "runner" else root / profile
    names = ["Dockerfile"]
    if profile == "node":
        names += ["package.json", "package-lock.json"]
    return {name: (folder / name).read_bytes() for name in names}


def dependency_runner(image):
    """Use only an explicitly selected, locally installed Python runtime."""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("Supply a full local Docker image ID, starting with sha256:.")
    selected = runtime(SimpleNamespace(language="python", runner_image=image), False)
    if selected["image"] != image:
        raise Blocked("The installed image ID differs from the approved dependency runner.")
    return selected


def ensure(language="python", *, rebuild=False):
    if language not in ADAPTERS:
        raise ValueError("Select a language from " + ", ".join(ADAPTERS))
    if not shutil.which("git"):
        raise Blocked("Install Git and add it to PATH for patch comparison.")
    adapter = ADAPTERS[language]
    tag = f"reprova-{adapter.image}:local"
    case = SimpleNamespace(
        language=language, runner_image=tag, test_framework=adapter.frameworks[0]
    )
    try:
        current = runtime(case, False)
    except MissingRunner:
        pass
    else:
        if not rebuild:
            return dict(tag=tag, built=False, **current)
    if language != "python":
        ensure()
    files = resources(adapter.image)
    print(
        f"Building {tag} from the bundled recipe. First setup needs network access.",
        file=sys.stderr,
    )
    with tempfile.TemporaryDirectory(prefix="reprova-setup-") as tmp:
        directory = Path(tmp)
        for name, body in files.items():
            (directory / name).write_bytes(body)
        proc = subprocess.run(
            ["docker", "build", "--tag", tag, "."],
            cwd=directory,
            stdout=sys.stderr,
            stderr=sys.stderr,
            timeout=1200,
        )
        if proc.returncode:
            raise Blocked("Runner build failed. Check the Docker output and network access.")
    return dict(tag=tag, built=True, **runtime(case, False))


def auto_setup(case, local=False):
    """Never perform discovery or downloads for custom images or host execution."""
    if not local and case.runner_image == f"reprova-{case.adapter.image}:local":
        ensure(case.language)
