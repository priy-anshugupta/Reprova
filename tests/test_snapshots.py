"""The Git reader must bound resource use and return the exact selected bytes."""

import pytest

from reprova import trees
from reprova.domain import Blocked


@pytest.fixture
def tree(tmp_path):
    data = {
        "z.py": b"first\n\0last",
        "empty.py": b"",
        "src/join.py": b"first\n\0last",
        "src/other.py": b"no newline",
        "src/caf\u00e9.py": b"another",
    }
    trees.materialize(tmp_path, data)
    trees.git(tmp_path, "init", "-q")
    trees.git(tmp_path, "add", ".")
    trees.git(
        tmp_path,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.org",
        "commit",
        "-qm",
        "base",
    )
    return tmp_path, trees.git(tmp_path, "rev-parse", "HEAD").decode().strip(), data


def test_single_batch_preserves_inventory(tree, monkeypatch):
    root, base, files = tree
    calls = []
    original = trees.git

    def count(where, *args, **kwargs):
        calls.append(args[0])
        return original(where, *args, **kwargs)

    monkeypatch.setattr(trees, "git", count)
    (root / "z.py").write_bytes(b"changed")
    result = trees.read_files(root, base, list(files))
    assert calls == ["ls-tree", "cat-file"]
    assert result == files and list(result) == list(files)
    assert trees.read_files(root, "snapshot", ["z.py"]) == {"z.py": b"changed"}


def test_missing_and_large_blobs_never_read(tree, monkeypatch):
    root, base, files = tree
    original = trees.git

    def only_inventory(where, *args, **kwargs):
        assert args[0] == "ls-tree"
        return original(where, *args, **kwargs)

    monkeypatch.setattr(trees, "git", only_inventory)
    with pytest.raises(Blocked, match="Missing"):
        trees.read_files(root, base, ["absent.py"])
    with pytest.raises(Blocked, match="regular"):
        trees.read_files(root, base, ["src"])
    for revision in (base, "snapshot"):
        for opts in ({"file_limit": 5}, {"tree_limit": 15}):
            with pytest.raises(Blocked, match="budget"):
                trees.read_files(root, revision, list(files), **opts)


@pytest.mark.parametrize(
    "response", [b"", b"x blob 2\ncd", b"x blob 2\ncd\nextra", b"z blob 2\ncd\n"]
)
def test_partial_or_ambiguous_batch_is_blocked(tmp_path, monkeypatch, response):
    def read(where, *args, **kwargs):
        return b"100644 blob x 2\tcode.py\0" if args[0] == "ls-tree" else response

    monkeypatch.setattr(trees, "git", read)
    with pytest.raises(Blocked):
        trees.read_files(tmp_path, "a" * 40, ["code.py"])
