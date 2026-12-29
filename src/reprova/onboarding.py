"""Collect a small explicit Python contract without importing repository code."""

import ast
import keyword
from pathlib import Path

import typer

from .domain import Case, Check, canonical, compile_checks, parse_json, safe
from .draft import signatures, validate_inputs
from .trees import snapshot

DEFAULT_CASE = "reprova.json"


def case_path(root):
    path = root / DEFAULT_CASE
    if not path.is_file():
        raise ValueError("No reprova.json here. Run reprova init or specify --case.")
    return path


def target(root, name, function):
    path = Path(safe(name))
    source = root / path
    if path.suffix != ".py" or source.resolve() != source or not source.is_file():
        raise ValueError("Choose a regular project-relative Python source file.")
    if source.stat().st_size > 2_000_000:
        raise ValueError("File exceeds the 2 MB limit.")
    parsed = ast.parse(source.read_bytes())
    funcs = [
        f.name for f in parsed.body if isinstance(f, ast.FunctionDef) and not f.name.startswith("_")
    ]
    if not funcs:
        raise ValueError("The wizard needs a public top-level synchronous function.")
    if not function:
        function = typer.prompt("Function (" + ", ".join(funcs) + ")", default=funcs[0])
    if function not in funcs:
        raise ValueError("Choose a function declared in that file.")
    parts = list(path.with_suffix("").parts)
    import_root = "src" if len(parts) > 1 and parts[0] == "src" else "."
    if import_root == "src":
        parts.pop(0)
    if parts[-1] == "__init__":
        parts.pop()
    if not parts or any(keyword.iskeyword(p) or not p.isidentifier() for p in parts):
        raise ValueError("Use an importable module path.")
    return ".".join([*parts, function]), import_root


def value(label, *, args=False):
    while True:
        try:
            answer = parse_json(typer.prompt(label))
            if args and not isinstance(answer, list):
                raise ValueError('Use a JSON array, for example [2] or [["A","B"]].')
            return answer
        except ValueError as exc:
            typer.echo(f"Invalid JSON. {exc}", err=True)


def initialize(repo, file=None, function=None, extra=(), auto=False):
    from .edges import expanded, proposals, unanswered

    root = repo.resolve(strict=True)
    out = root / DEFAULT_CASE
    if out.exists() or out.is_symlink():
        raise ValueError("reprova.json already exists. Review it or choose another project.")
    if auto and not file:
        choices = [
            p.relative_to(root).as_posix()
            for p in root.glob("*.py")
            if not p.is_symlink()
            and p.name not in ("setup.py", "conftest.py", "__init__.py")
            and not p.name.startswith("test_")
            and not p.name.endswith("_test.py")
        ]
        if len(choices) == 1:
            file = choices[0]
            typer.echo("Source file " + file)
    file = file or typer.prompt("Python source file relative to the project root")
    call, import_root = target(root, file, function)
    issue = typer.prompt("What should the function do? (at least five characters)")
    typer.echo(f'Checking {call}. Use JSON. Arguments are a list, e.g. [2] or [["A","B"]].')
    primary = value("Failing arguments", args=True)
    observed = value("Result you actually saw")
    expected = value("Correct result")
    if canonical(observed) == canonical(expected):
        raise ValueError("The reported result must differ from the correct result.")
    checks = [
        Check(
            id="primary",
            role="primary",
            rule=issue[:500],
            call=call,
            args=primary,
            observed=observed,
            expected=expected,
        )
    ]
    seen = {canonical(primary)}
    for role, label in [("control", "Known working"), ("companion", "Additional edge case")]:
        if role == "companion" and (
            auto or not typer.confirm("Add one related example?", default=True)
        ):
            break
        args = value(label + " arguments", args=True)
        if canonical(args) in seen:
            raise ValueError("Choose a distinct input for each example.")
        seen.add(canonical(args))
        checks.append(
            Check(
                id=role,
                role=role,
                rule=label + " example",
                call=call,
                args=args,
                expected=value(label + " expected result"),
            )
        )
    case = Case(
        id=function or call.split(".")[-1],
        issue=issue,
        files=[file, *extra],
        source=[file],
        checks=checks,
        import_root=import_root,
    )
    if auto:
        extra_checks = proposals(case)
        if extra_checks:
            typer.echo(
                "Suggested checks from the requirement. Confirm each expected result before saving."
            )
            for c in extra_checks:
                typer.echo(f"{c.rule}  {c.args!r} -> {c.expected!r}")
            if typer.confirm("Include these suggested checks?", default=False):
                case = expanded(case, extra_checks)
        else:
            typer.echo(
                "No supported rule matched. You can specify an expected result for a suggested input."
            )
            for prompt in unanswered(case):
                if typer.confirm(f"Add {prompt['args']!r}?", default=False):
                    case = expanded(
                        case,
                        [
                            Check(
                                id="edge",
                                role="companion",
                                rule="Reviewer supplied boundary",
                                call=call,
                                args=prompt["args"],
                                expected=value("Expected result"),
                            )
                        ],
                    )
                    break
    files = snapshot(case, root)
    import_path = file.removeprefix("src/") if import_root == "src" else file
    available = signatures({import_path: files[file]})
    if call in available:
        validate_inputs(case.checks, available)
    compile_checks(case)
    body = case.model_dump_json(indent=2, exclude_unset=True)
    Case.decode((body + "\n").encode())
    typer.echo(body)
    if not typer.confirm("Save this case?", default=True):
        raise typer.Abort()
    with out.open("x", encoding="utf8") as stream:
        stream.write(body + "\n")
    typer.echo(
        "Saved reprova.json. Keep .reprova/ out of Git. Run reprova reproduce on the original version."
    )


def install_workflow(repo):
    from importlib.metadata import version

    root = repo.resolve(strict=True)
    destination = root / ".github" / "workflows" / "reprova.yml"
    if destination.resolve() != destination or destination.exists():
        raise ValueError(
            "Choose a project with a fresh, unlinked .github/workflows/reprova.yml path."
        )
    template = Path(__file__).with_name("review.yml").read_text(encoding="utf8")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf8") as stream:
        stream.write(template.replace("@@VERSION@@", version("reprova-cli")))
    typer.echo(
        "Created .github/workflows/reprova.yml. Review the package pin and case before enabling."
    )
