"""Generate bounded, typed probes from a report, never from a proposed implementation."""

import ast
import re
import textwrap
from pathlib import PurePosixPath

from .discover import literal, neighbors
from .domain import Blocked, Check, canonical, digest

# Return JSON instead of the parser's object repr. This adapter is identical on both sides.
SQL_ADAPTER = b"""def tokens(text):
    import sqlparse
    from pathlib import Path
    assert Path(sqlparse.__file__).resolve().is_relative_to(Path.cwd())
    def visit(t):
        if getattr(t, 'is_group', False):
            return [type(t).__name__, [visit(child) for child in t.tokens]]
        return [str(t.ttype), t.value]
    return [visit(s) for s in sqlparse.parse(text)]
"""

EXTENSIONS = (
    "abbr admonition attr_list codehilite def_list extra fenced_code footnotes md_in_html "
    "meta nl2br sane_lists smarty tables toc wikilinks"
).split()
ALIASES = {
    "abbreviation": "abbr",
    "attribute list": "attr_list",
    "definition list": "def_list",
    "code highlighting": "codehilite",
    "fenced code": "fenced_code",
    "footnote": "footnotes",
    "markdown in html": "md_in_html",
    "table of contents": "toc",
    "smart quotes": "smarty",
    "wiki link": "wikilinks",
    "table": "tables",
    "metadata": "meta",
}
FENCE = re.compile(r"^ {0,3}([\x60~]{3,})([^\n]*)\n(.*?)^ {0,3}\1[ \t]*$", re.M | re.S)
OUTPUT = re.compile(r"\b(?:expected|actual|output|result|renders? to|produces?|traceback)\b", re.I)


def blocks(text):
    text = text[:16000].replace("\r\n", "\n")
    for match in FENCE.finditer(text):
        label = match[2].strip().lower()
        prefix = text[: match.start()].strip().split("\n")[-1][-120:]
        yield match[3].rstrip("\n"), label, prefix
    remainder = FENCE.sub("\n", text)
    for m in re.finditer(r"(?m)(?:(?:^    |^\t).*(?:\n|$))+", remainder):
        yield (
            textwrap.dedent(m[0]).strip("\n"),
            "",
            remainder[: m.start()].strip().split("\n")[-1][-120:],
        )
    for m in re.finditer(r"(?<!\x60)\x60([^\n\x60]{1,240})\x60(?!\x60)", remainder):
        yield m[1], "inline", remainder[max(0, m.start() - 60) : m.start()].strip().split("\n")[-1]


def snippets(text, *, positional_only=False):
    """Parse literal calls and assignments without evaluating report code."""
    if len(text) > 6000:
        return
    try:
        tree = ast.parse(re.sub(r"(?m)^ *(?:>>> |\.\.\. )", "", text))
    except (SyntaxError, ValueError, RecursionError):
        return
    values = {}
    for stmt in tree.body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
        ):
            name = stmt.targets[0].id
            values.pop(name, None)
            try:
                values[name] = literal(stmt.value)
            except (ValueError, TypeError, OverflowError, RecursionError):
                pass
        expr = stmt.test if isinstance(stmt, ast.Assert) else getattr(stmt, "value", None)
        if not isinstance(expr, ast.AST):
            continue
        for call in ast.walk(expr):
            if (
                not isinstance(call, ast.Call)
                or not call.args
                or (positional_only and call.keywords)
                or call.keywords
                and any(k.arg is None for k in call.keywords)
            ):
                continue
            fn = call.func
            if isinstance(fn, ast.Attribute):
                name = fn.attr
            elif isinstance(fn, ast.Name):
                name = fn.id
            else:
                continue
            try:
                args = [values[a.id] if isinstance(a, ast.Name) else literal(a) for a in call.args]
                want = None
                if (
                    isinstance(stmt, ast.Assert)
                    and isinstance(expr, ast.Compare)
                    and expr.left is call
                    and len(expr.ops) == 1
                    and isinstance(expr.ops[0], ast.Eq)
                    and not call.keywords
                ):
                    want = literal(expr.comparators[0])
                yield name, args, want
            except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
                continue


def examples(text):
    primary = []
    inline = []
    fallback = []
    for raw, label, prefix in blocks(text):
        if len(raw) > 5000 or not raw.strip():
            continue
        calls = list(snippets(raw))
        for name, args, _ in calls:
            if name in {
                "convert",
                "markdown",
                "format",
                "split",
                "parse",
                "dedent",
                "print",
                "StringIO",
                "dotenv_values",
            } and isinstance(args[0], str):
                primary.append(args[0])
        if label in ("python", "py", "python3", "pycon") or re.search(
            r"(?m)^(?:>>>|import |from |Traceback )", raw
        ):
            continue
        if label == "inline":
            inline.append(raw)
        elif OUTPUT.search(prefix) or label in ("html", "output", "xml", "console"):
            fallback.append(raw)
        else:
            primary.append(raw)
    return list(
        dict.fromkeys(
            v for v in primary + inline + fallback if 0 < len(v) <= 1200 and "\0" not in v
        )
    )[:10]


def extensions(text, paths):
    lower = text.lower().replace("-", " ").replace("_", " ")
    named = [PurePosixPath(p).stem for p in sorted(paths) if p.startswith("markdown/extensions/")]
    named.extend(k for k in EXTENSIONS if re.search(r"\b" + k.replace("_", " ") + r"\b", lower))
    named.extend(v for k, v in ALIASES.items() if k in lower)
    return list(dict.fromkeys(k for k in named if k in EXTENSIONS))[:5]


