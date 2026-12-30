"""Console entry points. All execution uses the same frozen test protocol."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

try:
    from typer._click.exceptions import UsageError
except ImportError:  # Typer versions using standalone Click
    from click.exceptions import UsageError

from . import engine
from .bootstrap import auto_setup
from .demo import fixture
from .domain import Blocked, Case, canonical, digest, safe
from .runner import runtime
from .trees import read_patch, revision_diff, snapshot

app = typer.Typer(
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help="Verify reviewed cases with the same frozen tests. Automatic discovery is advisory. "
    "AI tools, the local API, MCP and GitHub check submission are previews.",
)
console = Console(highlight=False, markup=False)
Local = Annotated[
    bool,
    typer.Option(
        "--trusted-local",
        help="Run reviewed code on this host without isolation. Default is Docker.",
    ),
]
Json = Annotated[bool, typer.Option("--json", help="Write a single machine-readable JSON object.")]
CasePath = Annotated[Path, typer.Option("--case", exists=True, dir_okay=False)]
OptionalCasePath = Annotated[Path | None, typer.Option("--case", exists=True, dir_okay=False)]
Repo = Annotated[Path, typer.Option("--repo", exists=True, file_okay=False)]


def _version(value: bool):
    if value:
        from importlib.metadata import version

        typer.echo(f"reprova-cli {version('reprova-cli')}")
        raise typer.Exit()


@app.callback()
def options(
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_version, is_eager=True, help="Print the installed version."
        ),
    ] = False,
):
    pass


def show(result, as_json, exit_status=True):
    report = engine.home() / result["run_id"] / "report.html"
    if as_json:
        print(json.dumps({**result, "report": str(report)}))
    else:
        first = next((row for row in result["rows"] if row["finding"]), None)
        if first:
            console.print(first["finding"], first["id"], first["rule"], style="bold yellow")
            console.print("Input", json.dumps(first["input"]))
            for name, key in (
                ("Original", "before"),
                ("Proposed", "actual"),
                ("Expected", "expected"),
            ):
                console.print(name, json.dumps(first[key]))
        if result.get("next_action"):
            console.print(result["next_action"])
        if result.get("suggested_command"):
            console.print(result["suggested_command"], soft_wrap=True)
        if scope := result.get("review"):
            console.print("Scoped production comparison only", style="bold")
            if scope.get("target_case"):
                console.print("Contract", result["origin"])
            for item in scope["paths"]:
                console.print(item["role"], item["path"])
            for row in scope.get("author", []):
                console.print("Separate author test", row["node"], row["outcome"])
            if "author_error" in scope:
                console.print("Author tests inconclusive", scope["author_error"])
        table = Table(
            title=f"Reprova  /  {result['case']}  /  {result['run_id']}", title_justify="left"
        )
        for name in ("Rule", "Original", "Proposed", "Finding"):
            table.add_column(name)
        for row in result["rows"]:
            table.add_row(row["id"], row["base"], row["candidate"] or "-", row["finding"] or "-")
        console.print(table)
        console.print(
            result["decision"], style="bold green" if result["exit_code"] == 0 else "bold yellow"
        )
        for note in result.get("limitations", []):
            console.print(note, style="yellow")
        for row in result["rows"]:
            if row["finding"] and row is not first:
                console.print(
                    f"{row['rule']} · expected {row['expected']!r}, got {row['actual']!r}"
                )
        console.print(f"{result['backend']['kind']} · three runs per revision")
        print(report)
    if exit_status and result["exit_code"]:
        raise typer.Exit(result["exit_code"])


def resolve(path, repo):
    case = Case.load(path)
    return case, snapshot(case, repo or path.parent / case.repo_path)


@app.command()
def setup(language: str = "python", rebuild: bool = False):
    """Build a missing Linux runner from the bundled files. Use --rebuild to refresh."""
    from .bootstrap import ensure

    print(json.dumps(ensure(language, rebuild=rebuild), indent=2))


@app.command("init")
def init_project(
    repo: Repo = Path("."),
    file: str | None = None,
    function: str | None = None,
    include: list[str] | None = None,
    auto: bool = False,
):
    """Create reprova.json interactively for a Python function without running the code."""
    from .onboarding import initialize

    initialize(repo, file, function, include or [], auto=auto)


@app.command()
def workflow(repo: Repo = Path(".")):
    """Write a read-only GitHub Actions review workflow without overwriting a file."""
    from .onboarding import install_workflow

    install_workflow(repo)


@app.command()
def report(run_id: Annotated[str | None, typer.Argument()] = None):
    """Validate the evidence bundle and print its HTML path. Defaults to the latest run."""
    if not run_id:
        rows = engine.history()
        if not rows:
            raise ValueError("No saved runs. Try reprova demo --change correct.")
        run_id = rows[0]["id"]
    print(engine.stored(run_id) / "report.html")


@app.command()
def prepare(case: CasePath, build: bool = False, out: Path | None = None):
    """Preview an offline dependency profile. --build downloads dependencies in Docker."""
    from .dependencies import prepare as prepare_dependencies

    c, files = resolve(case, None)
    if out and (not build or out.suffix != ".json" or out.exists()):
        raise ValueError("Use --build with a new JSON output path")
    spec = prepare_dependencies(c, files, build)
    if out:
        c.image = spec["image"]
        c.repo_path = Path(
            os.path.relpath((case.parent / c.repo_path).resolve(), out.resolve().parent)
        ).as_posix()
        with out.open("x", encoding="utf8") as stream:
            stream.write(c.model_dump_json(exclude_unset=True, indent=2))
        spec["case"] = str(out)
    print(json.dumps(spec, indent=2))


@app.command()
def doctor(trusted_local: Local = False, as_json: Json = False, case: OptionalCasePath = None):
    """Check a case's runner and Git without executing repository code."""
    c = Case.load(case) if case else fixture("coupons")[0]
    config = runtime(c, trusted_local)
    if case and c.language != "python":
        from .dependencies import check_profile

        check_profile(c, snapshot(c, case.parent / c.repo_path), config)
    if not shutil.which("git"):
        raise Blocked("Git required for patch comparisons")
    obj = dict(git=shutil.which("git"), runtime=config, store=str(engine.home()))
    print(json.dumps(obj, indent=None if as_json else 2))


