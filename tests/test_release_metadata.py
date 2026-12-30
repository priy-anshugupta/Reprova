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
