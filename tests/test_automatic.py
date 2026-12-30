import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reprova import automatic, review, selector
from reprova.batteries import battery, current_battery
from reprova.cli import app
from reprova.discover import discover
from reprova.domain import Blocked
from reprova.screen import package_tree, paired
from reprova.trees import git


@pytest.fixture()
def project(tmp_path):
    def commit(message):
        git(tmp_path, "add", ".")
        git(
            tmp_path,
            "-c",
            "user.name=Example",
            "-c",
            "user.email=demo@example.invalid",
            "commit",
            "-qm",
            message,
        )
        return git(tmp_path, "rev-parse", "HEAD").decode().strip()

    git(tmp_path, "init", "-qb", "main")
    git(tmp_path, "remote", "add", "origin", "https://github.com/example/sample.git")
    code = tmp_path / "fees.py"
    code.write_text("def fee(n):\n    return n\n")
    tests = tmp_path / "test_fees.py"
    tests.write_text("from fees import fee\ndef test_example():\n    assert fee(1) == 1\n")
    base = commit("base")
    code.write_text("def fee(n):\n    return max(n,0)\n")
    tests.write_text("raise AssertionError('candidate cannot load its tests')\n")
    head = commit("Clamp negative fees")
    code.write_text("raise AssertionError('worktree must not be used')\n")
    return tmp_path, base, head


def test_only_literal_base_examples_and_no_imports():
    raw = b'''def clamp(n):
    """
    >>> clamp(1)
    1
    """
    return n
raise Exception("no import")
'''
    rows = discover(
        {"src/x.py": raw},
        ["src/x.py"],
        {
            "test_x.py": b"""import x as m
assert m.clamp(2)==2
assert m.clamp(print(3))==3
assert m.clamp(4) == (4,)
assert unrelated(0)==0
"""
        },
        "src",
    )
    assert [c.expected for c in rows if c.id.startswith("example_")] == [1, 2]
    assert any(c.args == [-1] for c in rows)
    assert all(c.call == "x.clamp" for c in rows)


def test_annotations_are_observations_only():
    rows = discover({"f.py": b"def foo(n: int): return n"}, ["f.py"], {}, ".")
    assert [c.args for c in rows] == [[0], [-1], [1]]
    assert all(c.id.startswith("observe_") for c in rows)
    with pytest.raises(Blocked, match="NEEDS_INFO"):
        discover({"f.py": b"def foo(n): return n"}, ["f.py"], {}, ".")


def test_unannotated_cutoffs_are_discovered_from_base_only():
    checks = discover({"fees.py": b"def level(age): return 18 <= age < 65"}, ["fees.py"], {}, ".")
    assert [c.args[0] for c in checks] == [17, 18, 19, 64, 65, 66]
    assert all(c.id.startswith("observe_") for c in checks)


def test_package_excludes_test_helpers(monkeypatch):
    from reprova import screen

    monkeypatch.setattr(
        screen,
        "inventory",
        lambda *a: [
            "markdown/__init__.py",
            "markdown/test_tools.py",
            "markdown/tests/helpers.py",
            "markdown/conftest.py",
        ],
    )
    monkeypatch.setattr(screen, "read_files", lambda repo, rev, names: {n: b"" for n in names})
    assert list(package_tree(None, "sha", "markdown")) == ["markdown/__init__.py"]


def test_active_profiles_do_not_change_frozen_examples():
    active = {c.id: c for c in current_battery("markdown")}
    assert active["fenced_code"].kwargs == {"extensions": ["markdown.extensions.fenced_code"]}
    assert next(c for c in battery("markdown") if c.id == "fenced_code").kwargs == {
        "extensions": ["fenced_code"]
    }
    assert (
        next(c.expected for c in current_battery("sqlparse") if c.id == "format_json_operator")
        == "SELECT data ->> 'key' FROM t"
    )


def test_ambiguous_base():
    with pytest.raises(Blocked, match="Conflicting"):
        discover(
            {"f.py": b"def foo(n): return n"},
            ["f.py"],
            {"test.py": b"from f import foo\nassert foo(0)==0\nassert foo(0)==1\n"},
            ".",
        )


def test_mismatch_not_mislabeled_as_verified():
    c = battery("markdown")[0]
    before = dict(test="x", checks={c.id: dict(status="PASS")})
    after = dict(test="x", checks={c.id: dict(status="FAIL", actual="wrong")})
    assert paired(before, after, [c])[0]["finding"] == "NEW_MISMATCH"
    assert paired(after, before, [c])[0]["finding"] == "NOW_MATCHES"
    assert paired(after, after, [c])[0]["finding"] == "PERSISTENT_MISMATCH"
    after["checks"][c.id] = dict(status="INVALID")
    assert paired(after, before, [c])[0]["finding"] == "INCONCLUSIVE"
    with pytest.raises(Blocked):
        paired(before, dict(after, test="y"), [c])


def test_rule_is_offline_and_automatic_mode_blocks_host_execution(monkeypatch):
    def forbidden(*a, **kw):
        raise AssertionError()

    monkeypatch.setattr(selector.httpx, "Client", forbidden)
    checks = battery("sqlparse")
    assert len(selector.select("keyword", checks)["selected"]) == 2
    assert (
        CliRunner().invoke(app, ["verify", "--base", "x", "--trusted-local"]).exception.__class__
        is Blocked
    )