@app.command()
def demo(
    example: Annotated[str, typer.Argument()] = "coupons",
    change: str | None = None,
    out: Path | None = None,
    trusted_local: Local = False,
    as_json: Json = False,
):
    """Run the coupon or defaults example. A rejected change exits 1."""
    c, f, variants = fixture(example)
    change = change or ("first-only" if example == "coupons" else "reset")
    if change not in variants:
        raise ValueError("Choose " + ", ".join(variants))
    if out:
        out.mkdir(parents=True, exist_ok=False)
        for name, data in f.items():
            (out / name).write_bytes(data)
        for name, raw in variants.items():
            (out / (name + ".diff")).write_bytes(raw)
        (out / "case.json").write_text(
            c.model_dump_json(indent=2, exclude_unset=True), encoding="utf8"
        )
        (out / "issue.md").write_text(c.issue, encoding="utf8")
    auto_setup(c, trusted_local)
    show(engine.run(c, f, local=trusted_local, patch=variants[change], label=change), as_json)


@app.command()
def reproduce(
    case: OptionalCasePath = None,
    repo: Repo | None = None,
    trusted_local: Local = False,
    as_json: Json = False,
):
    """Confirm a reported symptom on the approved base in three fresh runs."""
    from .onboarding import case_path

    c, f = resolve(case or case_path(repo or Path(".")), repo)
    if c.preservation:
        raise ValueError("Reproduction needs a primary symptom")
    auto_setup(c, trusted_local)
    show(engine.run(c, f, local=trusted_local), as_json)


@app.command()
def requirements(
    issue: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    model: Annotated[
        str | None,
        typer.Option(help="Ask an installed local Ollama model to interpret the report."),
    ] = None,
    rule: Annotated[
        str | None, typer.Option(help="Preview a specific rule and its expected outputs.")
    ] = None,
    deep: Annotated[bool, typer.Option(help="Preview up to 40 requirement examples.")] = False,
    as_json: Json = False,
):
    """Propose a requirement from one report. Review examples before using verify --rule."""
    from .reports import load_report
    from .requirements import propose as interpret

    text, _ = load_report(issue, None, None, None)
    proposal = interpret(text, model, rule, deep=deep)
    if as_json:
        print(json.dumps(proposal))
    elif proposal["rule"]:
        console.print("Review proposed rule", proposal["rule"], "for", proposal["function"])
        for case in proposal["cases"]:
            console.print(case["origin"], ascii(case["input"]), "→", ascii(case["expected"]))
        console.print(
            "If these outputs are intended, pass --rule",
            proposal["rule"],
            "with the same --issue and --deep to verify."
            if deep
            else "with the same --issue to verify.",
        )
    else:
        console.print(proposal["question"])
    if not proposal["rule"]:
        raise typer.Exit(3)


