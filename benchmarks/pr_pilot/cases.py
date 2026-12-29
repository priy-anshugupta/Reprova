"""Curated examples. Selectors see the issue, primary, control and option labels and inputs."""

CASES = {}


def case(number, package, target, issue, adapter, observed, primary, control, *options):
    CASES[number] = dict(
        package=package,
        target=target,
        issue=issue,
        adapter=adapter,
        observed=observed,
        primary=primary,
        control=control,
        options=options,
    )


case(
    1408,
    "more_itertools",
    "more.py",
    "Relative seeks after a seek beyond the end must start at the requested position, with negative positions clamped to zero.",
    """from more_itertools import seekable
def call(position, delta):
    s=seekable([0,1,2])
    s.seek(position)
    s.relative_seek(delta)
    return list(s)
""",
    [2],
    ("overshoot by one then rewind one", [4, -1], []),
    ("within bounds", [2, -1], [1, 2]),
    ("far past end then rewind into data", [10, -8], [2]),
    ("rewind before the start", [5, -20], [0, 1, 2]),
    ("seek exactly to end then rewind", [3, -1], [2]),
    ("advance while already beyond end", [5, 1], []),
    ("overshoot by two then rewind to end", [5, -2], []),
    ("zero offset after overshoot", [6, 0], []),
)

case(
    1397,
    "more_itertools",
    "recipes.py",
    "A running mean of window size one must return the individual values even across extreme changes of magnitude.",
    """from more_itertools import running_mean
import math
def call(values,width):
    return [v if math.isfinite(v) else 'overflow' for v in running_mean(values,maxlen=width)]
""",
    [1e16, 0.0],
    ("large to small", [[1e16, 1.0], 1], [1e16, 1.0]),
    ("ordinary pair", [[2, 4], 2], [2.0, 3.0]),
    ("empty stream", [[], 1], []),
    ("negative large to positive small", [[-1e16, 1.0], 1], [-1e16, 1.0]),
    ("two large positives can overflow", [[1e308, 1e308], 1], [1e308, 1e308]),
    ("singleton", [[7], 1], [7.0]),
    ("mixed window of two", [[3, 5, 7], 2], [3.0, 4.0, 6.0]),
    ("repeated cancellation", [[1e16, 1.0, 2.0], 1], [1e16, 1.0, 2.0]),
)

case(
    1389,
    "more_itertools",
    "more.py",
    "Slicing a sequence view must preserve the native slice contents for string, range, array and ordinary list sequences.",
    """from more_itertools import SequenceView
from array import array
def call(kind,start,end,step):
    obj={'str':'abcdef','range':range(6),'list':list(range(6)),'array':array('i',range(6))}[kind]
    try:
        value=SequenceView(obj)[slice(start,end,step)]
        return list(value) if not isinstance(value,str) else (value if 'islice_extended' not in value else 'iterator_repr')
    except TypeError:
        return 'TypeError'
""",
    "iterator_repr",
    ("string middle", ["str", 1, 3, 1], "bc"),
    ("list slice", ["list", 0, 2, 1], [0, 1]),
    ("empty string slice", ["str", 1, 1, 1], ""),
    ("range stride", ["range", 0, 5, 2], [0, 2, 4]),
    ("array slice", ["array", 1, 4, 1], [1, 2, 3]),
    ("negative string index", ["str", -3, None, 1], "def"),
    ("reversed list", ["list", None, None, -1], [5, 4, 3, 2, 1, 0]),
    ("range reverse", ["range", 4, 1, -1], [4, 3, 2]),
)

case(
    1413,
    "more_itertools",
    "more.py",
    "Sampling an empty population with empty weights returns an empty list for any nonnegative sample size unless strict mode requires a larger population.",
    """from more_itertools import sample
def call(size,weighted,strict):
    try:
        return sample([],size,weights=[] if weighted else None,strict=strict)
    except (ValueError,IndexError) as exc:
        return type(exc).__name__
""",
    "IndexError",
    ("weighted sample of one", [1, True, False], []),
    ("unweighted", [1, False, False], []),
    ("weighted zero", [0, True, False], []),
    ("weighted large size", [100, True, False], []),
    ("strict weighted oversampling", [1, True, True], "ValueError"),
    ("strict unweighted", [1, False, True], "ValueError"),
    ("weighted size two", [2, True, False], []),
    ("strict weighted zero", [0, True, True], []),
)

