"""Stateful, deterministic public API examples for offline library profiles."""

from .domain import Blocked, Check, canonical, digest

# Only a developer can promote these observational probes to a reviewed requirement.
REVIEWED = {
    "abi_compatibility": (
        "tags.py",
        [
            (["none", "cp316t"], False),
            (["cp316"], True),
            (["abi3t"], False),
            (["cp316t"], False),
            (["none", "abi3t"], False),
        ],
    ),
    "copy_preserves_state": (
        "ranges.py",
        [
            ("plain", True),
            ("membership", True),
            ("slot", True),
            ("dictionary", True),
        ],
    ),
}

PACKAGING = """def abi_compatibility(abis):
    from src.packaging.tags import cpython_tags
    tags=cpython_tags((3,16),abis,["platform"])
    return any(tag.abi=="abi3" for tag in tags)

def copy_preserves_state(mode):
    from copy import copy
    from src.packaging.ranges import VersionRange
    class Slotted(VersionRange):
        __slots__=("label",)
    class WithDict(VersionRange):
        pass
    cls={"slot":Slotted,"dictionary":WithDict}.get(mode,VersionRange)
    original=cls.from_bounds("1","2")
    if mode=="membership":
        return "1.5" in original
    if cls is not VersionRange:
        original.label="stable"
    try:
        clone=copy(original)
    except TypeError as error:
        if "cannot create" not in str(error):
            raise
        return False
    return type(clone) is cls and clone==original and (cls is VersionRange or getattr(clone,"label",None)=="stable")

def requirements_equal(spec):
    from src.packaging.requirements import Requirement
    return Requirement(spec)==Requirement("example>=1")
"""

# These inputs perform normal, bounded, in-memory library operations.
SCENARIOS = {
    "src/packaging": (
        PACKAGING,
        [
            ("requirements.py", "requirements_equal", ["example>=1", "EXAMPLE>=1", "example>=2"]),
        ],
    ),
    "h11": (
        """def exchange(method):
    import h11
    client=h11.Connection(h11.CLIENT)
    server=h11.Connection(h11.SERVER)
    events=[]
    for _ in range(2):
        request=h11.Request(method=method.encode(),target=b"/",headers=[(b"host",b"example.org")])
        server.receive_data(client.send(request)+client.send(h11.EndOfMessage()))
        events.extend([type(server.next_event()).__name__,type(server.next_event()).__name__])
        response=h11.Response(status_code=200,headers=[(b"content-length",b"0")])
        client.receive_data(server.send(response)+server.send(h11.EndOfMessage()))
        events.extend([type(client.next_event()).__name__,type(client.next_event()).__name__])
        client.start_next_cycle()
        server.start_next_cycle()
    return events
""",
        [("", "exchange", ["GET", "HEAD", "POST"])],
    ),
    "src/click": (
        """def render(width):
    import click
    cmd=click.Command("example",help="A demonstration of contextual help text with multiple words and whitespace.")
    with click.Context(cmd,terminal_width=width) as ctx:
        return [cmd.get_help(ctx),cmd.get_short_help_str(limit=width)]
""",
        [("core.py", "render", [24, 48, 80])],
    ),
    "more_itertools": (
        """def seek(index):
    from more_itertools import seekable
    data=seekable(range(8))
    first=next(data)
    data.seek(index)
    return [first,list(data)]

def view(index):
    from more_itertools import SequenceView
    data=SequenceView([0,1,2,3])
    return [len(data),data[index],list(data)]

def rolling(size):
    from more_itertools import windowed
    return [list(x) for x in windowed([1,2,3,4],size)]
""",
        [
            ("more.py", "seek", [0, 2, 7]),
            ("more.py", "view", [0, -1, 2]),
            ("more.py", "rolling", [1, 3]),
        ],
    ),
    "boltons": (
        """def remove_slice(end):
    from boltons.listutils import BarrelList
    data=BarrelList(range(10))
    del data[1:end]
    return list(data)

def update(values):
    from boltons.setutils import IndexedSet
    data=IndexedSet([1,2])
    data.update(values)
    return list(data)
""",
        [
            ("listutils.py", "remove_slice", [2, 5, 9]),
            ("setutils.py", "update", [[], [2, 3, 4], [1, 1]]),
        ],
    ),
    "tqdm": (
        """def logging_context(level):
    import logging
    from tqdm.contrib.logging import logging_redirect_tqdm
    logger=logging.Logger("reprova",level)
    original=list(logger.handlers)
    with logging_redirect_tqdm(loggers=[logger]):
        count=len(logger.handlers)
    return [count,logger.handlers==original]
""",
        [("logging.py", "logging_context", [10, 20])],
    ),
}


CONTEXT = {
    "src/click": (
        "click.core.Option.get_error_hint",
        "option_hint",
        ["--verbose", "--file"],
        """def option_hint(flag):
    import click
    option=click.Option(["-x",flag])
    command=click.Command("example",params=[option])
    with click.Context(command) as context:
        return option.get_error_hint(context)
""",
    ),
    "more_itertools": (
        "more_itertools.more.combination_with_replacement_index",
        "combination_rank",
        [[], [1], [1, 1], [1, 2]],
        """def combination_rank(sequence):
    from more_itertools import combination_with_replacement_index
    return combination_with_replacement_index(sequence,[1,2,3])
""",
    ),
    "src/semver": (
        "semver.version.Version.match",
        "version_match",
        ["1.2.3", ">=1.2.3", "<2.0.0"],
        """def version_match(expression):
    from semver.version import Version
    return Version.parse("1.2.3").match(expression)
""",
    ),
    "src/dotenv": (
        "dotenv.main.load_dotenv",
        "lookup",
        [False, True],
        """def lookup(override):
    from dotenv import load_dotenv
    return load_dotenv(override=override)
""",
    ),
}


def contextual(package, entries):
    """Select operations connected to a touched base API, including indirect callers."""
    if package not in CONTEXT:
        return [], {}
    name, operation, values, source = CONTEXT[package]
    if name not in entries:
        return [], {}
    return [
        Check(
            id="observe_scenario_" + digest(canonical([operation, x]))[:14],
            role="preserve",
            call="rv_context." + operation,
            args=[x],
            expected=None,
            rule="Exercise " + name + " with a valid context",
        )
        for x in values
    ], {"rv_context.py": source.encode()}


def plan(package, paths, rule=None):
    if rule and (rule not in REVIEWED or package != "src/packaging"):
        raise Blocked("This library has no matching reviewed scenario.")
    if package not in SCENARIOS:
        return [], {}
    source, groups = SCENARIOS[package]

    def relevant(filename):
        return any(
            p.startswith(package + "/") and p.endswith("/" + filename if filename else ".py")
            for p in paths
        )

    cases = []
    if package == "src/packaging":
        for name, (filename, examples) in REVIEWED.items():
            if relevant(filename) and (not rule or name == rule):
                cases.extend((name, x, y) for x, y in examples)
    if not rule:
        for filename, name, values in groups:
            if relevant(filename):
                cases.extend((name, x, None) for x in values)
    if not cases and rule:
        raise Blocked("The reviewed scenario does not match a changed file.")
    checks = []
    for i, (name, x, expected) in enumerate(cases):
        prefix = ("req_example_" if i < 2 else "req_generated_") if rule else "observe_scenario_"
        checks.append(
            Check(
                id=prefix + digest(canonical([name, x]))[:14],
                role="control" if rule and i == 1 else "preserve",
                call="rv_scenario." + name,
                args=[x],
                expected=expected if rule else None,
                rule="Exercise " + name,
            )
        )
    return checks, {"rv_scenario.py": source.encode()} if checks else {}
