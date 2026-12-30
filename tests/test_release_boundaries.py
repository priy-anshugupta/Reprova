"""Defensive regression checks for the supported file and replay interfaces."""

import json
from pathlib import Path

import pytest

from reprova import engine, sdk, trees
from reprova.domain import Blocked, digest, parse_json


@pytest.mark.parametrize(
    "raw", [b"", b"\x00", b"x" * 2_000_001], ids=["empty", "binary", "oversize"]
)
def test_patch_budget(tmp_path, raw):
    path = tmp_path / "example.diff"
    path.write_bytes(raw)
    with pytest.raises(Blocked):
        trees.read_patch(path)


def test_sdk_patch_is_lazy_and_bounded(tmp_path, monkeypatch):
    path = tmp_path / "example.diff"
    path.write_bytes(b"ok")

    def check(case, files, *, patch, label):
        path.write_bytes(b"x" * 2_000_001)
        return patch()

    monkeypatch.setattr(engine, "run", check)
    with pytest.raises(Blocked, match="2 MB"):
        sdk.verify(path, case=Path(__file__).parents[1] / "docs/examples/signup/case.json")


def test_patch_cannot_grow_past_tree_limit(monkeypatch):
    raw = b"--- a/a.py\n+++ b/a.py\n@@ -1 +1,2 @@\n " + b"a" * 150 + b"\n+" + b"b" * 100 + b"\n"
    files = {"a.py": b"a" * 150 + b"\n"}
    monkeypatch.setattr(trees, "FILE_LIMIT", 300)
    monkeypatch.setattr(trees, "TREE_LIMIT", 200)
    with pytest.raises(Blocked, match="file budget"):
        trees.apply(files, raw, ["a.py"])


def test_deep_json_is_an_input_error():
    with pytest.raises(ValueError, match="nesting"):
        parse_json("[" * 10000 + "]" * 10000)


def make_bundle(root):
    raw = b"{}"
    entries = ["seal.json", "result.json", "runs.json", "report.html"]
    for name in entries:
        (root / name).write_bytes(raw)
    data = {"schema": "reprova.bundle.v1", "hashes": dict.fromkeys(entries, digest(raw))}
    path = root / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf8")
    return path


@pytest.mark.parametrize(
    "raw",
    [b"[]", b"{}", b'{"schema":"reprova.bundle.v1","hashes":{}}', b'{"a":1,"a":2}', b" " * 65537],
    ids=["array", "empty", "incomplete", "duplicate", "over-limit"],
)
def test_invalid_manifest_blocked(tmp_path, raw):
    (tmp_path / "manifest.json").write_bytes(raw)
    with pytest.raises(Blocked):
        engine.verify_manifest(tmp_path)


def test_empty_expected_digest_is_not_optional(tmp_path):
    path = make_bundle(tmp_path)
    engine.verify_manifest(tmp_path, digest(path.read_bytes()))
    with pytest.raises(Blocked, match="Untrusted"):
        engine.verify_manifest(tmp_path, "")


@pytest.mark.parametrize(
    "name", ["manifest.json", "report.html", "bundle", "journal.sqlite", ".reprova"]
)
def test_reject_linked_evidence(tmp_path, name, monkeypatch):
    folder = tmp_path / "bundle"
    folder.mkdir()
    make_bundle(folder)
    monkeypatch.setenv("REPROVA_HOME", str(folder))
    target = tmp_path / name if name in ("bundle", ".reprova") else folder / name
    if name == ".reprova":
        monkeypatch.setenv("REPROVA_HOME", str(target))
    if name in ("journal.sqlite", ".reprova"):
        original = folder if name == ".reprova" else folder / "result.json"
    else:
        original = target.rename(tmp_path / "original")
    try:
        target.symlink_to(original, target_is_directory=original.is_dir())
    except OSError:
        pytest.skip("Symlinks unavailable on this filesystem")
    with pytest.raises(Blocked):
        if name in ("journal.sqlite", ".reprova"):
            engine.db()
        else:
            engine.verify_manifest(folder)
