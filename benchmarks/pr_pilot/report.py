"""Summarize sealed Docker evidence. Score the same measured rows under each budget."""

import argparse
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

from cases import CASES
from pilot import PINS, ROOT
from select_checks import combine, make_prompt

from reprova import engine
from reprova.domain import canonical, digest

METHODS = {
    "fixed": ("First two after shuffle", []),
    "one": ("One investigator", ["investigator"]),
    "reconsider": ("One investigator with second pass", ["investigator", "reconsider"]),
    "two": ("Investigator and independent reviewer", ["investigator", "reviewer"]),
    "reviewer_only": ("Reviewer alone", ["reviewer"]),
    "all": ("All six approved checks", []),
}


def read(n, mode):
    row = json.loads((ROOT / f"{n}-{mode}.json").read_bytes())
    folder = engine.stored(row["run_id"])
    original = json.loads((folder / "result.json").read_bytes())
    if any(row.get(k) != v for k, v in original.items()) or row["base"] != PINS[str(n)]["base"]:
        raise ValueError("Study row does not match the sealed run")
    if mode == "head" and row["review"]["head"] != PINS[str(n)]["head"]:
        raise ValueError("Different commit")
    if mode == "head" and row["live"] != bool(row["review"]["pr"]):
        raise ValueError("PR freshness status mismatch")
    if row["backend"]["kind"] != "docker" or row["attempts"] != 3:
        raise ValueError("Expected three Docker trials per revision")
    cases = CASES[n]
    expected = [cases["primary"], cases["control"], *cases["options"]]
    for check, (label, args, want) in zip(row["rows"], expected, strict=True):
        if check["rule"] != label or canonical(
            [check["input"]["args"], check["expected"]]
        ) != canonical([args, want]):
            raise ValueError("Case definitions changed")
    return {
        k: row[k]
        for k in (
            "run_id",
            "attempts",
            "seal",
            "patch",
            "backend",
            "reproduction",
            "decision",
            "rows",
            "seconds",
            "review",
            "live",
        )
        if k in row
    }


def failures(row):
    return [i for i, c in enumerate(row["rows"][2:]) if c["finding"]]


def validate_choice(n, case, pick):
    order = pick["order"]
    if pick["number"] != n or sorted(order) != list(range(6)):
        raise ValueError("Invalid case or ordering")
    for name in ("investigator", "reviewer", "reconsider"):
        record = pick[name]
        previous = pick["investigator"]["letters"] if name == "reconsider" else None
        role = "reviewer" if name == "reviewer" else "investigator"
        prompt = make_prompt(case, order, role, previous)
        if record["role"] != role or digest(prompt.encode()) != record["prompt_sha256"]:
            raise ValueError("Prompt changed since selection")
        letters = record["letters"]
        if len(letters) != 2 or len(set(letters)) != 2 or not set(letters) <= set("ABCDEF"):
            raise ValueError("Invalid option letters")
        if record["selected"] != [order[ord(k) - 65] for k in letters]:
            raise ValueError("Selected IDs do not match the model output")


def evaluate(choices):
    output = {}
    for n, case in CASES.items():
        head = read(n, "head")
        pick = choices[n]
        validate_choice(n, case, pick)
        selected = combine(pick)
        for k, pair in selected.items():
            if len(set(pair)) != (6 if k == "all" else 2) or not set(pair) <= set(range(6)):
                raise ValueError("Invalid option IDs")
        item = dict(
            **PINS[str(n)], issue=case["issue"], original=head, choices=pick, selected=selected
        )
        output[n] = item
        if head["decision"] != "VERIFIED_FOR_SCOPE":
            item["exclude"] = "Upstream head failed a required check"
            continue
        weak = read(n, "weak")
        item["weak"] = weak
        if weak["seal"] != head["seal"]:
            raise ValueError("Unequal test seals")
        if weak["reproduction"] != "REPRODUCED" or any(
            r["candidate"] != "PASS" for r in weak["rows"][:2]
        ):
            item["exclude"] = "Synthetic edit did not pass primary and control"
            continue
        if any(
            r["candidate"] not in ("PASS", "FAIL") or r["base"] not in ("PASS", "FAIL")
            for r in weak["rows"]
        ):
            item["exclude"] = "Unstable or invalid observation"
            continue
        bad = failures(weak)
        if not bad:
            item["exclude"] = "No measured defect in variant"
            continue
        item["exposing"] = bad
        item["caught"] = {k: bool(set(vals).intersection(bad)) for k, vals in selected.items()}
    return output