def markdown_inputs(text, paths):
    exts = extensions(text, paths)
    samples = examples(text)
    hints = [
        ("toc", "# Hello, World!\n\n# Hello, World!\n\n[TOC]"),
        ("abbr", "A.B. and A.B.\n\n*[A.B.]: Example"),
        ("tables", "a | b\n--- | ---\n1 | 2"),
        ("fenced_code", "~~~python\nprint(1)\n~~~"),
        ("md_in_html", '<div markdown="1">\n\n*hello*\n\n</div>'),
        ("footnotes", "Text[^1]\n\n[^1]: Note"),
        ("attr_list", "# Header {#item .example}"),
        ("def_list", "Title\n:    Definition"),
        ("admonition", '!!! note "Example"\n    **content**'),
        ("smarty", '"*hello*" -- world ...'),
        ("wikilinks", "[[Example Page]]"),
        ("sane_lists", "1. first\n2. second\n\n* item"),
        ("meta", "Title: Hello\n\nBody"),
    ]
    seeds = [s for ext, s in hints if ext in exts]
    for k, s in [
        ("link", "[link](a(b)c)"),
        ("html", "<div>\n\n*text*\n\n</div>"),
        ("emphasis", "***a**b*"),
        ("list", "1. a\n    - b"),
        ("code", "\x60a & b\x60"),
    ]:
        if k in text.lower():
            seeds.append(s)
    sources = list(dict.fromkeys(samples + seeds))
    if not sources:
        return
    options = [exts, exts[:1], [], *[[e] for e in exts[1:]]]

    def item(value, ext):
        return (
            "markdown.markdown",
            [value],
            {"extensions": ["markdown.extensions." + x for x in ext]},
        )

    for value in sources[:7]:
        yield item(value, exts)
    for ext in options[1:]:
        for value in sources[:3]:
            yield item(value, ext)
    for transform in (
        lambda s: s + "\n\n" + s,
        lambda s: "Before\n\n" + s + "\n\nAfter",
        lambda s: s.strip(),
        lambda s: s + "\n",
        lambda s: "> " + s.replace("\n", "\n> "),
        lambda s: s.replace("\n\n", "\n"),
        lambda s: s.replace("\n", "\r\n"),
        lambda s: "**" + s + "**",
        lambda s: "- " + s.replace("\n", "\n  "),
    ):
        for value in sources[:3]:
            yield item(transform(value), exts)


def sql_inputs(text):
    seeds = examples(text)
    for word in re.findall(r"\b[A-Z][A-Z_]{2,28}\b", text[:1000])[:4]:
        seeds.extend(["SELECT " + word + " FROM t", "SELECT * FROM t WHERE x " + word + " y"])
    for sql in seeds[:5]:
        yield "rv_sql.tokens", [sql], {}
        yield "sqlparse.format", [sql], {"keyword_case": "upper", "reindent": True}
        yield "sqlparse.split", [sql], {}
    for sql in seeds[:3]:
        yield "sqlparse.format", [sql], {"strip_comments": True}
        yield "sqlparse.format", [sql.lower()], {"keyword_case": "upper"}
        yield "rv_sql.tokens", [sql.lower()], {}
        yield "rv_sql.tokens", [sql.rstrip(";") + "; SELECT 2;"], {}
        yield "sqlparse.split", [sql + ";\nSELECT 2;"], {}


def issue_checks(text, package, paths, existing=(), limit=19):
    """The report can supply data but never new modules, commands or extension code."""
    if not 1 <= limit <= 20:
        raise ValueError("Choose 1 to 20 issue checks")
    text = text[:16000]
    seen = {canonical([c.call, c.args, c.kwargs]) for c in existing}
    result = []

    def add(call, args, kwargs, want=None):
        key = canonical([call, args, kwargs])
        if len(result) >= limit or key in seen or len(key) > 2200:
            return
        seen.add(key)
        kind = "observe" if want is None else "assert"
        result.append(
            Check(
                id=f"{kind}_issue_" + digest(key)[:12],
                role="preserve",
                rule=f"Issue example for {call}"[:490],
                call=call,
                args=args,
                kwargs=kwargs,
                expected=want,
            )
        )

    if package == "markdown":
        stream = markdown_inputs(text, paths)
    elif package == "sqlparse":
        stream = sql_inputs(text)
    elif package == "src/dotenv":
        stream = (
            ("rv_stream.parse", [x], {})
            for s in examples(text)
            for x in (s, s + "\n", s.replace("\n", "\r\n"), s + "\n" + s)
        )
    else:
        stream = ()
    for call, args, kwargs in stream:
        add(call, args, kwargs)
        if len(result) >= limit:
            return result
    if package is None:
        # Only calls independently discovered on the original production code.
        calls = {}
        for source in [text, *[s for s, _, _ in list(blocks(text))[:30]]]:
            for name, args, want in snippets(source, positional_only=True):
                candidates = {
                    c.call
                    for c in existing
                    if c.call and c.call.split(".")[-1] == name and len(c.args) == len(args)
                }
                if len(candidates) != 1:
                    continue
                call = candidates.pop()
                key = canonical([call, args, {}])
                if key in calls:
                    prior = calls[key][2]
                    if (
                        prior is not None
                        and want is not None
                        and canonical(prior) != canonical(want)
                    ):
                        raise Blocked("Conflicting issue assertions for the same input")
                    if want is None:
                        continue
                calls[key] = (call, args, want)
        for key, (call, args, want) in calls.items():
            if want is not None:
                seen.discard(key)
            add(call, args, {}, want)
        for call, args, _ in calls.values():
            for i, v in enumerate(args):
                for alternate in neighbors(v):
                    add(call, [*args[:i], alternate, *args[i + 1 :]], {})
    return result