@app.command()
def verify(
    patch: Annotated[Path | None, typer.Option(exists=True, dir_okay=False)] = None,
    head: Annotated[str | None, typer.Option(help="Full local candidate commit SHA.")] = None,
    pr: Annotated[
        str | None, typer.Option(help="Open public PR number, owner/repo#number or URL.")
    ] = None,
    base: Annotated[
        str | None, typer.Option(help="Automatic comparison target for local commits.")
    ] = None,
    rule: Annotated[
        str | None,
        typer.Option(
            help="Reviewed rule such as clamp_min:0 or examples. Packaging also supports abi_compatibility and copy_preserves_state."
        ),
    ] = None,
    deep: Annotated[
        bool, typer.Option(help="Expand an approved rule to up to 40 examples.")
    ] = False,
    image: Annotated[
        str | None,
        typer.Option(
            "--dependency-image",
            help="Full local sha256 ID of a reviewed Python runner containing project dependencies.",
        ),
    ] = None,
    discovery: Annotated[
        bool,
        typer.Option(
            "--discovery/--no-discovery",
            help="Trace changed definitions back to public Python calls automatically.",
        ),
    ] = True,
    guide: Annotated[
        bool, typer.Option(help="Try up to eight more inputs when changed lines remain uncovered.")
    ] = False,
    library: Annotated[
        str | None, typer.Option(help="Use a built-in Python library profile, e.g. src/click.")
    ] = None,
    shortlist: Annotated[
        bool, typer.Option(help="Screen just two probes (advisory only).")
    ] = False,
    model: Annotated[
        str | None, typer.Option(help="Local Ollama selector for --shortlist.")
    ] = None,
    author_examples: Annotated[
        bool, typer.Option(help="Separately compare supported examples from changed tests.")
    ] = False,
    issue: Annotated[
        Path | None,
        typer.Option(
            exists=True, dir_okay=False, help="Original issue report for independent probes."
        ),
    ] = None,
    case: OptionalCasePath = None,
    run_id: Annotated[str | None, typer.Argument()] = None,
    repo: Repo | None = None,
    preservation_only: bool = False,
    trusted_local: Local = False,
    as_json: Json = False,
):
    """Verify a PR, compare commits, or check tracked edits against HEAD."""
    from . import review as mixed
    from .onboarding import case_path

    if base and (pr or case or patch or run_id):
        raise ValueError("Use --base with an optional --head only.")
    if model and not shortlist:
        raise ValueError("Use --model with --shortlist. Default screening runs every check.")
    if (base or pr) and not (case or run_id or patch):
        from .automatic import verify as automatic_verify

        if trusted_local or preservation_only:
            raise Blocked(
                "Automatic checks require Docker. Use an explicit case for preservation-only."
            )
        result = automatic_verify(
            repo or Path("."),
            pr,
            base,
            head,
            model,
            shortlist,
            author_examples,
            issue,
            rule=rule,
            guide=guide,
            library=library,
            deep=deep,
            discovery=discovery,
            image=image,
        )
        if result.get("mode") != "advisory":
            show(result, as_json)
            return
        if as_json:
            print(
                json.dumps(
                    dict(
                        result,
                        schema="reprova.advisory.v1",
                        reason_code=result.get("decision"),
                        next_action=result.get("next_step"),
                    )
                )
            )
        else:
            console.print(f"Advisory screen · {len(result['rows'])} checks · {result['profile']}")
            console.print(f"{result['base'][:12]} → {result['head'][:12]}")
            discovered = result["discovery"]
            if discovered["enabled"]:
                console.print(
                    f"Discovered calls · {discovered['reached']} of {discovered['added']} reached changed lines"
                    f" · {discovered['new_head_lines']} additional candidate lines"
                )
                if discovered["invalid"]:
                    console.print(
                        f"{discovered['invalid']} inconclusive discovery calls excluded from coverage. See --json."
                    )
            if guide:
                console.print("Guided probes added", result["feedback"]["added"])
            if rule:
                console.print("Approved rule", rule, result["requirement"]["state"])
            if result.get("issue"):
                n = sum(r["origin"] == "issue" for r in result["rows"])
                console.print(f"{n} issue probes · {result['issue']['source']}")
            for side, counts in result["coverage"].items():
                console.print(
                    f"{side} · {counts['hit']} of {counts['changed']} changed lines executed"
                )
            if (result.get("selection") or {}).get("fallback"):
                console.print("Local model unavailable. Used the rule-based pair.")
            if result.get("next_step"):
                console.print(result["decision"], result["next_step"])
            misses = set((result.get("requirement") or {}).get("counterexamples", []))
            for row in sorted(result["rows"], key=lambda r: r["id"] not in misses):
                # Preserve asymmetric errors for review. A return value on the base
                # followed by a candidate exception can matter to a caller.
                if (
                    row["origin"] == "discovery"
                    and row["finding"] == "INCONCLUSIVE"
                    and row["errors"][0] == row["errors"][1]
                ):
                    continue
                if row["finding"] != "STABLE":
                    if row["id"] in misses:
                        console.print("Counterexample", row["id"])
                    if "route" in row:
                        console.print("  Inferred path", " → ".join(row["route"]["chain"]))
                    if "constructor" in row:
                        console.print("  Construct with", repr(row["constructor"]))
                    console.print(
                        row["finding"], row["call"], repr(row["args"]), repr(row["kwargs"])
                    )
                    if "after" in row:
                        console.print("  before", repr(row["before"]), "after", repr(row["after"]))
                    if "expected" in row:
                        console.print("  expected", repr(row["expected"]))
                    if "errors" in row:
                        console.print("  errors", row["errors"])
                    if row["covered"]:
                        console.print("  changed lines", row["hits"])
                    else:
                        console.print("  No confirmed changed-line hit")
            if result["excluded_paths"]:
                console.print(
                    f"{len(result['excluded_paths'])} changed paths outside the snapshot. See --json."
                )
            console.print(result["limitation"])
            if author_examples:
                evidence = result.get("author_examples", [])
                console.print("Separate author examples", len(evidence), "· excluded from verdict")
                for item in evidence:
                    console.print(item["source"], item["base"], "→", item["head"])
                if "author_error" in result:
                    console.print("Author examples inconclusive", result["author_error"])
        raise typer.Exit(result["exit_code"])
    if (
        shortlist
        or author_examples
        or issue
        or rule
        or guide
        or library
        or deep
        or not discovery
        or image is not None
    ):
        raise ValueError("Use advisory options with automatic --pr or --base.")
    if not case and not run_id:
        case = case_path(repo or Path("."))
        if not (patch or head or pr or preservation_only or trusted_local):
            from .workspace import verify_edits

            show(verify_edits(case, repo), as_json)
            return
    if bool(case) == bool(run_id):
        raise ValueError("Choose either --case or a sealed run ID")
    if bool(patch) == bool(head) or (pr and not head):
        raise ValueError("Choose --patch or --head. A PR also requires --head.")
    if head and trusted_local:
        raise Blocked("Commit and PR reviews require Docker")
    if run_id:
        root = engine.stored(run_id)
        c = Case.model_validate(json.loads((root / "seal.json").read_bytes())["case"])
        if not repo:
            raise ValueError("--repo required for a stored run")
    else:
        c, f = resolve(case, repo)
    if preservation_only != c.preservation:
        raise ValueError("Use --preservation-only exactly when the case has no primary")
    project = repo or case.parent / c.repo_path
    finish = None
    if pr:
        pr = mixed.pr_name(project, pr)
        if c.base_sha == "snapshot":
            raise ValueError("Use review --pr for an unpinned case.")
        _, target, change = mixed.pin(c, project, None, head, pr)

        def finish():
            mixed.freshness(pr, target, change)

    auto_setup(c, trusted_local)

    def read_change():
        if patch:
            return read_patch(patch)
        return revision_diff(c, project, head)

    label = patch.name if patch else f"{pr or 'commit'} @ {head}"
    if run_id:
        result = engine.rerun(
            root, repo, read_change, trusted_local, compare=True, label=label, review=finish
        )
    else:
        result = engine.run(
            c, f, local=trusted_local, patch=read_change, label=label, review=finish
        )
    show(result, as_json)


