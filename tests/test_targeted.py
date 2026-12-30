import os

import pytest

from reprova.bootstrap import ensure
from reprova.domain import Blocked, Check
from reprova.issue_probes import issue_checks
from reprova.reach import coordinates, validate_hits
from reprova.screen import execute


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
