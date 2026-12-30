"""Small independent probes for package APIs with stable, explicit examples."""

from .domain import Check

DOTENV = b"""from io import StringIO
from pathlib import Path

def parse(text):
    import dotenv
    assert Path(dotenv.__file__).resolve().is_relative_to(Path.cwd())
    return dict(dotenv.dotenv_values(stream=StringIO(text)))
"""


def examples(package):
    if package == "sqlparse":
        for name, sql, wanted in (
            ("split_statements", "select 1; select 2;", ["select 1;", "select 2;"]),
            ("split_quoted_semicolon", "select 'a;b'; select 2", ["select 'a;b';", "select 2"]),
            ("split_dollar_quoted_string", "select $$a;b$$;", ["select $$a;b$$;"]),
            ("split_trailing_whitespace", "select 1;  \n", ["select 1;"]),
            ("split_begin_end", "BEGIN; SELECT 1; END;", ["BEGIN;", "SELECT 1;", "END;"]),
            ("split_empty", "", []),
            ("split_line_comment", "SELECT 1; -- ok\nSELECT 2;", ["SELECT 1; -- ok", "SELECT 2;"]),
            (
                "split_case_expression",
                "SELECT CASE WHEN x THEN 'a;b' END; SELECT 2;",
                ["SELECT CASE WHEN x THEN 'a;b' END;", "SELECT 2;"],
            ),
        ):
            yield name, "sqlparse.split", sql, {}, wanted
        for name, sql, options, wanted in (
            (
                "format_keyword_case",
                "select 'from' from t",
                {"keyword_case": "upper"},
                "SELECT 'from' FROM t",
            ),
            (
                "format_identifier_case",
                'SELECT "Name", Foo FROM T',
                {"identifier_case": "lower"},
                'SELECT "Name", foo FROM t',
            ),
            ("strip_comments_space", "SELECT/*x*/1", {"strip_comments": True}, "SELECT 1"),
            (
                "strip_comments_inside_string",
                "SELECT '--test'",
                {"strip_comments": True},
                "SELECT '--test'",
            ),
            (
                "strip_whitespace",
                "SELECT    a   FROM  t",
                {"strip_whitespace": True},
                "SELECT a FROM t",
            ),
            (
                "format_reindent",
                "select a from t where a = 1",
                {"reindent": True},
                "select a\nfrom t\nwhere a = 1",
            ),
            (
                "format_window_function",
                "select sum(x) over (partition by k) from t",
                {"keyword_case": "upper"},
                "SELECT sum(x) OVER (PARTITION BY k) FROM t",
            ),
            (
                "format_cte",
                "with x as (select 1) select * from x",
                {"keyword_case": "upper"},
                "WITH x AS (SELECT 1) SELECT * FROM x",
            ),
            (
                "format_join",
                "select a from t left join u on t.k=u.k",
                {"keyword_case": "upper"},
                "SELECT a FROM t LEFT JOIN u ON t.k=u.k",
            ),
            (
                "format_json_operator",
                "SELECT data->>'key' FROM t",
                {"use_space_around_operators": True},
                "SELECT data->>'key' FROM t",
            ),
            (
                "format_limit_offset",
                "select 1 limit 1 offset 2",
                {"keyword_case": "upper"},
                "SELECT 1 LIMIT 1 OFFSET 2",
            ),
            (
                "format_nested_comment",
                "select /* outer /* inner */ end */ 1",
                {},
                "select /* outer /* inner */ end */ 1",
            ),
        ):
            yield name, "sqlparse.format", sql, options, wanted
    elif package == "markdown":
        for name, source, html, extensions in (
            ("inline_backtick_code", "\x60<a>&\x60", "<p><code>&lt;a&gt;&amp;</code></p>", []),
            ("escape_asterisk", r"\*text\*", "<p>*text*</p>", []),
            (
                "strong_emphasis",
                "**bold** and *em*",
                "<p><strong>bold</strong> and <em>em</em></p>",
                [],
            ),
            ("intraword_underscore", "a_b_c", "<p>a_b_c</p>", []),
            ("link_parentheses", "[x](a(b)c)", '<p><a href="a(b)c">x</a></p>', []),
            ("link_title", '[x](url "title")', '<p><a href="url" title="title">x</a></p>', []),
            ("image_alt", "![alt](img.png)", '<p><img alt="alt" src="img.png" /></p>', []),
            ("reference_link", "[x][id]\n\n[id]: /a", '<p><a href="/a">x</a></p>', []),
            ("list_unordered", "- a\n- b", "<ul>\n<li>a</li>\n<li>b</li>\n</ul>", []),
            ("heading_setext", "Hello\n===", "<h1>Hello</h1>", []),
            ("blockquote", "> hello", "<blockquote>\n<p>hello</p>\n</blockquote>", []),
            ("raw_html_block", "<div>\n*x*\n</div>", "<div>\n*x*\n</div>", []),
            ("entity", "a & b", "<p>a &amp; b</p>", []),
            ("line_break", "a  \nb", "<p>a<br />\nb</p>", []),
            ("empty", "  \n", "", []),
            (
                "fenced_code",
                "~~~\nx < 2\n~~~",
                "<pre><code>x &lt; 2\n</code></pre>",
                ["fenced_code"],
            ),
            (
                "toc_duplicate_ids",
                "# Hi\n\n# Hi",
                '<h1 id="hi">Hi</h1>\n<h1 id="hi_1">Hi</h1>',
                ["toc"],
            ),
            ("extension_attr_list", "# Hi {#test}", '<h1 id="test">Hi</h1>', ["attr_list"]),
            ("extension_nl2br", "a\nb", "<p>a<br />\nb</p>", ["nl2br"]),
            ("horizontal_rule", "---", "<hr />", []),
        ):
            yield name, "markdown.markdown", source, {"extensions": extensions}, html
    elif package == "src/dotenv":
        for name, source, wanted in (
            ("parse_export", "export A=v\n", {"A": "v"}),
            ("parse_comment", "A=v # comment", {"A": "v"}),
            ("parse_hash", "A=a#b", {"A": "a#b"}),
            ("parse_empty", "A=", {"A": ""}),
            ("parse_without_value", "A", {"A": None}),
            ("parse_single_quote", "A='a b'", {"A": "a b"}),
            ("parse_double_quote", 'A="a # b"', {"A": "a # b"}),
            ("parse_escaped_newline", 'A="a\\nb"', {"A": "a\nb"}),
            ("parse_multiline", 'A="a\nb"', {"A": "a\nb"}),
            ("parse_escaped_single_quote", r"A='a\'b'", {"A": "a'b"}),
            ("parse_quoted_key", "'A'=b", {"A": "b"}),
            ("parse_dotted_key", "A.B=b", {"A.B": "b"}),
            ("parse_spaces", "  A = v  ", {"A": "v"}),
            ("parse_unicode", "A=café", {"A": "café"}),
            ("parse_duplicate", "A=1\nA=2", {"A": "2"}),
            ("expand_variable", "RV_X=ok\nB=" + "$" + "{RV_X}", {"RV_X": "ok", "B": "ok"}),
            ("expand_default", "B=" + "$" + "{REPROVA_MISSING:-yes}", {"B": "yes"}),
            ("bare_dollar", "A=$RV_X", {"A": "$RV_X"}),
            ("parse_crlf", "A=one\r\nB=two\r\n", {"A": "one", "B": "two"}),
            ("parse_equals_sign", "A=x=y", {"A": "x=y"}),
        ):
            yield name, "rv_stream.parse", source, {}, wanted


def battery(package):
    return [
        Check(
            id=name,
            role="preserve" if index else "control",
            rule=name.replace("_", " "),
            call=call,
            args=[arg],
            kwargs=kwargs,
            expected=want,
        )
        for index, (name, call, arg, kwargs, want) in enumerate(examples(package))
    ]


def current_battery(package):
    """Compatibility corrections after round one. Keep the study inputs reproducible."""
    checks = battery(package)
    for check in checks:
        if package == "markdown":
            check.kwargs["extensions"] = [
                "markdown.extensions." + name for name in check.kwargs["extensions"]
            ]
        if check.id == "format_json_operator":
            check.expected = "SELECT data ->> 'key' FROM t"
    return checks
