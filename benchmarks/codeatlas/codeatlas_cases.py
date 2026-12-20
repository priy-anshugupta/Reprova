"""Seven offline CodeAtlas behavior contracts. No upstream tests or sources are modified."""

from dataclasses import dataclass

PARSER = "codeatlas/parsing/python_ast.py"
FACTS = "codeatlas/parsing/python_facts.py"


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    path: str
    projection: str
    primary: tuple
    companion: tuple
    preserve: tuple


CASES = [
    Scenario(
        "environment",
        "Environment writes and deletions are reported as reads",
        FACTS,
        "[x.key for x in pf.module_env_reads]",
        ("os.environ['NAME'] = 'value'", []),
        ("del os.environ['OLD']", []),
        ("value = os.environ['NAME']", ["NAME"]),
    ),
    Scenario(
        "attributes",
        "Assigning an attribute marks it as read",
        PARSER,
        "pf.names_used",
        ("obj.callback = 1", ["obj"]),
        ("del obj.callback", ["obj"]),
        ("consume(obj.callback)", ["callback", "consume", "obj"]),
    ),
    Scenario(
        "exports",
        "The first literal __all__ assignment masks later replacements",
        FACTS,
        "pf.all_names",
        ("__all__ = ['old']\n__all__ = ['new']", ["new"]),
        ("__all__ = ('old',)\n__all__: list[str] = ['new']", ["new"]),
        ("__all__ = ('ok',)", ["ok"]),
    ),
    Scenario(
        "routes",
        "View names beginning with include disappear from route facts",
        FACTS,
        "[route.view for route in pf.url_patterns]",
        ("path('a/', include_summary)", ["include_summary"]),
        ("path('b/', included_items)", ["included_items"]),
        ("path('a/', main_view)\npath('b/', include('app.urls'))", ["main_view"]),
    ),
    Scenario(
        "nested",
        "Nested module conditionals hide definitions",
        PARSER,
        "[s.qualname for s in pf.symbols]",
        ("if enabled:\n    if ready:\n        def build(): pass", ["build"]),
        ("try:\n    if ready:\n        class Model: pass\nexcept Exception: pass", ["Model"]),
        ("if enabled:\n    def run():\n        def inner(): pass", ["run"]),
    ),
    Scenario(
        "headers",
        "Module call facts omit compound headers that guard definitions",
        PARSER,
        "[c.target for c in pf.module_calls]",
        ("if enabled():\n    def task(): pass", ["enabled"]),
        ("with context():\n    class Item: pass", ["context"]),
        ("if configured:\n    def run(): do_work()", []),
    ),
    Scenario(
        "fields",
        "Chained class assignments omit named fields",
        FACTS,
        "[x[0] for x in pf.symbols[0].fields]",
        ("class Config:\n    left = right = 0", ["left", "right"]),
        ("class Config:\n    a = b = c = make()", ["a", "b", "c"]),
        (
            "class Config:\n    enabled: bool = True\n    __slots__ = ()\n    label = 'x'",
            ["enabled", "label"],
        ),
    ),
]
