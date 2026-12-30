import json
import os

import pytest
from typer.testing import CliRunner

from reprova import automatic, reports
from reprova.bootstrap import ensure
from reprova.cli import app
from reprova.discover import discover
from reprova.domain import Blocked, Check
from reprova.issue_probes import issue_checks
from reprova.reach import coordinates, validate_hits
from reprova.screen import execute
from reprova.trees import git


def test_changed_ranges_handle_insertion_and_deletion():
    diff = b"""diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,0 +2,2 @@
+added
+++ b/noise
@@ -3 +4,0 @@
-x
diff --git a/noise b/noise
--- a/noise
+++ b/noise
@@ -12 +12 @@
"""
    assert coordinates(diff, ["a.py"]) == ({"a.py": [3]}, {"a.py": [2, 3]})
    for invalid in [None, {"a.py": [True]}, {"a.py": [4]}, {"bad": [1]}, {"a.py": [1, 1]}]:
        with pytest.raises(Blocked):
            validate_hits(invalid, {"a.py": [1, 2]})


def test_report_only_data():
    text = "## Input\n~~~markdown\nA | B\n--- | ---\n1 | 2\n~~~\n~~~python\nimport untrusted\nuntrusted.run()\n~~~"
    generated = issue_checks(text, "markdown", ["markdown/extensions/tables.py"])
    assert 0 < len(generated) <= 19
    assert generated[0].kwargs["extensions"] == ["markdown.extensions.tables"]
    assert all(c.call == "markdown.markdown" and "untrusted" not in c.args[0] for c in generated)
    assert len({c.id for c in generated}) == len(generated)


def test_issue_links_exclude_foreign_and_late_edits(monkeypatch):
    valid = dict(
        title="Round down",
        body="assert price(2) == 1",
        createdAt="2020",
        lastEditedAt=None,
        repository=dict(nameWithOwner="owner/repo"),
        number=11,
    )
    data = dict(
        createdAt="2022",
        baseRefOid="a",
        headRefOid="b",
        closingIssuesReferences=dict(
            nodes=[
                dict(valid, lastEditedAt="2024"),
                dict(valid, createdAt="2023"),
                dict(valid, repository=dict(nameWithOwner="another/project")),
                valid,
            ]
        ),
    )
    monkeypatch.setattr(reports.shutil, "which", lambda _: True)

    def run(*args, **kwargs):
        from types import SimpleNamespace

        return SimpleNamespace(
            stdout=json.dumps(dict(data=dict(repository=dict(pullRequest=data))))
        )

    monkeypatch.setattr(reports.subprocess, "run", run)
    assert reports.linked("owner/repo#123", "a", "b") == (
        "Round down\n\nassert price(2) == 1",
        "owner/repo#11",
    )
    with pytest.raises(Blocked, match="moved"):
        reports.linked("owner/repo#123", "a", "c")
    data["closingIssuesReferences"]["nodes"].pop()
    assert not reports.linked("owner/repo#123", "a", "b")[0]


def test_literal_report_selects_only_base_api():
    text = "~~~python\nassert fee(-3) == 0\nassert fake(7) == 4\n~~~"
    checks = discover({"cost.py": b"def fee(value): return value"}, ["cost.py"], {}, ".", text)
    cases = issue_checks(text, None, [], checks)
    assert cases[0].call == "cost.fee" and cases[0].args == [-3] and cases[0].expected == 0
    assert all(c.call == "cost.fee" for c in cases)
    with pytest.raises(Blocked, match="Conflicting"):
        issue_checks("assert fee(1) == 3\nassert fee(1) == 5", None, [], checks)


def test_no_coverage_cannot_count_as_detection(monkeypatch):
    monkeypatch.setattr(automatic, "changed_paths", lambda *_: ["cost.py"])
    checks = [
        Check(
            id=f"observe_{i}",
            role="control" if not i else "preserve",
            call="cost.fee",
            args=[i],
            expected=None,
            rule="Observe fee",
        )
        for i in (0, 1)
    ]
    monkeypatch.setattr(automatic, "generic", lambda *a: (checks, ".", {"cost.py": b"before"}))
    monkeypatch.setattr(automatic, "production", lambda *a: {"cost.py": b"after"})
    monkeypatch.setattr(automatic, "changed_lines", lambda *a: ({"cost.py": [3]}, {"cost.py": [3]}))
    monkeypatch.setattr(automatic, "ensure", lambda: dict(image="image", worker="worker"))

    def run(tree, checks, *args, targets):
        return dict(
            test="x",
            tree="y",
            checks={
                c.id: dict(status="FAIL", actual=tree["cost.py"].decode(), hits={}) for c in checks
            },
        )

    monkeypatch.setattr(automatic, "execute", run)
    result = automatic.screen(None, "a", "b")
    assert result["decision"] == "NO_COVERAGE" and result["exit_code"] == 3
    assert not any(r["covered"] for r in result["rows"])


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="requires Docker")
def test_cli_with_original_issue_and_no_prior_tests(tmp_path):
    def commit(source):
        (tmp_path / "cost.py").write_text(source)
        git(tmp_path, "add", "cost.py")
        git(
            tmp_path,
            "-c",
            "user.name=Example",
            "-c",
            "user.email=example@example.invalid",
            "commit",
            "-qm",
            "edit",
        )
        return git(tmp_path, "rev-parse", "HEAD").decode().strip()

    git(tmp_path, "init", "-q")
    base = commit("def fee(n):\n    return n\n")
    head = commit("def fee(n):\n    return max(n, 0)\n")
    report = tmp_path / "issue.md"
    report.write_text("Clamp negatives\n~~~python\nassert fee(-5) == 0\n~~~")
    result = CliRunner().invoke(
        app,
        [
            "verify",
            "--repo",
            str(tmp_path),
            "--base",
            base,
            "--head",
            head,
            "--issue",
            str(report),
            "--json",
        ],
    )
    assert result.exit_code == 1, result.exception
    data = json.loads(result.stdout)
    assert data["trials_per_revision"] == 2 and data["coverage"]["head"]["hit"] == 1
    row = next(r for r in data["rows"] if r["args"] == [-5])
    assert row["origin"] == "issue" and row["finding"] == "NOW_MATCHES"
    assert row["hits"] == {"base": {"cost.py": [2]}, "head": {"cost.py": [2]}}


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="requires Docker")
def test_tracing_excludes_import_and_other_branch():
    checks = [
        Check(
            id=f"probe{i}",
            role="control" if i == 0 else "preserve",
            rule="Test coverage",
            call="fees.classify",
            args=[i],
            expected=i,
        )
        for i in range(2)
    ]
    files = {"fees.py": b"X = 1\ndef classify(n):\n    if n:\n        return X\n    return 0\n"}
    result = execute(files, checks, ".", ensure(), targets={"fees.py": [1, 2, 3, 4, 5]})
    assert result["checks"]["probe0"]["hits"] == {"fees.py": [3, 5]}
    assert result["checks"]["probe1"]["hits"] == {"fees.py": [3, 4]}