@app.command()
def history(name: str | None = None, as_json: Json = False):
    """List up to 100 saved runs. Filter by case ID with --name."""
    rows = engine.history(name)
    if as_json:
        print(json.dumps(dict(runs=rows)))
    else:
        for row in rows:
            console.print(row["id"], row["created"][:19], row["name"], row["decision"])


@app.command("inspect")
def inspect_run(run_id: str, as_json: Json = False):
    """Check bundle integrity and show a saved decision."""
    show(json.loads((engine.stored(run_id) / "result.json").read_bytes()), as_json, False)


@app.command()
def purge(run_id: str, confirm: bool = False):
    """Preview removal of one verified run. Pass --confirm to remove its local files."""
    print(json.dumps(engine.purge(run_id, confirm), indent=2))


@app.command()
def export(run_id: str, out: Annotated[Path, typer.Option()], as_json: Json = False):
    """Copy evidence to a new directory. Review case inputs before sharing."""
    root = engine.stored(run_id)
    if out.resolve().is_relative_to(root):
        raise ValueError("Export outside the original directory")
    shutil.copytree(root, out)
    engine.verify_manifest(out, digest((root / "manifest.json").read_bytes()))
    print(
        json.dumps(
            dict(path=str(out.resolve()), manifest=digest((out / "manifest.json").read_bytes())),
            indent=None if as_json else 2,
        )
    )


@app.command()
def replay(
    bundle: Path,
    repo: Repo,
    patch: Path | None = None,
    manifest: str | None = None,
    trusted_local: Local = False,
    as_json: Json = False,
):
    """Rerun an exported case and compare evidence. Matching rejection exits 0."""
    engine.verify_manifest(bundle, manifest)
    result = engine.rerun(bundle, repo, read_patch(patch) if patch else None, trusted_local)
    if as_json:
        print(
            json.dumps(
                dict(
                    schema="reprova.replay.v1",
                    mode="replay",
                    exit_code=0,
                    reason_code="MATCHED",
                    replayed=True,
                    result=result,
                )
            )
        )
    else:
        show(result, False, False)
        console.print("Replay matched", style="green")


@app.command()
def search(
    case: CasePath, strategy: str = "lexical", fallback: bool = False, adaptive: bool = False
):
    """Inspect a bounded context packet. CodeAtlas is opt-in."""
    from .draft import context

    c, f = resolve(case, None)
    print(json.dumps(context(f, c.issue, strategy, fallback, adaptive), indent=2))


@app.command()
def draft(
    repo: Repo,
    issue: Annotated[Path, typer.Option(exists=True)],
    file: Annotated[list[str], typer.Option()],
    model: Annotated[str, typer.Option()],
    out: Annotated[Path, typer.Option()],
    strategy: str = "lexical",
    fallback: bool = False,
    adaptive: bool = False,
    answer: Path | None = None,
    image: str | None = None,
    language: str = "python",
    framework: str | None = None,
):
    """Ask local Ollama for a reviewable case. Probe imports for Python only."""
    from .adapters import ADAPTERS
    from .draft import propose
    from .intake import clarify, probe, question

    adapter = ADAPTERS.get(language)
    if adapter is None or (framework is not None and framework not in adapter.frameworks):
        raise ValueError("Unsupported language/framework combination")
    image = image or f"reprova-{adapter.image}:local"
    if out.suffix != ".json" or out.exists() or out.with_suffix(".context.json").exists():
        raise ValueError("Choose a new .json output path")
    root = repo.resolve()
    files = {}
    for name in file:
        p = root / safe(name)
        if (
            not name.endswith(adapter.extensions)
            or p.resolve() != p
            or not p.is_file()
            or p.stat().st_size > 500000
        ):
            raise ValueError(f"Select regular {language} sources under 500 KB")
        files[name] = p.read_bytes()
    text, version = clarify(issue.read_text(encoding="utf8"), files, out, answer)
    backend = probe(files, image) if language == "python" else None
    try:
        proposal, receipt = propose(
            files, text, model, strategy, fallback, adaptive, language, framework
        )
    except Blocked as exc:
        if str(exc).startswith("NEEDS_INFO:"):
            question(out, version, str(exc).split(":", 1)[1].strip())
        raise
    proposal.image = image
    if language != "python":
        backend = runtime(proposal, False)
    receipt.update(
        report_revision=version, clarified_digest=digest(text.encode()), preflight=backend
    )
    proposal.repo_path = os.path.relpath(root, out.resolve().parent)
    proposal.proposal = digest(canonical(receipt["source"]))
    proposal.approved = False
    out.with_suffix(".context.json").write_bytes(canonical(receipt))
    out.write_text(proposal.model_dump_json(indent=2, exclude_unset=True), encoding="utf8")
    console.print(
        f"Draft saved to {out}. Review calls, inputs and expectations, then set approved to true."
    )


