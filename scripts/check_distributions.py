"""Check release files and compare a saved PyPI version response offline. Never uploads."""

import argparse
import hashlib
import json
import tarfile
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path


def inspect(root: Path, folder: Path):
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf8"))["project"]
    name, version = project["name"], project["version"]
    stem = f"{name.replace('-', '_')}-{version}"
    wheel = folder / f"{stem}-py3-none-any.whl"
    archive = folder / f"{stem}.tar.gz"
    release = {wheel, archive}
    if {p for p in folder.iterdir() if p.name != ".gitignore"} != release:
        raise ValueError("Expected exactly the versioned wheel and source archive")
    if any(p.is_symlink() or not p.is_file() for p in release):
        raise ValueError("Use regular distribution files")
    with zipfile.ZipFile(wheel) as z, tarfile.open(archive, "r:gz") as tar:
        if z.testzip() or len(z.namelist()) != len(set(z.namelist())):
            raise ValueError("Invalid wheel contents")
        for data in (
            z.read(f"{stem}.dist-info/METADATA"),
            tar.extractfile(f"{stem}/PKG-INFO").read(),
        ):
            meta = BytesParser().parsebytes(data)
            if meta["Name"] != name or meta["Version"] != version:
                raise ValueError("Distribution version mismatch")
            if sorted(meta.get_all("Classifier", [])) != sorted(project["classifiers"]):
                raise ValueError("Distribution classifier mismatch")
        paths = [
            p
            for p in (root / "src/reprova").rglob("*")
            if p.is_file() and p.suffix in {".py", ".html", ".yml"} and "__pycache__" not in p.parts
        ]
        expected = {p.relative_to(root / "src").as_posix(): p for p in paths}
        mappings = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf8"))["tool"][
            "hatch"
        ]["build"]["targets"]["wheel"]["force-include"]
        expected.update({dest: root / src for src, dest in mappings.items()})
        if {n for n in z.namelist() if n.startswith("reprova/")} != set(expected):
            raise ValueError("Wheel file inventory differs from source")
        for key, p in expected.items():
            original = tar.extractfile(f"{stem}/{p.relative_to(root).as_posix()}").read()
            if not original == z.read(key) == p.read_bytes():
                raise ValueError(f"Packaged bytes differ for {key}")
    return dict(
        project=name,
        version=version,
        package_files=len(expected),
        files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(release)},
    )


def reconcile(local, remote):
    """Describe registry state without treating missing or different files as a success."""
    info = remote["info"]
    if (info["name"], info["version"]) != (local["project"], local["version"]):
        return "WRONG_RELEASE"
    expected = local["files"]
    found = set()
    for row in remote["urls"]:
        key = row["filename"]
        if (
            key not in expected
            or key in found
            or row.get("yanked") is not False
            or row["digests"]["sha256"] != expected[key]
        ):
            return "CONFLICT"
        found.add(key)
    if not found:
        return "NO_FILES"
    return "MATCH" if found == set(expected) else "PARTIAL"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--registry-json", type=Path)
    args = parser.parse_args()
    local = inspect(Path(__file__).resolve().parents[1], args.folder)
    if args.registry_json:
        local["registry"] = reconcile(local, json.loads(args.registry_json.read_bytes()))
    print(json.dumps(local, indent=2))
    if args.registry_json and local["registry"] != "MATCH":
        raise SystemExit(1)
