import os
import subprocess
import sys

import pytest

from reprova.ci import inputs, summary
from reprova.demo import fixture
from reprova.domain import Blocked
from reprova.trees import apply, git, materialize, snapshot


@pytest.fixture()
def commits(tmp_path):
    case, files, patches = fixture("coupons")
    git(tmp_path, "init", "-q")
    path = tmp_path / "case.json"
    path.write_text(case.model_dump_json(exclude_unset=True), encoding="utf8")

    def commit(tree):
        materialize(tmp_path, tree)
        git(tmp_path, "add", "--all")
        git(
            tmp_path,
            "-c",
            "user.name=Reprova Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "fixture",
        )
        return git(tmp_path, "rev-parse", "HEAD").decode().strip()

    base = commit(files)
    head = commit(apply(files, patches["correct"], case.source))
    path.write_text("{}", encoding="utf8")
    return tmp_path, base, head


def test_ci_ignores_worktree(commits):
    repo, target, head = commits
    case = inputs(repo, "case.json", target, head)
    assert case.base_sha == target and snapshot(case, repo) == fixture("coupons")[1]
    with pytest.raises(Blocked):
        inputs(repo, "case.json", head, target)
    with pytest.raises(ValueError):
        inputs(repo, "../case.json", target, head)
    with pytest.raises(ValueError):
        inputs(repo, "case.json", target, "HEAD")


def test_safe_summary():
    report = dict(
        case="sample",
        decision="REVIEW_REQUIRED",
        base="a" * 40,
        seal="abc",
        patch="def",
        rows=[
            dict(
                id="check",
                base="PASS",
                candidate="INVALID",
                finding=None,
                actual="SECRET",
                rule="SECRET",
            )
        ],
    )
    output = summary(report, "b" * 40, "c" * 40)
    assert "INVALID" in output and "SECRET" not in output


@pytest.mark.skipif(os.getenv("REPROVA_TEST_DOCKER") != "1", reason="requires Docker")
def test_ci_docker(commits):
    repo, target, head = commits
    report = repo / "summary.md"
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "reprova",
            "ci",
            "--repo",
            str(repo),
            "--case",
            "case.json",
            "--target",
            target,
            "--head",
            head,
            "--summary",
            str(report),
        ],
        env={**os.environ, "REPROVA_HOME": str(repo / "results")},
        check=True,
        capture_output=True,
        text=True,
        timeout=240,
    )
    output = report.read_text(encoding="utf8")
    from unittest.mock import patch

    from reprova.publisher import publish

    with patch.dict(os.environ, REPROVA_HOME=str(repo / "results")):
        preview = publish(
            process.stdout.split()[0], repo, "case.json", "example/repo#1", target, head, False
        )
        assert preview["check"]["head_sha"] == head and preview["check"]["conclusion"] == "success"
    assert head in output and target in output and "VERIFIED_FOR_SCOPE" in output
