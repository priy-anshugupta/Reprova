"""Advisory comparison with immutable inputs. Never issues a verified verdict."""

from .adapters import ADAPTERS
from .batteries import DOTENV, battery
from .domain import Blocked, Case, canonical, compile_checks, digest, safe
from .reach import validate_hits
from .runner import trial
from .trees import git, hashes, read_files


def inventory(repo, revision, folder="."):
    raw = git(repo, "ls-tree", "-rz", "--name-only", revision, "--", folder)
    paths = [name.decode() for name in raw.split(b"\0") if name.endswith(b".py")]
    if len(paths) > 5000:
        raise Blocked("Narrow this project with reprova init (over 5000 Python files).")
    return paths


def production_path(path):
    return not ADAPTERS["python"].is_test(path) and not any(
        p in {"test", "tests", "__tests__", "conftest.py"} for p in path.lower().split("/")
    )


def package_tree(repo, revision, folder):
    names = [p for p in inventory(repo, revision, folder) if production_path(p)]
    if not names:
        raise Blocked("Python package missing at this revision.")
    files = read_files(repo, revision, names)
    if folder == "src/dotenv":
        files["rv_stream.py"] = DOTENV
    return files


def execute(files, checks, root, backend, *, targets=None):
    case = Case(
        id="automatic",
        issue="Check selected Python behaviors on pinned revisions",
        files=sorted(files),
        source=sorted(files),
        import_root=root,
        checks=checks,
        timeout=100,
    )
    body, nodes = compile_checks(case)
    if case.adapter.generated in files or "worker.py" in files or "request.json" in files:
        raise Blocked("Reserved name in automatic snapshot.")
    results = trial(case, {**files, case.adapter.generated: body}, nodes, backend, targets=targets)
    evidence = {}
    for c in checks:
        row = results[c.id]
        status = row["status"]
        item = {"status": status}
        if targets is not None:
            phase = next((p for p in row["phases"] if p["phase"] == "call"), None)
            item["hits"] = validate_hits(phase.get("hits"), targets) if phase else {}
        if status == "FAIL":
            item["actual"] = row["phases"][1]["actual"]
        elif status != "PASS":
            item["error"] = next(
                (p["exception"] for p in row["phases"] if p.get("exception")), "InvalidReport"
            )
        evidence[c.id] = item
    return dict(tree=digest(canonical(hashes(files))), test=digest(body), checks=evidence)


def paired(base, head, checks):
    if base["test"] != head["test"]:
        raise Blocked("The two revisions used different probes")
    rows = []
    for c in checks:
        a, b = base["checks"][c.id], head["checks"][c.id]
        pair = (a["status"], b["status"])
        row = dict(id=c.id, base=pair[0], head=pair[1])
        if "hits" in a and "hits" in b:
            row["hits"] = {"base": a["hits"], "head": b["hits"]}
        if set(pair) - {"PASS", "FAIL"}:
            row.update(finding="INCONCLUSIVE", errors=[a.get("error"), b.get("error")])
        else:
            old, new = a.get("actual", c.expected), b.get("actual", c.expected)
            finding = {
                ("PASS", "PASS"): "STABLE",
                ("FAIL", "FAIL"): "PERSISTENT_MISMATCH",
                ("PASS", "FAIL"): "NEW_MISMATCH",
                ("FAIL", "PASS"): "NOW_MATCHES",
            }[pair]
            if c.id.startswith("observe_"):
                finding = "BEHAVIOR_CHANGED" if canonical(old) != canonical(new) else "STABLE"
                row.update(base="OBSERVED", head="OBSERVED")
            row["finding"] = finding
            if finding != "STABLE":
                row.update(before=old, after=new)
        rows.append(row)
    return rows


def profile(package):
    safe(package)
    probes = battery(package)
    if not probes:
        raise ValueError("Unknown profile")
    return probes, "src" if package.startswith("src/") else "."
