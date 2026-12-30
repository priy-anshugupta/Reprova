"""Known local teaching examples only. Do not load third-party revisions here."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEEP = "--deep" in sys.argv
# rule, statement, failing input, control, base, correct, second valid, partial, hidden defect
FAMILIES = [
    (
        "clamp_min:0",
        "Clamp negative fees to zero.",
        -1,
        2,
        "x",
        "max(x,0)",
        "x if x>=0 else 0",
        "0 if x==-1 else x",
        "x if x==-7 else max(x,0)",
    ),
    (
        "clamp_max:8",
        "Clamp above 8.",
        9,
        4,
        "x",
        "min(x,8)",
        "8 if x>8 else x",
        "8 if x==9 else x",
        "x if x==12 else min(x,8)",
    ),
    (
        "absolute",
        "Return the absolute value.",
        -1,
        2,
        "x",
        "abs(x)",
        "x if x>=0 else -x",
        "1 if x==-1 else x",
        "x if x==-9 else abs(x)",
    ),
    (
        "at_least:18",
        "Return True for ages at least 18.",
        18,
        17,
        "False",
        "x>=18",
        "not x<18",
        "x==18",
        "x>=18 and x!=20",
    ),
    (
        "trim",
        "Trim surrounding whitespace.",
        " a ",
        "a",
        "x",
        "x.strip()",
        "x.lstrip().rstrip()",
        "x.strip(' ')",
        "x.strip() if x!='\\t' else x",
    ),
    (
        "lowercase",
        "Return lowercase text.",
        "A",
        "a",
        "x",
        "x.lower()",
        "''.join([x]).lower()",
        "x.replace('A','a')",
        "x.lower() if x!='B' else x",
    ),
    (
        "deduplicate",
        "Deduplicate preserving order.",
        [1, 1],
        [1, 2],
        "x",
        "list(dict.fromkeys(x))",
        "sorted(set(x),key=x.index)",
        "[1] if x==[1,1] else x",
        "x if x==[2,2] else list(dict.fromkeys(x))",
    ),
]
LABELS = ["correct", "alternate", "partial", "hidden", "unchanged"]


def fixture(index, label):
    rule, description, bug, control, original, good, alt, partial, hidden = FAMILIES[index]
    name = f"case{index}_{label}"
    choices = dict(zip(LABELS, [good, alt, partial, hidden, original], strict=True))

    def source(body):
        return f"def {name}(x):\n    return {body}\n"

    return name, source(original), source(choices[label])


def oracle(index, x):
    return [
        lambda: max(0, x),
        lambda: min(8, x),
        lambda: abs(x),
        lambda: x >= 18,
        lambda: x.strip(),
        lambda: x.lower(),
        lambda: list(dict.fromkeys(x)),
    ][index]()


def batch(indices):
    from reprova.domain import Check, canonical
    from reprova.requirements import apply_rule

    tests = []
    versions = ["", ""]
    for i in indices:
        rule, description, bug, control, *_ = FAMILIES[i]
        for label in LABELS:
            name, a, b = fixture(i, label)
            for j, source in enumerate((a, b)):
                versions[j] += source
            text = (
                description
                + "\n~~~python\n"
                + "".join(f"assert {name}({v!r}) == {oracle(i, v)!r}\n" for v in (bug, control))
                + "~~~"
            )
            seed = Check(
                id="observe_seed",
                call=f"sample.{name}",
                role="control",
                args=[bug],
                expected=None,
                rule="Fixture",
            )
            cases = apply_rule(text, rule, [seed], deep=DEEP)
            assert all(canonical(c.expected) == canonical(oracle(i, c.args[0])) for c in cases)
            tests.extend(cases)
    tests[0] = tests[0].model_copy(update={"role": "control"})
    trees = [{"sample.py": s.encode()} for s in versions]
    lines = [
        {
            "sample.py": [
                n
                for n, (a, b) in enumerate(zip(*[s.splitlines() for s in versions], strict=True), 1)
                if a != b
            ]
        }
    ] * 2
    return tests, trees, lines


def reprova():
    from reprova.automatic import compare
    from reprova.bootstrap import ensure
    from reprova.requirements import assess
    from reprova.screen import paired

    backend = ensure()
    times = []
    results = {}
    inputs = {}
    for indices in [[i] for i in range(len(FAMILIES))] if DEEP else ([0, 1, 2], [3, 4], [5, 6]):
        tests, trees, lines = batch(indices)

        def run(jobs, order, trees=trees, lines=lines, index=indices[0], tests=tests):
            os.environ["REPROVA_JOBS"] = str(jobs)
            start = time.perf_counter()
            pair = compare(trees, order, ".", backend, lines)
            times.append(
                dict(
                    start_index=index,
                    jobs=jobs,
                    seconds=round(time.perf_counter() - start, 3),
                    reverse=order is not tests,
                )
            )
            return pair

        jobs = [2] if DEEP else [2, 1] if indices[0] == 3 else [1, 2]
        a, *other = [run(j, tests) for j in jobs]
        assert all(a == b for b in other)
        reverse = run(2, tests[::-1])
        assert [r["checks"] for r in reverse] == [r["checks"] for r in a]
        rows = paired(*a, tests)
        for i in indices:
            for label in LABELS:
                name = fixture(i, label)[0]
                subset = [
                    (t, r) for t, r in zip(tests, rows, strict=True) if t.call == "sample." + name
                ]
                status, miss = assess([r for _, r in subset])
                results[name] = dict(
                    status=status, counterexamples=[t.args[0] for t, _ in subset if t.id in miss]
                )
                inputs[name] = [t.args[0] for t, _ in subset]
        print(indices, len(tests), times[-3:], flush=True)
    return results, inputs, times


def main():
    results, inputs, times = reprova()
    bench = Path(".reprova/breadth")
    bench.mkdir(parents=True, exist_ok=True)
    (bench / "inputs.json").write_text(json.dumps(inputs), encoding="utf8")
    script = HERE / "compare_pytest.py"
    subprocess.run([sys.argv[1], str(script)], check=True)
    runner = json.loads((bench / "pytest.json").read_bytes())
    for name, result in results.items():
        result.update(runner["outcomes"][name])
        result["sample_size"] = len(inputs[name])
    summary = {}
    for label in LABELS:
        group = [v for k, v in results.items() if k.endswith("_" + label)]
        summary[label] = {
            k: sum(v[k] for v in group) for k in ("examples", "same_inputs", "hypothesis")
        }
        summary[label].update(
            {s: sum(v["status"] == s for v in group) for s in sorted({v["status"] for v in group})}
        )
    print(summary)
    (HERE / ("deep.json" if DEEP else "comparison.json")).write_text(
        json.dumps(
            dict(summary=summary, times=times, versions=runner["versions"], results=results),
            indent=2,
        )
        + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    main()
