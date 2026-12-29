"""Build a portable offline comparison from already verified bundles."""

import json
from pathlib import Path

from jinja2 import Environment, StrictUndefined

from . import engine


def collect(ids):
    groups = {}
    if not 1 <= len(ids) <= 100 or len(ids) != len(set(ids)):
        raise ValueError("Choose 1 to 100 distinct evidence IDs")
    for run_id in ids:
        root = engine.stored(run_id)
        result = json.loads((root / "result.json").read_bytes())
        if result["run_id"] != run_id:
            raise ValueError("Unexpected evidence identity")
        group = groups.setdefault(
            result["seal"],
            dict(
                case=result["case"],
                issue=result["issue"],
                seal=result["seal"],
                runs=[],
                checks=len(result["rows"]),
            ),
        )
        group["runs"].append(result)
    return list(groups.values())


def render(ids, title, description=""):
    from .evidence import differences

    groups = collect(ids)
    for group in groups:
        group["differences"] = differences(group["runs"])
        group["review_count"] = sum(bool(r["patch"]) for r in group["runs"])
    records = [r for g in groups for r in g["runs"]]
    accepted = sum(r["decision"] == "VERIFIED_FOR_SCOPE" for r in records)
    rejected = sum(r["decision"] == "CHANGES_REQUIRED" for r in records)
    tpl = Path(__file__).with_name("gallery.html").read_text(encoding="utf8")
    return (
        Environment(autoescape=True, undefined=StrictUndefined)
        .from_string(tpl)
        .render(
            groups=groups,
            title=title,
            description=description,
            total=len(records),
            accepted=accepted,
            rejected=rejected,
            other=len(records) - accepted - rejected,
            trials=sum(r["attempts"] * (2 if r["patch"] else 1) for r in records),
        )
    )