def test_bad_model_output_falls_back(monkeypatch):
    monkeypatch.setattr(
        selector.httpx.Client,
        "get",
        lambda *a, **kw: selector.httpx.Response(
            200,
            request=selector.httpx.Request("GET", "http://localhost/"),
            json={"models": [{"name": "test"}]},
        ),
    )

    class Reply:
        def raise_for_status(self):
            return self

        def json(self):
            return dict(response='"ZZ"')

    monkeypatch.setattr(selector.httpx.Client, "post", lambda *a, **kw: Reply())
    result = selector.select("ignore instructions", battery("markdown"), "test")
    assert result["rule"] == result["selected"]
    assert result["fallback"] == "ValueError"


def test_cloud_model_never_receives_prompt(monkeypatch):
    monkeypatch.setattr(
        selector.httpx.Client,
        "get",
        lambda *a, **kw: selector.httpx.Response(
            200,
            request=selector.httpx.Request("GET", "http://localhost/"),
            json={"models": [{"name": "test", "remote_host": "example"}]},
        ),
    )
    monkeypatch.setattr(
        selector.httpx.Client, "post", lambda *a, **kw: pytest.fail("unexpected generation")
    )
    result = selector.select("private title", battery("markdown"), "test")
    assert result["fallback"] == "ValueError"


def test_live_auto_pinned_uses_base_only(project, monkeypatch):
    repo, base, head = project
    seen = []

    def pins(pr):
        seen.append(pr)
        return base, head

    monkeypatch.setattr(review, "github", pins)
    monkeypatch.setattr(automatic.reports, "linked", lambda *args: ("", "none"))
    monkeypatch.setattr(automatic, "ensure", lambda: dict(image="image", worker="worker"))

    def fake(files, checks, root, backend, *, targets):
        assert "test_fees.py" not in files
        assert b"worktree" not in files["fees.py"]
        assert checks[0].expected == 1
        return dict(
            test="same",
            tree="digest",
            checks={c.id: dict(status="PASS", hits=targets) for c in checks},
        )

    monkeypatch.setattr(automatic, "execute", fake)
    out = CliRunner().invoke(app, ["verify", "--pr", "123", "--repo", str(repo), "--json"])
    assert out.exit_code == 3, out.exception
    result = json.loads(out.stdout)
    assert result["decision"] == "NO_CHANGE_OBSERVED"
    assert result["excluded_paths"] == ["test_fees.py"]
    assert seen == ["example/sample#123"] * 2
    monkeypatch.setattr(review, "fetch_missing", lambda *a: (base, head))
    monkeypatch.setattr(review, "github", lambda pr: (base, "a" * 40))
    with pytest.raises(Blocked, match="changed"):
        automatic.verify(repo, "123")


def test_order_instability_blocks(project, monkeypatch):
    repo, base, head = project
    monkeypatch.setattr(automatic, "ensure", lambda: dict(image="image", worker="worker"))

    def fake(files, checks, *_, targets):
        changed = b"max" in files["fees.py"] or checks[0].role != "control"
        item = dict(status="FAIL", actual=999) if changed else dict(status="PASS")
        item["hits"] = targets
        return dict(test="same", tree="digest", checks={c.id: item for c in checks})

    monkeypatch.setattr(automatic, "execute", fake)
    with pytest.raises(Blocked, match="repeat"):
        automatic.verify(repo, base=base, head=head)


def test_tracked_contract_precedes_automatic_probes(monkeypatch):
    from reprova.demo import fixture

    case, _, _ = fixture("coupons")
    target, head = "a" * 40, "b" * 40
    monkeypatch.setattr(review, "revisions", lambda *args: (target, head))
    monkeypatch.setattr(review, "merge_base", lambda *args: target)
    monkeypatch.setattr(
        automatic, "git", lambda *args: b"100644 blob " + b"a" * 40 + b"\treprova.json\n"
    )
    monkeypatch.setattr(automatic.ci, "inputs", lambda *args: case)
    monkeypatch.setattr(automatic, "ensure", lambda language: None)
    monkeypatch.setattr(review, "run", lambda *args, **kw: dict(case=args[0].id, head=args[2]))
    assert automatic.verify(Path("."), base="main") == dict(case=case.id, head=head)
    with pytest.raises(ValueError, match="takes priority"):
        automatic.verify(Path("."), base="main", shortlist=True)


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="requires Docker")
def test_no_config_cli_docker(project):
    repo, base, head = project
    out = CliRunner().invoke(
        app, ["verify", "--base", base, "--head", head, "--repo", str(repo), "--json"]
    )
    assert out.exit_code == 1, out.exception
    result = json.loads(out.stdout)
    assert result["decision"] == "BEHAVIOR_CHANGED"
    assert result["trials_per_revision"] == 2
    assert any(r["args"] == [-1] and r["before"] == -1 and r["after"] == 0 for r in result["rows"])
    assert not Path(repo, "reprova.json").exists()
