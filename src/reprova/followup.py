"""A second comparison never replaces the original blind result."""

import ast
import json

from . import engine
from .domain import Blocked, Case, Check, digest
from .impact import plan
from .properties import Domain, enumerate_case
from .trees import hashes, snapshot


def select(case, files, ranking):
    if case.language != "python":
        raise Blocked("Choose native tests explicitly from the impact plan using file::testName")
    seen = {c.node for c in case.checks if c.node}
    chosen = []
    paths = [x["path"] for x in ranking["tests"]]
    if not paths or ranking["warnings"] or ranking["unlinked"]:
        paths.extend(ranking["unlinked"])
    for path in paths:
        for fn in ast.parse(files[path]).body:
            if (
                not isinstance(fn, ast.FunctionDef)
                or not fn.name.startswith("test_")
                or fn.decorator_list
            ):
                continue
            node = path + "::" + fn.name
            if node in seen:
                continue
            seen.add(node)
            chosen.append(
                Check(
                    id="related_" + digest(node.encode())[:12],
                    role="preserve",
                    node=node,
                    rule="Existing check must continue passing: " + node[:400],
                    failure="assert",
                )
            )
            if len(chosen) >= min(20, 200 - len(case.checks)):
                return chosen
    return chosen


def followup(run_id, repo, patch, domain=None, strategy="builtin", fallback=False, local=False):
    folder = engine.stored(run_id)
    result = json.loads((folder / "result.json").read_bytes())
    seal = json.loads((folder / "seal.json").read_bytes())
    case = Case.model_validate(seal["case"])
    files = snapshot(case, repo)
    if digest(patch) != result["patch"] or hashes(files) != seal["source"]:
        raise Blocked("Use the exact reviewed patch and source")
    if engine.prepare(case, files, local)[0]["backend"] != seal["backend"]:
        raise Blocked("Use the original review environment")
    if domain:
        case = enumerate_case(case, Domain.model_validate_json(domain.read_bytes()))
        if case.proposal:
            raise Blocked("Review the expanded model proposal through matrix before running")
        label = "Declared property follow-up"
    else:
        ranking = plan(run_id, repo, patch, strategy, fallback)
        checks = select(case, files, ranking)
        obj = case.model_dump(exclude_unset=True)
        obj["checks"].extend(c.model_dump(exclude_unset=True) for c in checks)
        case = Case.model_validate(obj)
        label = "Existing test follow-up / " + ranking["strategy"]
    if len(case.checks) == len(seal["case"]["checks"]):
        raise Blocked("No new checks available in this inventory")
    return engine.run(case, files, local=local, patch=patch, label=label, followup_of=run_id)
