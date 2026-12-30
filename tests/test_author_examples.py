import pytest

from reprova import automatic
from reprova.author_examples import extract
from reprova.domain import Blocked, Check


def test_literals_only_and_no_module_execution():
    raw = b"""raise RuntimeError()
def test_query():
    text = '--one;'
    out = sqlparse.format(text, strip_comments=True)
    assert '' == out
    assert sqlparse.split('select 1;') == ['select 1;']
    assert sqlparse.format(open('input')) == 'x'
    assert sqlparse.format('text',unknown_option=True) == 'x'
    assert sqlparse.format('text'*1000) == 'x'
"""
    got = extract({"tests/test.py": raw}, "sqlparse")
    assert [spec[0] for spec, _, _ in got.values()] == ["sqlparse.format", "sqlparse.split"]
    assert not extract({"tests/test.py": raw}, "markdown")


def test_markdown_profile_limits_extensions():
    raw = b"""class Example:
    default_kwargs = {'extensions':['toc']}
    def test_render(self):
        self.assertMarkdownRenders('xx','<p>xx</p>')
        self.assertMarkdownRenders('xx','<p>xx</p>', extensions=['untrusted.module'])
"""
    got = extract({"test_md.py": raw}, "markdown")
    assert len(got) == 1
    spec, _, _ = next(iter(got.values()))
    assert spec[2] == dict(extensions=["markdown.extensions.toc"])


def test_example_repeats_required(monkeypatch):
    c = Check(
        id="author_1",
        role="preserve",
        call="markdown.markdown",
        args=["a"],
        expected="b",
        rule="example",
    )
    runs = []

    def execute(tree, order, *args):
        runs.append([x.id for x in order])
        result = {x.id: {"status": "PASS"} for x in order}
        if tree == "old":
            result[c.id] = dict(status="FAIL", actual="a")
        return dict(test="digest", checks=result)

    monkeypatch.setattr(automatic, "execute", execute)
    result = automatic.projected("old", "new", [c], "markdown", {})
    assert result[0]["finding"] == "NOW_MATCHES"
    assert len(runs) == 4 and runs[1] == runs[0][::-1]

    def varying(tree, order, *args):
        return execute("old" if order[0].id == c.id else "new", order)

    monkeypatch.setattr(automatic, "execute", varying)
    with pytest.raises(Blocked, match="vary"):
        automatic.projected("old", "new", [c], "markdown", {})