def metrics(data):
    eligible = [v for v in data.values() if "caught" in v]
    if not eligible:
        raise ValueError("No eligible comparisons")
    result = {}
    for mode, (_, calls) in METHODS.items():
        requests = [row["choices"][k] for row in eligible for k in calls]
        result[mode] = dict(
            caught=sum(row["caught"][mode] for row in eligible),
            pairs=len(eligible),
            calls=len(requests),
            tokens=sum(r["input_tokens"] + r["output_tokens"] for r in requests),
            seconds=round(sum(r["seconds"] for r in requests), 2),
        )
    result["random_expected"] = sum(
        sum(bool(set(p) & set(row["exposing"])) for p in combinations(range(6), 2)) / 15
        for row in eligible
    )
    result["wins"] = [
        n
        for n, v in data.items()
        if "caught" in v and v["caught"]["two"] and not v["caught"]["one"]
    ]
    result["losses"] = [
        n
        for n, v in data.items()
        if "caught" in v and v["caught"]["one"] and not v["caught"]["two"]
    ]
    return result


def render(data, stats):
    eligible = stats["one"]["pairs"]
    counts = Counter(v["original"]["decision"] for v in data.values())
    text = [
        "# Public PR pilot results",
        "",
        f"Reprova reproduced the original symptom in **{sum(v['original']['reproduction'] == 'REPRODUCED' for v in data.values())}/{len(data)}** cases. "
        f"**{counts['VERIFIED_FOR_SCOPE']}** heads passed the approved scope. **{counts['CHANGES_REQUIRED']}** required changes.",
        "",
        "These are scoped measurements on pinned revisions. Neither an open PR nor a closed PR establishes correctness. "
        "The [protocol](README.md) describes selection, checks, exclusions and limitations. [Machine-readable evidence](results.json)",
        "",
        "## Real pull requests",
        "",
        "| PR | At capture | Check | Primary before → head | Result |",
        "| --- | --- | --- | --- | --- |",
    ]
    for n, item in data.items():
        p = item["original"]
        primary = p["rows"][0]
        url = f"https://github.com/{item['repo']}/pull/{n}"

        def show(v):
            return json.dumps(v, ensure_ascii=False).replace("|", "&#124;").replace("\x60", "&#96;")

        text.append(
            f"| [{item['repo']} #{n}]({url}) | {item['state']} | {primary['rule']} | "
            f"`{show(primary['before'])}` → `{show(primary['actual'])}` | {p['decision']} |"
        )
    text += [
        "",
        "## Does a second agent catch more shortcuts?",
        "",
        f"{eligible} synthetic partial fixes passed the original example and control. Each method selects from six approved checks. "
        "The last row removes the two-check budget. Times cover local model requests, including load and contention. "
        "They exclude shared test execution and are not end-to-end speed measurements.",
        "",
        "| Selection method | Detected | Model calls | Tokens in + out | Model seconds |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for k, (name, _) in METHODS.items():
        s = stats[k]
        text.append(
            f"| {name} | {s['caught']}/{eligible} | {s['calls']} | {s['tokens']} | {s['seconds']:.1f} |"
        )
    text += [
        "",
        f"Uniformly sampling two distinct checks would catch **{stats['random_expected']:.2f} of {eligible}** in expectation, calculated over all 15 pairs for each bug.",
        "",
        "## Which cases changed?",
        "",
        "IDs below refer to the zero-based options in [cases.py](cases.py). A check mark means a selected example exposed the local edit.",
        "",
        "| PR | Exposing IDs | One | Second pass | Two | Outcome vs one |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for n, item in data.items():
        if "exclude" in item:
            text.append(f"| #{n} | — | — | — | — | {item['exclude']} |")
            continue

        def cell(k, item=item):
            return ", ".join(map(str, item["selected"][k])) + (" ✓" if item["caught"][k] else " ✗")

        change = "Gain" if n in stats["wins"] else "Loss" if n in stats["losses"] else "Tie"
        text.append(
            f"| #{n} | {', '.join(map(str, item['exposing']))} | {cell('one')} | {cell('reconsider')} | {cell('two')} | {change} |"
        )
    return "\n".join(text) + "\n"


def round_data(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    choices = {r["number"]: r for r in rows}
    if (
        len(rows) != len(CASES)
        or set(choices) != set(CASES)
        or len({(r["model"], r["digest"], r["seed"]) for r in rows}) != 1
    ):
        raise ValueError("Expected one complete selection round")
    data = evaluate(choices)
    stats = metrics(data)
    return dict(metrics=stats, cases=data, selection_digest=digest(canonical(rows)))


def author_comparison(result):
    data = result["cases"]
    rows = []
    survivors = []
    for n, case in data.items():
        if "caught" not in case:
            continue
        author = json.loads((ROOT / f"author-{n}.json").read_bytes())
        if author["head"] != case["head"] or author["repeats"] != 3:
            raise ValueError("Author tests for different revision or trial count")
        for mode in ("original", "weak"):
            if (
                case[mode]["patch"] != author[mode]["patch"]
                or case[mode]["backend"] != author["backend"]
                or author[mode]["inventory"] != author["original"]["inventory"]
            ):
                raise ValueError("Author comparison changed patch, runner or test inventory")
        case["author"] = author
        original = author["original"]
        weak = author["weak"]
        if not original["failures"] and not weak["failures"]:
            survivors.append(n)
        rows.append(
            f"| #{n} | {original['total']} | {len(original['failures'])} | {len(weak['failures'])} |"
        )
    lines = [
        "",
        "## What did the authors' tests already catch?",
        "",
        "Each changed test function ran on the submitted production edit and the local weakened version. "
        "Counts include all parameters and describe a single trial. Three trials agreed. These are selected tests from each PR, not full CI.",
        "",
        "| PR | Tests | Head failures | Partial fix failures |",
        "| --- | ---: | ---: | ---: |",
        *rows,
        "",
        "Both versions passed these tests on "
        + (", ".join(f"#{n}" for n in survivors) or "no cases")
        + ".",
    ]
    if survivors:
        lines += [
            "",
            "Additional detections among those survivors only",
            "",
            "| Method | First order | Second order |"
            if "reordered" in result
            else "| Method | First order |",
            "| --- | ---: | ---: |" if "reordered" in result else "| --- | ---: |",
        ]
        rounds = [result, result["reordered"]] if "reordered" in result else [result]
        for key, (name, _) in METHODS.items():
            values = [sum(r["cases"][n]["caught"][key] for n in survivors) for r in rounds]
            lines.append(
                f"| {name} | " + " | ".join(f"{v}/{len(survivors)}" for v in values) + " |"
            )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--choices", type=Path, default=ROOT / "choices.jsonl")
    parser.add_argument("--reorder", type=Path)
    parser.add_argument("--authors", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "report")
    args = parser.parse_args()
    result = round_data(args.choices)
    stats = result["metrics"]
    text = render(result["cases"], stats)
    if args.reorder:
        other = round_data(args.reorder)
        for n, item in other["cases"].items():
            orig = result["cases"][n]
            if (
                orig["choices"]["digest"] != item["choices"]["digest"]
                or orig["choices"]["seed"] == item["choices"]["seed"]
            ):
                raise ValueError("Keep the model fixed and change the presentation seed")
            for key in ("weak", "original", "issue", "repo", "base", "head", "state", "title"):
                item.pop(key, None)
        result["reordered"] = other
        text += "\n## Sensitivity to option order\n\nThe same cases were scored twice. Only the order offered to the model changed.\n\n"
        text += "| Method | First order | Second order |\n| --- | ---: | ---: |\n"
        for k, (name, _) in METHODS.items():
            text += f"| {name} | {stats[k]['caught']}/{stats[k]['pairs']} | {other['metrics'][k]['caught']}/{other['metrics'][k]['pairs']} |\n"
        text += f"\nSecond-order gains over one investigator on PR IDs {other['metrics']['wins'] or 'none'}. Losses on {other['metrics']['losses'] or 'none'}.\n"
    if args.authors:
        text += author_comparison(result)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
    (args.out / "results.md").write_text(text, encoding="utf8")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