@app.command("import-issue")
def import_issue(repository: str, number: int, out: Annotated[Path, typer.Option()]):
    """Save a public GitHub issue locally without downloading or executing code."""
    import re

    import httpx

    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository) or number < 1 or ".." in repository:
        raise ValueError("Expected owner/repository and positive issue number")
    response = httpx.get(f"https://api.github.com/repos/{repository}/issues/{number}", timeout=20)
    data = response.raise_for_status().json()
    if "pull_request" in data:
        raise ValueError("This is a pull request. Use an issue number.")
    text = (
        f"# {data['title']}\n\n{data['html_url']} · {data['updated_at']}\n\n{data['body'] or ''}\n"
    )
    with out.open("x", encoding="utf8") as stream:
        stream.write(text)
    print(f"Saved {out}. Review for solution hints before drafting.")


@app.command()
def expand(
    case: CasePath,
    seed: Annotated[str, typer.Option()],
    policy: Annotated[str, typer.Option()],
    out: Annotated[Path, typer.Option()],
):
    """Generate additional checks under a declared repeat or permute invariant."""
    from .analysis import expand as extend

    if out.suffix != ".json" or out.resolve().parent != case.resolve().parent:
        raise ValueError("Save a new JSON case beside the original")
    revised = extend(Case.load(case), seed, policy)
    with out.open("x", encoding="utf8") as stream:
        stream.write(revised.model_dump_json(indent=2, exclude_unset=True))
    print(f"Review {len(revised.checks)} checks in {out}")


@app.command()
def followup(
    run_id: str,
    repo: Repo,
    patch: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    domain: Path | None = None,
    strategy: str = "builtin",
    fallback: bool = False,
    trusted_local: Local = False,
    as_json: Json = False,
):
    """Reseal and run related existing tests or a declared property on both trees."""
    from .followup import followup as compare_more

    show(
        compare_more(run_id, repo, read_patch(patch), domain, strategy, fallback, trusted_local),
        as_json,
    )


@app.command()
def impact(
    run_id: str,
    repo: Repo,
    patch: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    strategy: str = "builtin",
    fallback: bool = False,
):
    """Rank nearby test files after a verification. This never changes a verdict."""
    from .impact import plan

    print(json.dumps(plan(run_id, repo, read_patch(patch), strategy, fallback), indent=2))


@app.command()
def matrix(
    case: CasePath,
    domain: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option()],
):
    """Enumerate a finite list property using an approved table of expected results."""
    from .properties import Domain, enumerate_case

    if out.suffix != ".json" or out.resolve().parent != case.resolve().parent:
        raise ValueError("Save a new JSON case beside the original")
    result = enumerate_case(Case.load(case), Domain.model_validate_json(domain.read_bytes()))
    body = result.model_dump_json(indent=2, exclude_unset=True)
    if len(body.encode()) > 512000:
        raise ValueError("Expanded case exceeds the file budget")
    with out.open("x", encoding="utf8") as stream:
        stream.write(body)
    print(f"Review {len(result.checks)} checks in {out}")


@app.command()
def strength(
    case: CasePath,
    patch: Path | None = None,
    limit: Annotated[int, typer.Option(min=1, max=20)] = 10,
    trusted_local: Local = False,
    equivalent: Path | None = None,
    domain: Path | None = None,
):
    """Screen single arithmetic or comparison mutations on a passing revision."""
    from .analysis import strength as screen
    from .properties import Domain

    c, f = resolve(case, None)
    print(
        json.dumps(
            screen(
                c,
                f,
                read_patch(patch) if patch else None,
                trusted_local,
                limit,
                json.loads(equivalent.read_bytes()) if equivalent else None,
                Domain.model_validate_json(domain.read_bytes()) if domain else None,
            ),
            indent=2,
        )
    )


@app.command()
def study(manifest: Annotated[Path, typer.Option(exists=True, dir_okay=False)]):
    """Score a paired assignment log against stored Docker evidence."""
    from .study import study as analyze

    print(json.dumps(analyze(manifest), indent=2))


@app.command()
def evaluate(
    manifest: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    trusted_local: Local = False,
):
    """Review labeled local patches from a JSONL manifest. Include abstentions."""
    from .analysis import evaluate as measure

    print(json.dumps(measure(manifest, trusted_local), indent=2))


@app.command()
def publish(
    run_id: str,
    pr: Annotated[str, typer.Option()],
    case: Annotated[str, typer.Option()],
    target: Annotated[str, typer.Option()],
    head: Annotated[str, typer.Option()],
    repo: Repo = Path("."),
    submit: bool = False,
):
    """Preview a CI check. Only --submit sends it to GitHub after checking PR freshness."""
    from .publisher import publish as check

    response = check(run_id, repo, case, pr, target, head, submit)
    print(json.dumps(response, indent=2))
    if response["status"] in ("NO_ACCESS", "SUPERSEDED"):
        raise typer.Exit(3)


