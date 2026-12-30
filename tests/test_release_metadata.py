"""The release parser accepts only the supported canonical PyPI tags."""

from pathlib import Path
from runpy import run_path

import pytest

metadata = run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "release_metadata.py"))


@pytest.mark.parametrize(
    ("version", "kind"),
    [
        ("0.1.0a2", "Alpha"),
        ("2.0.1b0", "Beta"),
        ("1.0.0rc12", "Release candidate"),
        ("1.0.0", "Stable"),
    ],
)
def test_release_kind(version, kind):
    assert metadata["release_kind"](version, "v" + version) == kind


@pytest.mark.parametrize(
    "version",
    ["1", "1.0", "1.0.0-rc1", "01.0.0", "1.0.0a01", "1.0.0+local", "1.0.0.dev1", "1.0.0\nx"],
)
def test_invalid_release(version):
    with pytest.raises(ValueError):
        metadata["release_kind"](version, "v" + version)


def test_rehearsal_and_exact_tag_agree():
    root = Path(__file__).resolve().parents[1]
    inspect = metadata["inspect_project"]
    version, kind = inspect(root, None)
    assert inspect(root, "v" + version) == (version, kind)
    for tag in ["", version, f"v{version}9", "refs/heads/main"]:
        with pytest.raises(ValueError):
            inspect(root, tag)


def test_wrong_development_status(tmp_path):
    root = Path(__file__).resolve().parents[1]
    contents = (root / "pyproject.toml").read_text(encoding="utf8")
    (tmp_path / "pyproject.toml").write_text(
        contents.replace("Development Status :: ", "Invalid Status :: "), encoding="utf8"
    )
    with pytest.raises(ValueError, match="classifier"):
        metadata["inspect_project"](tmp_path, None)


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("both", "MATCH"),
        ("wrong-version", "WRONG_RELEASE"),
        ("missing", "NO_FILES"),
        ("one", "PARTIAL"),
        ("different", "CONFLICT"),
        ("duplicate", "CONFLICT"),
        ("yanked", "CONFLICT"),
        ("extra", "CONFLICT"),
    ],
)
def test_registry_recovery(scenario, expected):
    module = run_path(str(Path(__file__).parents[1] / "scripts/check_distributions.py"))
    local = dict(project="reprova-cli", version="1.0.0", files={"wheel": "abc", "archive": "def"})
    rows = [
        dict(filename=key, yanked=False, digests=dict(sha256=value))
        for key, value in local["files"].items()
    ]
    remote = dict(info=dict(name=local["project"], version=local["version"]), urls=rows)
    if scenario == "wrong-version":
        remote["info"]["version"] = "0.1.0a1"
    if scenario == "missing":
        rows.clear()
    if scenario == "one":
        rows.pop()
    if scenario == "different":
        rows[0]["digests"]["sha256"] = "changed"
    if scenario == "duplicate":
        rows.append(rows[0])
    if scenario == "yanked":
        rows[0]["yanked"] = True
    if scenario == "extra":
        rows.append(dict(filename="unexpected"))
    assert module["reconcile"](local, remote) == expected
