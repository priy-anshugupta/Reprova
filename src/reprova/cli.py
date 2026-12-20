"""Console entry points. All execution uses the same frozen test protocol."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import httpx
import typer
from rich.console import Console
from rich.table import Table

from . import engine
from .demo import fixture
from .domain import Blocked, Case, canonical, digest, safe
from .draft import context, propose
from .runner import runtime
from .trees import revision_diff, snapshot

app = typer.Typer(
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help="Reproduce bugs and review patches using the same frozen tests.",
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
Repo = Annotated[Path, typer.Option("--repo", exists=True, file_okay=False)]


def show(result, as_json, exit_status=True):
    report = engine.home() / result["run_id"] / "report.html"
    if as_json:
        print(json.dumps({**result, "report": str(report)}))
    else:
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
        for row in result["rows"]:
            if row["finding"]:
                console.print(
                    f"{row['rule']} · expected {row['expected']!r}, got {row['actual']!r}"
                )
        console.print(f"{result['backend']['kind']} · three runs per revision\n{report}")
    if exit_status and result["exit_code"]:
        raise typer.Exit(result["exit_code"])


def resolve(path, repo):
    case = Case.load(path)
    return case, snapshot(case, repo or path.parent / case.repo_path)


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
def doctor(trusted_local: Local = False, as_json: Json = False, case: CasePath | None = None):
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
    show(engine.run(c, f, local=trusted_local, patch=variants[change], label=change), as_json)


@app.command()
def reproduce(
    case: CasePath, repo: Repo | None = None, trusted_local: Local = False, as_json: Json = False
):
    """Confirm a reported symptom on the approved base in three fresh runs."""
    c, f = resolve(case, repo)
    if c.preservation:
        raise ValueError("Reproduction needs a primary symptom")
    show(engine.run(c, f, local=trusted_local), as_json)


@app.command()
def verify(
    patch: Annotated[Path | None, typer.Option(exists=True, dir_okay=False)] = None,
    head: Annotated[str | None, typer.Option(help="Full local candidate commit SHA.")] = None,
    pr: Annotated[
        str | None, typer.Option(help="Check GitHub owner/repo#number against --head.")
    ] = None,
    case: CasePath | None = None,
    run_id: Annotated[str | None, typer.Argument()] = None,
    repo: Repo | None = None,
    preservation_only: bool = False,
    trusted_local: Local = False,
    as_json: Json = False,
):
    """Review a source-only diff against a case or an existing run ID."""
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

    def read_change():
        if patch:
            return patch.read_bytes()
        return revision_diff(c, repo or case.parent / c.repo_path, head, pr)

    label = patch.name if patch else f"{pr or 'commit'} @ {head}"
    if run_id:
        result = engine.rerun(root, repo, read_change, trusted_local, compare=True, label=label)
    else:
        result = engine.run(c, f, local=trusted_local, patch=read_change, label=label)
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
    result = engine.rerun(bundle, repo, patch.read_bytes() if patch else None, trusted_local)
    if as_json:
        print(json.dumps(dict(replayed=True, result=result)))
    else:
        show(result, False, False)
        console.print("Replay matched", style="green")


@app.command()
def search(
    case: CasePath, strategy: str = "lexical", fallback: bool = False, adaptive: bool = False
):
    """Inspect a bounded context packet. CodeAtlas is opt-in."""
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
        compare_more(run_id, repo, patch.read_bytes(), domain, strategy, fallback, trusted_local),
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

    print(json.dumps(plan(run_id, repo, patch.read_bytes(), strategy, fallback), indent=2))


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
                patch.read_bytes() if patch else None,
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
):
    """Review a complete local commit diff in Docker and write a Markdown job summary."""
    from .ci import review
    from .ci import summary as render_summary

    try:
        result = review(repo, case, target, head)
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
        raise typer.Exit(3) from None
    with summary.open("x", encoding="utf8") as stream:
        stream.write(render_summary(result, target, head))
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
        raise Blocked("Install reprova[api] or run uv run --extra api reprova api") from None
    serve(registry, port)


@app.command()
def mcp(registry: Annotated[Path, typer.Option(exists=True, dir_okay=False)]):
    """Serve one operator-approved registry over stdio. Requires the mcp extra."""
    from .service import serve

    serve(registry)


def main():
    try:
        app()
    except typer.Exit as exc:
        sys.exit(exc.exit_code)
    except (
        OSError,
        subprocess.SubprocessError,
        httpx.HTTPError,
        Blocked,
        ValueError,
        SyntaxError,
        KeyError,
        TypeError,
        typer.BadParameter,
    ) as exc:
        code = 2 if isinstance(exc, (ValueError, typer.BadParameter)) else 3
        message = str(exc)
        if "--json" in sys.argv:
            print(json.dumps({"error": message, "exit_code": code}))
        else:
            typer.echo(message, err=True)
        sys.exit(code)