@app.command()
def ci(
    case: Annotated[str, typer.Option(help="JSON contract path tracked on the target branch.")],
    target: Annotated[str, typer.Option()],
    head: Annotated[str, typer.Option()],
    summary: Annotated[Path, typer.Option()],
    repo: Repo = Path("."),
    mixed: bool = False,
    as_json: Json = False,
):
    """Compare pinned revisions and emit a value-free CI summary and optional JSON receipt."""
    from .ci import receipt, review
    from .ci import summary as render_summary

    if summary.exists():
        raise ValueError("Choose a new CI summary path")
    try:
        result = review(repo, case, target, head, mixed=mixed)
    except (
        Blocked,
        ValueError,
        OSError,
        subprocess.SubprocessError,
        SyntaxError,
        KeyError,
        TypeError,
    ):
        with summary.open("x", encoding="utf8") as stream:
            stream.write(
                "## Reprova review blocked\nCheck commits, declared files, patch scope and runner locally.\n"
            )
        if as_json:
            print(
                json.dumps(
                    dict(
                        schema="reprova.ci.v1",
                        mode="ci",
                        decision="BLOCKED",
                        exit_code=3,
                        reason_code="COMPARISON_UNAVAILABLE",
                        next_action="Check commits, case, scope and runner locally.",
                    )
                )
            )
        raise typer.Exit(3) from None
    with summary.open("x", encoding="utf8") as stream:
        stream.write(render_summary(result, target, head))
    if as_json:
        print(json.dumps(receipt(result, target, head)))
    else:
        print(result["run_id"], result["decision"])
    raise typer.Exit(result["exit_code"])


@app.command()
def gallery(
    run_ids: Annotated[list[str], typer.Argument()],
    out: Annotated[Path, typer.Option()],
    title: str = "Comparison results",
):
    """Build one offline HTML report from stored run IDs, grouped by test seal."""
    from .gallery import render

    html = render(run_ids, title)
    with out.open("x", encoding="utf8") as stream:
        stream.write(html)
    print(out)


@app.command()
def register(case: CasePath, out: Annotated[Path, typer.Option()], patch: list[Path] | None = None):
    """Pin a reviewed Docker case and optional --patch files for a local MCP session."""
    from .service import register as authorize

    print(json.dumps(authorize(case, patch or [], out), indent=2))


@app.command()
def api(
    registry: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    port: Annotated[int, typer.Option(min=1024, max=65535)] = 8765,
):
    """Start the token-authenticated localhost API. Requires the api extra."""
    try:
        from .api import serve
    except ImportError:
        raise Blocked("Install reprova-cli[api] or run uv run --extra api reprova api") from None
    serve(registry, port)


@app.command()
def mcp(registry: Annotated[Path, typer.Option(exists=True, dir_okay=False)]):
    """Serve one operator-approved registry over stdio. Requires the mcp extra."""
    from .service import serve

    serve(registry)


@app.command()
def investigate(
    issue: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    file: Annotated[list[str], typer.Option(help="Repeat for each approved Python source.")],
    model: Annotated[str, typer.Option()],
    out: Annotated[Path, typer.Option()],
    repo: Repo = Path("."),
    base: str | None = None,
    answer: Path | None = None,
    strategy: str = "lexical",
    image: str = "reprova-runner:local",
):
    """Ask one local Ollama agent to propose and try calls on the approved base in Docker."""
    from .agent import investigate as investigate_issue

    result = investigate_issue(repo, issue, file, model, out, base, answer, strategy, image)
    print(json.dumps(result, indent=2))


def save_proposal(c, case, out, kind):
    from .trees import hashes

    if out.suffix != ".json" or out.resolve().parent != case.resolve().parent:
        raise ValueError("Choose a new JSON file beside the original case")
    identity = digest(canonical(hashes(snapshot(c, case.parent / c.repo_path))))
    if c.proposal and c.proposal != identity:
        raise Blocked("Source changed since the proposal was generated")
    c.proposal = identity
    c.proposal_kind = kind
    c.approved = False
    with out.open("x", encoding="utf8") as stream:
        stream.write(c.model_dump_json(indent=2, exclude_unset=True))
    print(f"Review {out}, then set approved to true if the rules are correct.")


@app.command()
def challenge(
    case: OptionalCasePath = None,
    policy: str | None = None,
    seed: str | None = None,
    budget: int = 3,
    out: Path | None = None,
    auto: bool = False,
):
    """Preview suggested inputs or save a rule expansion for review."""
    from .challenge import challenge as derive
    from .challenge import suggest
    from .onboarding import case_path

    case = case or case_path(Path("."))
    c = Case.load(case)
    if auto:
        from .edges import expanded, proposals, unanswered

        if policy or seed:
            raise ValueError("Use --auto alone or supply a policy and seed.")
        extra = proposals(c, budget)
        if out:
            if not extra:
                raise ValueError(
                    "No justified expected values. Preview with --auto and specify the expected results."
                )
            save_proposal(expanded(c, extra), case, out, "rule")
        else:
            print(
                json.dumps(
                    dict(
                        suggestions=[v.model_dump(exclude_unset=True) for v in extra],
                        needs_expected=[] if extra else unanswered(c, budget),
                    ),
                    indent=2,
                )
            )
        return
    if not policy and not seed:
        if out:
            raise ValueError("Choose --policy and --seed to create a proposal")
        print(json.dumps(dict(suggestion=suggest(c)), indent=2))
        return
    if not seed or not policy:
        raise ValueError("Supply both --seed and --policy")
    richer = derive(c, seed, policy, budget, preview=not out)
    if out:
        save_proposal(richer, case, out, "rule")
    else:
        print(
            json.dumps(
                [i.model_dump(exclude_unset=True) for i in richer.checks[len(c.checks) :]], indent=2
            )
        )


