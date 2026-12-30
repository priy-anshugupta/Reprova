"""Bounded coverage feedback. Candidate code and observed values are never test oracles."""

import ast

from .discover import boundaries, neighbors, parse
from .domain import Check, canonical, digest


def gaps(rows, targets):
    missing = [
        {(path, line) for path, lines in scope.items() for line in lines} for scope in targets
    ]
    for row in rows:
        if row["finding"] == "INCONCLUSIVE":
            continue
        for i, side in enumerate(("base", "head")):
            for path, lines in row["hits"][side].items():
                missing[i].difference_update((path, n) for n in lines)
    return missing


def branch_values(files, check, paths):
    """Inspect only a matching function's original comparisons."""
    module, name = check.call.rsplit(".", 1)
    suffix = module.replace(".", "/") + ".py"
    for path in sorted(paths):
        if not (path == suffix or path.endswith("/" + suffix)) or path not in files:
            continue
        tree = parse(files[path])
        if tree is None:
            continue
        for fn in tree.body:
            if not isinstance(fn, ast.FunctionDef) or fn.name != name:
                continue
            for i, param in enumerate([*fn.args.posonlyargs, *fn.args.args][: len(check.args)]):
                arg = check.args[i]
                if type(arg) is int:
                    yield from ((i, n) for n in boundaries(fn, param.arg))
                if type(arg) is str:
                    for test in ast.walk(fn):
                        if (
                            isinstance(test, ast.Compare)
                            and isinstance(test.left, ast.Name)
                            and test.left.id == param.arg
                        ):
                            for c in test.comparators:
                                if (
                                    isinstance(c, ast.Constant)
                                    and isinstance(c.value, str)
                                    and len(c.value) <= 120
                                ):
                                    yield i, c.value
                                    yield i, c.value + " "


def variations(files, c, paths):
    yield from branch_values(files, c, paths)
    for i, v in enumerate(c.args):
        if type(v) is int:
            values = [v - 1, v + 1, 0, -1, 1, 2, -2, 10, 100, 255, 256]
        elif type(v) is float:
            values = [0.0, -0.5, 0.5, v - 1.0, v + 1.0]
        elif type(v) is str:
            values = [
                v.strip(),
                v.upper(),
                v.lower(),
                v + "\n",
                "",
                v + v,
                " " + v + " ",
                v.replace(" ", "\t"),
            ]
        elif type(v) is list:
            values = [*neighbors(v), v + v, list(reversed(v)) + v]
        else:
            values = list(neighbors(v))
        for value in values:
            yield i, value


def generate(files, checks, missing, budget=8):
    """Round-robin the affected existing calls, never new functions or modules."""
    if not 1 <= budget <= 16:
        raise ValueError("Choose a coverage budget from 1 through 16")
    paths = {path for group in missing for path, _ in group}
    if not paths:
        return []
    seen = {canonical([c.call, c.args, c.kwargs]) for c in checks}

    def priority(c):
        module = c.call.rsplit(".", 1)[0].replace(".", "/") + ".py"
        return (
            not any(p == module or p.endswith("/" + module) for p in paths),
            "_issue_" not in c.id,
        )

    streams = [
        (c, variations(files, c, paths))
        for c in sorted(checks, key=priority)
        if c.call and c.args and not c.id.startswith(("observe_route_", "observe_scenario_"))
    ]
    result = []
    while streams and len(result) < budget:
        more = []
        for c, stream in streams:
            for i, value in stream:
                args = list(c.args)
                args[i] = value
                key = canonical([c.call, args, c.kwargs])
                if key in seen or len(key) > 2200:
                    continue
                seen.add(key)
                result.append(
                    Check(
                        id="observe_guided_" + digest(key)[:12],
                        role="preserve",
                        call=c.call,
                        args=args,
                        kwargs=c.kwargs,
                        expected=None,
                        rule="Explore uncovered behavior of " + c.call[:430],
                    )
                )
                more.append((c, stream))
                break
            if len(result) == budget:
                break
        streams = more
    return result


def follow_up(files, checks, rows, missing, details, budget=8):
    """Vary only values, never module names, constructors, or adapter instructions."""
    if not any(missing):
        return [], {}
    paths = {p for group in missing for p, _ in group}
    valid = {r["id"] for r in rows if r["finding"] != "INCONCLUSIVE"}
    available = [c for c in checks if c.id in valid]
    ordinary = generate(files, available, missing, budget)
    streams = []
    ordinary_calls = {c.call for c in available if c.id not in details}
    for check in available:
        if check.id not in details:
            continue
        info = details[check.id]
        if "fixtures" in info:
            continue
        if len(info["chain"]) == 1 and info["chain"][0] in ordinary_calls:
            continue
        args, kwargs = check.args[6]
        # A helper's cutoffs are hypotheses about public arguments, never an oracle.
        exposed = check.model_copy(update=dict(call=info["chain"][-1], args=args, kwargs=kwargs))
        streams.append((check, variations(files, exposed, paths)))
    seen = {canonical([c.call, c.args, c.kwargs]) for c in checks}
    added = []
    metadata = {}
    # Reserve half the slots for ordinary feedback when both strategies are available.
    quota = budget - min(len(ordinary), budget // 2)
    while streams and len(added) < quota:
        for c, stream in streams.copy():
            for i, v in stream:
                args, kwargs = c.args[6]
                varied = [*args[:i], v, *args[i + 1 :]]
                data = [*c.args[:6], [varied, kwargs]]
                key = canonical([c.call, data, {}])
                if key in seen or len(key) > 2200:
                    continue
                seen.add(key)
                ident = "observe_route_guided_" + digest(key)[:14]
                added.append(c.model_copy(update={"args": data, "id": ident, "role": "preserve"}))
                metadata[ident] = dict(details[c.id], source="coverage", seed=c.id)
                break
            else:
                streams.remove((c, stream))
            if len(added) >= quota:
                break
    return ordinary[: budget - len(added)] + added, metadata
