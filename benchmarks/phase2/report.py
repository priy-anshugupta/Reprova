"""Verify the local evidence bundles and produce a standalone review."""

import json
from pathlib import Path

from challenges import EDITS, pair
from jinja2 import Environment, StrictUndefined
from replay import CASES, LOCK, REPOS, ROOT

from reprova import engine
from reprova.domain import canonical, digest
from reprova.runner import summarize
from reprova.trees import hashes

DEST = Path("docs/examples/phase2")


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def review(key, tag, meta):
    expected = json.loads((ROOT / key / (tag + ".json")).read_bytes())
    folder = engine.stored(expected["run_id"])

    def read(name):
        return json.loads((folder / name).read_bytes())

    result = read("result.json")
    seal = read("seal.json")
    runs = read("runs.json")
    require(result == expected and result["seal"] == digest(canonical(seal)), key + " bundle")
    require(
        result["backend"] == seal["backend"] and result["backend"]["kind"] == "docker",
        key + " runner",
    )
    require(
        result["reproduction"] == "REPRODUCED"
        and result["case"] == key + ("" if tag == "run" else "-pair"),
        key + " identity",
    )
    if tag != "challenge":
        require(
            result["patch"] == meta["patch"] and result["decision"] == "VERIFIED_FOR_SCOPE",
            key + " fix",
        )
    else:
        require(
            result["patch"] != meta["patch"] and result["decision"] == "CHANGES_REQUIRED",
            key + " challenge",
        )
        require(
            {r["finding"] for r in result["rows"] if r["finding"]} == {"PARTIAL_FIX", "REGRESSION"},
            key + " findings",
        )
    base = {"primary": "FAIL", "adjacent": "FAIL", "control": "PASS"}
    if tag != "run":
        base["preserve"] = "PASS"
    after = {k: "PASS" for k in base}
    if tag == "challenge":
        after.update(adjacent="FAIL", preserve="FAIL")
    for side, states in (("base", base), ("candidate", after)):
        require(len(runs[side]) == 3 and summarize(runs[side]) == states, key + " " + side)
        require({row["id"]: row[side] for row in result["rows"]} == states, key + " rows")
    require(seal["case"]["source"] == meta["paths"], key + " paths")
    files = dict(seal["source"])
    original = dict(meta["files"])
    if tag != "run":
        test = seal["case"]["checks"][0]["node"].split("::")[0]
        if tag == "challenge":
            current, inputs, _, delta = pair(key)
            require(
                hashes(inputs) == files and digest(delta) == result["patch"],
                key + " challenge bytes",
            )
            require(
                seal["case"]["checks"] == current.model_dump(exclude_unset=True)["checks"],
                key + " rules",
            )
        del files[test], original[test]
    require(files == original, key + " source")
    return result


def main():
    entries = json.loads(LOCK.read_bytes())
    require(set(CASES) == set(entries) and len(entries) == 25, "Expected 25 cases")
    require(len({(m["repo"], m["issue"]) for m in entries.values()}) == 25, "Duplicate issue")
    items = []
    for lang, repo in sorted(REPOS.items()):
        keys = [k for k in entries if k.startswith(lang + "-")]
        require(len(keys) == 5, lang)
        for key in keys:
            meta = entries[key]
            require(meta["repo"] == repo and meta["issue"] == CASES[key][1], key)
            item = dict(
                key=key,
                language=lang,
                repo=repo,
                number=meta["issue"],
                rule=CASES[key][3],
                base=meta["base"],
                fix=meta["fix"],
                paths=meta["paths"],
                run=review(key, "run", meta),
            )
            if key in EDITS:
                item.update(
                    expanded=review(key, "expanded", meta), challenge=review(key, "challenge", meta)
                )
                require(item["expanded"]["seal"] == item["challenge"]["seal"], key + " paired seal")
            items.append(item)
    count = sum("challenge" in i for i in items)
    require(count == 5, "Missing paired comparison")
    DEST.mkdir(parents=True, exist_ok=True)
    (DEST / "results.json").write_text(json.dumps(items, indent=2) + "\n", encoding="utf8")
    tpl = Path(__file__).with_name("review.html").read_text(encoding="utf8")
    html = (
        Environment(autoescape=True, undefined=StrictUndefined)
        .from_string(tpl)
        .render(items=items, languages=sorted(REPOS), count=count)
    )
    (DEST / "index.html").write_text(html, encoding="utf8")
    print(
        len(items),
        "issues,",
        count,
        "challenge pairs,",
        6 * (len(items) + 2 * count),
        "recorded trials",
    )


if __name__ == "__main__":
    main()