@app.command()
def review(
    case: OptionalCasePath = None,
    repo: Repo | None = None,
    base: str | None = None,
    head: str | None = None,
    pr: str | None = None,
    fetch: bool = False,
    plan: bool = False,
    author_test: list[str] | None = None,
    issue: Path | None = None,
    file: list[str] | None = None,
    model: str | None = None,
    out: Path | None = None,
    interactive: bool = False,
    as_json: Json = False,
):
    """Review pinned Git commits in Docker. Use --plan to inspect excluded paths first."""
    from . import review as mixed
    from .agent import investigate as investigate_issue
    from .challenge import challenge as derive
    from .challenge import suggest
    from .onboarding import case_path

    if interactive and (as_json or plan):
        raise ValueError("Interactive review cannot run with --json or --plan")
    if fetch and not pr:
        raise ValueError("--fetch requires --pr")
    if not issue and not case:
        case = case_path(repo or Path("."))
    if pr:
        project = repo or (case.parent / Case.load(case).repo_path if case else Path("."))
        pr = mixed.pr_name(project, pr)
        if fetch:
            pinned_base, pinned_head = mixed.fetch_missing(project, pr)
            base, head = base or pinned_base, head or pinned_head
    if issue:
        if case or not (file and model and out and interactive and (base or pr)):
            raise ValueError(
                "For --issue use --interactive, --file, --model, --out and --base or --pr"
            )
        root = repo or Path(".")
        target, commit = mixed.revisions(root, base, head, pr)
        original = mixed.merge_base(root, target, commit)
        receipt = investigate_issue(root, issue, file, model, out, original)
        console.print("Base-only investigation", receipt["context"])
        c = Case.load(out)
    else:
        if not case or any((file, model, out)):
            raise ValueError("Supply --case, or use the interactive --issue workflow")
        with case.open("rb") as stream:
            contract = stream.read(512001)
        c = Case.decode(contract, toml=case.suffix == ".toml")
        root = repo or case.parent / c.repo_path
        if not base and not pr and c.base_sha == "snapshot":
            raise ValueError("Specify --base or --pr for an unpinned case")
        c, target, commit = mixed.pin(c, root, base, head, pr)
    if interactive:
        console.print(c.model_dump_json(indent=2, exclude_unset=True), soft_wrap=True)
        if not typer.confirm("Approve these checks and expected results for this run?"):
            raise Blocked("Review declined. No candidate was tested.")
        c.approved = True
        if hint := (receipt["next_check"] if issue else suggest(c)):
            console.print(json.dumps(hint, indent=2))
            if typer.confirm("Does this rule apply? Include the displayed example?"):
                c = derive(c, hint["seed"], hint["policy"], 1)
                c.approved = True
        scope = mixed.plan(c, root, commit)
        for path in scope["paths"]:
            console.print(path["role"], path["path"])
        if not scope["ready"] or not typer.confirm("Run this scoped comparison in Docker?"):
            raise Blocked("No comparison run. Check the planned scope.")
    if plan:
        info = mixed.plan(c, root, commit)
        info.update(
            schema="reprova.plan.v1",
            mode="plan",
            target=target,
            runner=c.runner_image,
            case_path=str(case),
            case_sha256=digest(contract),
            checks=[check.id for check in c.checks],
            exit_code=0 if info["ready"] else 3,
        )
        print(json.dumps(info, indent=None if as_json else 2))
        if not info["ready"]:
            raise typer.Exit(3)
        return
    auto_setup(c)
    result = mixed.run(c, root, commit, target, pr, author_test or [])
    show(result, as_json)


@app.command("export-test")
def export_test(
    run_id: str, check: Annotated[str, typer.Option()], out: Annotated[Path, typer.Option()]
):
    """Export one failing Python example or locate its existing test node."""
    from .evidence import export_test as save

    print(json.dumps(save(run_id, check, out), indent=2))


@app.command()
def schema():
    """Print the versioned JSON Schema for case files. Use validate for semantic checks."""
    definition = Case.model_json_schema()
    check = definition["$defs"]["Check"]
    check["oneOf"] = [
        {
            "required": ["node"],
            "properties": {"node": {"type": "string"}, "call": {"type": "null"}},
            "not": {
                "anyOf": [
                    {"required": [key]}
                    for key in ("args", "kwargs", "expected", "observed", "input_order")
                ]
            },
            "if": {"properties": {"role": {"not": {"const": "control"}}}},
            "then": {
                "required": ["failure"],
                "properties": {"failure": {"type": "string", "minLength": 1}},
            },
        },
        {
            "required": ["call", "expected"],
            "properties": {
                "call": {"type": "string"},
                "node": {"type": "null"},
                "failure": {"type": "null"},
            },
            "if": {"properties": {"role": {"const": "primary"}}},
            "then": {"required": ["observed"]},
        },
    ]
    definition.update(
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": "urn:reprova:case:v1",
        }
    )
    print(json.dumps(definition, indent=2))


@app.command()
def validate(case: CasePath, as_json: Json = False):
    """Check case structure and generated assertions without running project code."""
    from . import sdk

    summary = sdk.validate(case)
    if as_json:
        print(json.dumps(summary))
    else:
        console.print(
            "Valid case",
            summary["case"],
            "·",
            len(summary["checks"]),
            "checks ·",
            summary["runner"],
        )
        if summary["approval_required"]:
            console.print("Review and approve the proposal before execution.")