case(
    1368,
    "more_itertools",
    "more.py",
    "Replacing windows on an empty iterable must never invent an item. Nonmatching input, including a genuine None, is preserved.",
    """from more_itertools import replace
def call(items,width):
    return list(replace(items,lambda *args: False,['x'],window_size=width))
""",
    [None],
    ("empty pair window", [[], 2], []),
    ("ordinary pair", [[1, 2], 2], [1, 2]),
    ("empty width one", [[], 1], []),
    ("empty larger window", [[], 5], []),
    ("real None item", [[None], 2], [None]),
    ("short nonempty input", [[1], 3], [1]),
    ("nonempty exact window", [[1, 2, 3], 3], [1, 2, 3]),
    ("empty triple window", [[], 3], []),
)

case(
    411,
    "jmespath",
    "functions.py",
    "Array membership must distinguish JSON booleans from numbers in either direction, while equal numbers and booleans of the same type match.",
    """from jmespath import search
def call(items,needle):
    return search('contains(items, needle)',{'items':items,'needle':needle})
""",
    True,
    ("true in numeric array", [[0, 1], True], False),
    ("exact boolean", [[True], True], True),
    ("ordinary number", [[2], 2], True),
    ("false versus numeric zero", [[0], False], False),
    ("integer one versus true", [[True], 1], False),
    ("empty list", [[], True], False),
    ("floating point zero versus false", [[False], 0.0], False),
    ("boolean after number", [[1, True], True], True),
)

case(
    393,
    "jmespath",
    "lexer.py",
    "The end offset of a quoted identifier, raw string or backtick literal is absolute and points just after its closing delimiter.",
    """from jmespath.lexer import Lexer
def call(expression):
    return list(Lexer().tokenize(expression))[-2]['end']
""",
    2,
    ("quoted identifier after dot", ['foo."q"'], 7),
    ("unquoted", ["foo"], 3),
    ("long identifier", ['foo."longer"'], 12),
    ("raw string with prefix", ["a || 'xyz'"], 10),
    ("numeric backtick with prefix", ["a || `123`"], 10),
    ("quoted at start", ['"abc"'], 5),
    ("raw literal at start", ["'test'"], 6),
    ("nested prefix", ['a.b.c."x"'], 9),
)

case(
    567,
    "src/humanize",
    "number.py",
    "Negative English ordinal suffixes must agree with the magnitude, including the teen exceptions. Keep the sign.",
    """from humanize import ordinal
def call(number):
    return ordinal(number)
""",
    "-1th",
    ("negative one", [-1], "-1st"),
    ("positive two", [2], "2nd"),
    ("negative twenty one", [-21], "-21st"),
    ("negative twelve", [-12], "-12th"),
    ("negative three", [-3], "-3rd"),
    ("zero", [0], "0th"),
    ("negative one hundred eleven", [-111], "-111th"),
    ("negative hundred and two", [-102], "-102nd"),
)

case(
    579,
    "src/humanize",
    "number.py",
    "Scientific fallback for metric formatting separates ordinary units with one space. Degrees and primes stay attached. No trailing space for a missing unit.",
    """from humanize import metric
def call(value,unit):
    return metric(value,unit)
""",
    "1.00 x 10⁵⁰V",
    ("large voltage", [1e50, "V"], "1.00 x 10⁵⁰ V"),
    ("ordinary voltage", [1500, "V"], "1.50 kV"),
    ("large watts", [1e50, "W"], "1.00 x 10⁵⁰ W"),
    ("no unit", [1e50, ""], "1.00 x 10⁵⁰"),
    ("degree symbol", [1e50, "°"], "1.00 x 10⁵⁰°"),
    ("prime symbol", [1e50, "′"], "1.00 x 10⁵⁰′"),
    ("tiny voltage", [1e-50, "V"], "1.00 x 10⁻⁵⁰ V"),
    ("negative watts", [-1e50, "W"], "-1.00 x 10⁵⁰ W"),
)

case(
    1643,
    "src/packaging",
    "metadata.py",
    "Parsing comma-separated Keywords should omit empty entries after trimming and preserve nonempty keywords in order.",
    """from packaging.metadata import _parse_keywords
def call(text):
    return _parse_keywords(text)
""",
    [""],
    ("empty text", [""], []),
    ("ordinary keywords", ["a,b"], ["a", "b"]),
    ("whitespace only", ["   "], []),
    ("trailing comma", ["a,"], ["a"]),
    ("repeated internal commas", ["one,,two"], ["one", "two"]),
    ("leading comma", [",a"], ["a"]),
    ("surrounding spaces", [" a , b "], ["a", "b"]),
    ("blank internal field", ["a,  ,b"], ["a", "b"]),
)
