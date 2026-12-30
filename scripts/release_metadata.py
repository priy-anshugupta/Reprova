"""Validate release metadata without importing the package or requesting credentials."""

import os
import re
import tomllib
from pathlib import Path

NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = re.compile(rf"{NUMBER}\.{NUMBER}\.{NUMBER}(?:(a|b|rc){NUMBER})?")


def release_kind(version: str, tag: str) -> str:
    match = VERSION.fullmatch(version)
    if not match or tag != f"v{version}":
        raise ValueError("Use vMAJOR.MINOR.PATCH with an optional aN, bN or rcN matching pyproject")
    return {"a": "Alpha", "b": "Beta", "rc": "Release candidate", None: "Stable"}[match[1]]


def inspect_project(root: Path, tag: str | None) -> tuple[str, str]:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    kind = release_kind(version, f"v{version}" if tag is None else tag)
    if project["name"] != "reprova-cli" or project["license"] != "MIT":
        raise ValueError("Unexpected distribution name or license")
    status = {
        "Alpha": "3 - Alpha",
        "Beta": "4 - Beta",
        "Release candidate": "4 - Beta",
        "Stable": "5 - Production/Stable",
    }[kind]
    classifiers = [c for c in project["classifiers"] if c.startswith("Development Status :: ")]
    if classifiers != [f"Development Status :: {status}"]:
        raise ValueError(f"Check the development status classifier for {kind}")
    if not (root / "LICENSE").read_text(encoding="utf-8").strip():
        raise ValueError("Empty license")
    if f"/blob/v{version}/" not in project["urls"]["Documentation"]:
        raise ValueError("Update the versioned documentation URL in pyproject.toml")
    description = (root / project["readme"]).read_text(encoding="utf-8")
    if f'reprova-cli=={version}"' not in description or f"/tree/v{version})" not in description:
        raise ValueError("Update the installation command and source link in PACKAGE.md")
    return version, kind


if __name__ == "__main__":
    preview = os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch"
    version, kind = inspect_project(Path.cwd(), None if preview else os.environ["GITHUB_REF_NAME"])
    print(f"reprova-cli {version} ({kind}), rehearsal={preview}")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"version={version}", file=output)
        print(f"kind={kind}", file=output)