@app.command()
def preserve(
    run_id: str,
    repo: Repo = Path("."),
    approve: bool = False,
    out: Path | None = None,
    as_json: Json = False,
):
    """Preview a verified fix as a preservation case. Save with --approve --out FILE."""
    from .evidence import preservation_case

    if approve != bool(out):
        raise ValueError("Preview without flags, then use --approve together with --out.")
    if out and (out.suffix != ".json" or out.parent.resolve() != repo.resolve() or out.exists()):
        raise ValueError("Choose a new JSON file in the fixed repository root.")
    case = preservation_case(run_id, repo)
    data = case.model_dump(exclude_unset=True)
    encoded = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()
    Case.decode(encoded)
    if out:
        with out.open("xb") as stream:
            stream.write(encoded)
    result = dict(
        schema="reprova.preservation.v1",
        mode="preservation",
        exit_code=0,
        origin=run_id,
        case=data,
        saved=str(out) if out else None,
    )
    if as_json:
        print(json.dumps(result))
    elif out:
        console.print("Saved", str(out), "· use review --case with the next base and head.")
    else:
        print(json.dumps(data, indent=2))
        console.print("Review every expectation. To save this case, add --approve --out next.json.")


@app.command()
def remember(
    run_id: str,
    check: Annotated[str, typer.Option()],
    case: CasePath,
    out: Annotated[Path, typer.Option()],
):
    """Suggest a prior finding as a preservation check on a newer, fixed base."""
    from .evidence import recall

    save_proposal(recall(Case.load(case), run_id, check), case, out, "history")


@app.command()
def suite(
    manifest: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    plan: bool = False,
    as_json: Json = False,
):
    """Verify a set of reviewed cases and patches. Use --plan before running in Docker."""
    from .sdk import verify_suite

    result = verify_suite(manifest, plan=plan)
    if as_json:
        print(json.dumps(result))
    else:
        table = Table(title="Suite plan" if plan else "Suite results")
        for name in ("Case", "Language", "Framework", "Checks", "Decision", "Run"):
            table.add_column(name)
        for row in result["entries"]:
            table.add_row(
                row["id"],
                row["language"],
                row["framework"],
                str(row["checks"]),
                row.get("decision", "PLANNED"),
                row.get("run_id", "-"),
            )
        console.print(table)
        for row in result["entries"]:
            if row.get("next_action"):
                console.print(row["id"], row["reason_code"], row["next_action"])
    raise typer.Exit(result["exit_code"])


@app.command()
def compare(
    case: CasePath,
    patch: Annotated[list[Path], typer.Option(exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option()],
    repo: Repo | None = None,
    trusted_local: Local = False,
):
    """Test 2–20 alternative patches against one seal and write an offline comparison."""
    from .evidence import differences
    from .gallery import render

    if not 2 <= len(patch) <= 20 or out.exists():
        raise ValueError("Use 2–20 --patch options and a new output path")
    c, files = resolve(case, repo)
    results = []
    for path in patch:
        results.append(
            engine.run(
                c,
                files,
                local=trusted_local,
                patch=path.read_bytes,
                required_seal=results[0]["seal"] if results else None,
                label=path.name,
            )
        )
    ids = [r["run_id"] for r in results]
    with out.open("x", encoding="utf8") as stream:
        stream.write(
            render(ids, "Patch comparison", "Same checks, original source and environment.")
        )
    diff = differences(results)
    print(
        json.dumps(
            dict(
                runs=[
                    dict(run_id=r["run_id"], patch=r["label"], decision=r["decision"])
                    for r in results
                ],
                report=str(out),
                distinguishing_checks=len(diff),
                first=diff[0] if diff else None,
            ),
            indent=2,
        )
    )
    raise typer.Exit(max(r["exit_code"] for r in results))


def main():
    try:
        if "--json" in sys.argv:
            # Let parser errors reach the JSON boundary. In this mode Typer
            # returns explicit exit codes instead of raising SystemExit.
            sys.exit(app(standalone_mode=False))
        app()
    except typer.Exit as exc:
        sys.exit(exc.exit_code)
    except Exception as exc:
        known = (
            OSError,
            subprocess.SubprocessError,
            Blocked,
            ValueError,
            SyntaxError,
            KeyError,
            TypeError,
            UsageError,
        )
        if not isinstance(exc, known):
            import httpx

            if not isinstance(exc, httpx.HTTPError):
                raise
        code = 2 if isinstance(exc, (ValueError, UsageError)) else 3
        message = exc.format_message() if isinstance(exc, UsageError) else str(exc)
        if "--json" in sys.argv:
            from .runner import MissingRunner

            reason, action = "BLOCKED", "Resolve the reported prerequisite and retry."
            if code == 2:
                reason, action = "INVALID_INPUT", "Check the arguments or validate the case."
            elif isinstance(exc, MissingRunner):
                reason, action = "MISSING_RUNNER", "Prepare the selected runner and retry."
            elif isinstance(exc, subprocess.TimeoutExpired) or isinstance(
                exc.__cause__, subprocess.TimeoutExpired
            ):
                reason, action = "TIMEOUT", "Check the runner and operation time limit."
            print(
                json.dumps(
                    dict(
                        schema="reprova.error.v1",
                        mode="error",
                        error=message,
                        exit_code=code,
                        reason_code=reason,
                        next_action=action,
                    )
                )
            )
        else:
            typer.echo(message, err=True)
        sys.exit(code)
