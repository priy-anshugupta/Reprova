"""Read-only offline API examples. Input-independent adapters normalize iterators and objects."""

from .batteries import current_battery
from .domain import Check
from .issue_probes import SQL_ADAPTER, issue_checks

PROFILES = {
    "src/click": (
        "click",
        """def probe(x):
    from click.testing import CliRunner
    @lib.command()
    @lib.option('--name', default='world')
    def greet(name):
        lib.echo(name)
    response=CliRunner().invoke(greet,x)
    return [response.exit_code,response.output]
""",
        [[], ["--name", "Ada"], ["--help"], ["--name"], ["--name="], ["--bad"]],
    ),
    "more_itertools": (
        "more_itertools",
        """def probe(x):
    return [list(lib.unique_everseen(x)),list(lib.chunked(x,2)),list(lib.flatten([x,x])),list(lib.collapse(x))]
""",
        [[], [0], [1, 2, 1], [1, 1, 2, 3], [None, 0, False], ["a", "b", "c"]],
    ),
    "src/packaging": (
        "src.packaging",
        """def probe(x):
    from src.packaging.version import Version
    from src.packaging.tags import cpython_tags
    from src.packaging.requirements import Requirement
    if x.startswith('cp'):
        return [str(t) for t in cpython_tags((3,12),[x],['any'])][:15]
    if x.startswith('pkg'):
        return str(Requirement(x))
    return str(Version(x))
""",
        [
            "1.0",
            "1.0.rc1",
            "1.0+local",
            "cp312",
            "cp312t",
            "cp313t",
            "pkg[extra]>=1.0",
            "pkg; python_version > '3.8'",
        ],
    ),
    "boltons": (
        "boltons",
        """def probe(x):
    from boltons.urlutils import URL
    from boltons.listutils import BarrelList
    from boltons.timeutils import parse_timedelta
    if x.startswith("time:"):
        return parse_timedelta(x[5:]).total_seconds()
    return [URL(x).to_text(),list(BarrelList(list(x))[:4])]
""",
        [
            "https://example.org/a%20b?x=1&x=2",
            "/a/b",
            "time:2h 1m",
            "time:1.5d",
            "https://example.org/#test",
        ],
    ),
    "tqdm": (
        "tqdm",
        """def probe(x):
    from io import StringIO
    return [lib.tqdm.format_interval(x),lib.tqdm.format_sizeof(x),lib.tqdm.format_meter(0,x,0),
            list(lib.tqdm(range(min(x,3)),file=StringIO(),disable=True))]
""",
        [0, 1, 59, 60, 1024, 3601, 1000000],
    ),
    "src/markupsafe": (
        "markupsafe",
        """def probe(x):
    escaped=lib.escape(x)
    return [str(escaped),escaped.unescape(),lib.Markup(x).striptags(),str(lib.Markup('<strong>{}</strong>').format(x))]
""",
        ["", "x", "a & b", "<i>ok</i>", "'x'", "&amp;", "<a href='x'>text</a>"],
    ),
    "src/attr": (
        "attr",
        """def probe(x):
    @lib.s
    class Entry:
        value=lib.ib(default=None)
    instance=Entry(x)
    return [lib.asdict(instance),lib.asdict(lib.evolve(instance,value=x)),list(lib.astuple(instance))]
""",
        [0, False, "abc", [], [1, 2], {"a": 3}],
    ),
    "h11": (
        "h11",
        """def probe(x):
    c=lib.Connection(lib.CLIENT)
    data=c.send(lib.Request(method=b'GET',target=x.encode(),headers=[(b'host',b'example.org')]))
    c.send(lib.EndOfMessage())
    c.receive_data(b'HTTP/1.1 200 OK\\r\\nContent-Length: 0\\r\\n\\r\\n')
    return [data.decode(),type(c.next_event()).__name__,type(c.next_event()).__name__]
""",
        ["/", "/x?a=1", "/a%20b", "/x/y", "/a?a=&b=1"],
    ),
    "src/semver": (
        "semver",
        """def probe(x):
    cls=getattr(lib,'Version',None) or lib.VersionInfo
    v=cls.parse(x)
    return [str(v),str(v.bump_patch()),str(v.bump_major()),v.compare('1.0.0')]
""",
        ["0.0.0", "1.0.0", "1.2.3-rc.1", "1.2.3+build.1", "3.5.1-alpha.0"],
    ),
    "src/tomli": (
        "tomli",
        """def probe(x):
    return lib.loads(x)
""",
        ["", "x = 0", "x = [1,2,3]", "a.b.c=true", "[table]\nx = 'y'", "x=1_000", "x=[{y=2}]"],
    ),
}


def prepare(package, paths, report):
    if package in PROFILES:
        module, body, inputs = PROFILES[package]
        adapter = (
            f"""from pathlib import Path
import {module} as lib
assert Path(lib.__file__).resolve().is_relative_to(Path.cwd())
"""
            + body
        )
        checks = [
            Check(
                id=f"observe_api_{i}",
                role="preserve" if i else "control",
                rule="Exercise " + module,
                call="rv_library.probe",
                args=[x],
                expected=None,
            )
            for i, x in enumerate(inputs)
        ]
        return checks, {"rv_library.py": adapter.encode()}
    fixed = current_battery(package)
    extra = issue_checks(report, package, paths, fixed) if report else []
    adapters = {"rv_sql.py": SQL_ADAPTER} if any(c.call == "rv_sql.tokens" for c in extra) else {}
    return fixed + extra, adapters
