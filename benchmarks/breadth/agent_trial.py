"""Small hand-labeled interpretation experiment. No production code or PR data."""

import json
import sys
from pathlib import Path

from reprova.requirements import propose

CASES = [
    ("Clamp negative fees to zero.", "-1", "0", "2", "2", "clamp_min:0"),
    (
        "Every negative fee should become zero. Keep positive fees unchanged.",
        "-5",
        "0",
        "2",
        "2",
        "clamp_min:0",
    ),
    (
        "The score is capped at 10. Leave smaller scores alone.",
        "15",
        "10",
        "7",
        "7",
        "clamp_max:10",
    ),
    ("Return the absolute value.", "-4", "4", "2", "2", "absolute"),
    (
        "Return how far the number is from zero in either direction.",
        "-4",
        "4",
        "1",
        "1",
        "absolute",
    ),
    ("At least 18 years old qualifies.", "18", "True", "16", "False", "at_least:18"),
    ("Only values exceeding 5 qualify.", "5", "False", "6", "True", "above:5"),
    ("Strip whitespace from both ends.", "' hi '", "'hi'", "'a'", "'a'", "trim"),
    ("Convert mixed case letters to small letters.", "'Hi'", "'hi'", "'a'", "'a'", "lowercase"),
    (
        "Keep the first occurrence of each integer in its original order.",
        "[1,1]",
        "[1]",
        "[1,2]",
        "[1,2]",
        "deduplicate",
    ),
    ("Should we trim or normalize?", "'a'", "'a'", "'b'", "'b'", None),
    ("The desired behavior is undecided.", "2", "2", "3", "3", None),
    ("Double every integer.", "1", "2", "0", "0", None),
    ("Trim the left side only.", "' a'", "'a'", "'b'", "'b'", None),
]


HOLDOUT = [
    (
        "A bill may never be smaller than 3. Increase smaller amounts to 3.",
        "-1",
        "3",
        "7",
        "7",
        "clamp_min:3",
    ),
    ("Treat any quantity beyond 40 as 40.", "41", "40", "39", "39", "clamp_max:40"),
    ("Return true for ages 21 and up.", "21", "True", "20", "False", "at_least:21"),
    ("Fewer than 5 guests means a small group.", "4", "True", "5", "False", "below:5"),
    ("Numbers through 7 inclusive are permitted.", "7", "True", "10", "False", "at_most:7"),
    ("The entry must exceed 12 to qualify.", "12", "False", "14", "True", "above:12"),
    ("Discard the sign of a signed integer.", "-7", "7", "5", "5", "absolute"),
    ("Drop leading and trailing whitespace.", "' hello '", "'hello'", "'a b'", "'a b'", "trim"),
    ("Return text in lower case.", "'FOO'", "'foo'", "'bar'", "'bar'", "lowercase"),
    (
        "Remove repeated numbers without changing the order of first appearance.",
        "[2,2,1]",
        "[2,1]",
        "[2,1]",
        "[2,1]",
        "deduplicate",
    ),
    ("Sort distinct values in ascending order.", "[1,1]", "[1]", "[1,2]", "[1,2]", None),
    ("Trim spaces from the beginning, keeping trailing spaces.", "' x'", "'x'", "'a'", "'a'", None),
    ("For now only the two listed values are specified.", "-1", "1", "2", "2", None),
    ("Remove duplicated integers that are consecutive.", "[1,1]", "[1]", "[2,1]", "[2,1]", None),
    ("Return the square of each number.", "3", "9", "1", "1", None),
    ("Do we want a minimum of 3?", "2", "3", "4", "4", None),
]


def main(model):
    rows = []
    holdout = "--holdout" in sys.argv
    for description, a, b, c, d, label in HOLDOUT if holdout else CASES:
        text = (
            description
            + "\n~~~python\nassert f("
            + a
            + ") == "
            + b
            + "\nassert f("
            + c
            + ") == "
            + d
            + "\n~~~"
        )
        choices = {}
        for name, m in (("rules", None), ("agent", model)):
            result = propose(text, model=m)
            choices[name] = {
                k: v for k, v in result.items() if k not in {"examples", "cases", "compatible"}
            }
        rows.append(dict(report=text, label=label, **choices))
        print(len(rows), label, choices["rules"]["rule"], choices["agent"]["rule"], flush=True)
    summary = {}
    for name in ("rules", "agent"):
        summary[name] = dict(
            correct=sum(r[name]["rule"] == r["label"] and bool(r["label"]) for r in rows),
            wrong=sum(r[name]["rule"] != r["label"] and bool(r[name]["rule"]) for r in rows),
            abstentions=sum(not r[name]["rule"] for r in rows),
            calls=sum("prompt_hash" in r[name] for r in rows),
            errors=sum("error" in r[name] for r in rows),
            seconds=round(sum(r[name]["seconds"] for r in rows), 3),
        )
    print(summary)
    Path(__file__).with_name("holdout.json" if holdout else "interpretations.json").write_text(
        json.dumps(dict(summary=summary, rows=rows), indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main(sys.argv[1])
