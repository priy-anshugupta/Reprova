"""The local release index must account for every collected test exactly once."""

from pathlib import Path
from runpy import run_path

import pytest

summarize = run_path(str(Path(__file__).parents[1] / "scripts/check_results.py"))["summarize"]


def reports(tmp_path):
    collection = tmp_path / "collected.log"
    collection.write_text("tests/test_one.py::test_a\ntests/test_one.py::test_b\n2 tests collected")
    junit = tmp_path / "unit.xml"
    junit.write_text(
        '<testsuite><testcase classname="tests.test_one" name="test_a"/>'
        '<testcase classname="tests.test_one" name="test_b"><skipped/></testcase></testsuite>'
    )
    integration = tmp_path / "docker.log"
    integration.write_text(
        "tests/test_one.py::test_a PASSED [ 50%]\ntests/test_one.py::test_b PASSED [100%]\n"
    )
    return collection, junit, integration


def test_union_and_skips(tmp_path):
    collection, junit, integration = reports(tmp_path)
    assert summarize(collection, [junit])["skipped_only"] == ["tests/test_one.py::test_b"]
    result = summarize(collection, [junit, integration])
    assert result["passed"] == result["collected"] == 2
    assert not result["failed"] and not result["skipped_only"]


def test_incomplete_run(tmp_path):
    collection, _, integration = reports(tmp_path)
    integration.write_text("tests/test_one.py::test_a PASSED [ 50%]\ntests/test_one.py::test_b")
    assert summarize(collection, [integration])["missing"] == ["tests/test_one.py::test_b"]


def test_failure_survives_repetition(tmp_path):
    collection, junit, integration = reports(tmp_path)
    integration.write_text("tests/test_one.py::test_a FAILED [ 50%]")
    assert summarize(collection, [junit, integration])["failed"] == ["tests/test_one.py::test_a"]


def test_stale_collection(tmp_path):
    collection, junit, _ = reports(tmp_path)
    collection.write_text("tests/test_one.py::test_a\n2 tests collected")
    with pytest.raises(ValueError, match="collect-only"):
        summarize(collection, [junit])
    collection.write_text("tests/test_one.py::test_a\n1 test collected")
    with pytest.raises(ValueError, match="Unexpected test"):
        summarize(collection, [junit])
