# Contributing to Reprova

A useful contribution can be as small as a single input that exposes a missed fix. You can report a problem without writing a patch.

## Choose where to report it

**Possible security issue?** [Report it privately](SECURITY.md). Everything submitted through the public issue forms is visible to everyone.

Search [existing issues](https://github.com/priy-anshugupta/Reprova/issues) first. If an issue already describes the same behavior, add your version and any new evidence there.

| What happened | Where to start |
| --- | --- |
| The CLI crashed, installation failed or a runner would not start | [Bug report](https://github.com/priy-anshugupta/Reprova/issues/new?template=bug.yml) |
| A valid patch was rejected, a partial fix passed, or the probes missed a change | [Verification report](https://github.com/priy-anshugupta/Reprova/issues/new?template=verification.yml) |
| The optional agent inferred the wrong rule, missed context or failed to run | [Agent feedback](https://github.com/priy-anshugupta/Reprova/issues/new?template=agent.yml) |
| A command or guide is confusing | [Documentation](https://github.com/priy-anshugupta/Reprova/issues/new?template=docs.yml) |
| A workflow is missing | [Feature request](https://github.com/priy-anshugupta/Reprova/issues/new?template=feature.yml) |
| You need help using Reprova | [Question](https://github.com/priy-anshugupta/Reprova/issues/new?template=question.yml) |

Use fake data and public code. Remove account names, tokens, paths and private URLs from output. Keep your full `.reprova/` directory local.

### Show a missed fix

For a verification report, include the intended rule and a single input that distinguishes the faulty patch from the correct one. For the [signup example](docs/examples/signup/), a useful report would read as follows.

> Signup requires age 18. The original accepts age 16. The proposed fix blocks age 16 but still accepts age 17. Age 17 should be blocked, and age 18 should still be allowed.

Include the actual verdict and whether you supplied expected outputs. An advisory `NO_COVERAGE` means the check did not reach the change. A scoped `VERIFIED_FOR_SCOPE` covers only the checks declared in the case.

## Set up a checkout

Fork the repository and clone your fork. Install [uv](https://docs.astral.sh/uv/), Git and Python 3.12 or newer. From the repository root, run the following.

```sh
git switch -c fix/short-description
uv sync --locked
uv run --locked reprova --help
uv run --locked pytest -q
```

The default suite skips some integrations. For a real comparison, start Docker with Linux containers and run these two commands separately. The first should exit 1 with `PARTIAL_FIX`. The second should exit 0 with `VERIFIED_FOR_SCOPE`.

```sh
uv run --locked reprova verify --case docs/examples/signup/case.json --patch docs/examples/signup/partial.diff
uv run --locked reprova verify --case docs/examples/signup/case.json --patch docs/examples/signup/correct.diff
```

See [integration checks](docs/Validation.md#installation-checks) for language runners and optional dependencies. No model is required for the signup comparison.

## Find the relevant code

| Area | Start here |
| --- | --- |
| CLI and output | [cli.py](src/reprova/cli.py) and [reports.py](src/reprova/reports.py) |
| Verification decisions | [engine.py](src/reprova/engine.py) and [scoring.py](src/reprova/scoring.py) |
| Changed lines and issue inputs | [automatic.py](src/reprova/automatic.py) and [issue_probes.py](src/reprova/issue_probes.py) |
| Optional agent and requirements | [agent.py](src/reprova/agent.py) and [requirements.py](src/reprova/requirements.py) |
| Isolation and test environments | [runner.py](src/reprova/runner.py) and [runner images](runner/) |

## Send a pull request

1. Keep the change focused. For a large feature, describe the use case in an issue first so others can discuss the design.
2. For a bug fix, add a regression test that fails before the change. For a verdict change, include a valid fix and an incomplete fix so reviewers can check both outcomes.
3. Run the relevant tests and the commands below. For documentation-only changes, check links and commands. Say which checks you skipped.
4. Push your branch to your fork and open a pull request against `priy-anshugupta/Reprova` on `main`. Link the issue, explain the change and include redacted results. Avoid unrelated formatting, generated reports or release tags.

```sh
uv run --locked ruff check src tests benchmarks scripts
uv run --locked ruff format --check src tests benchmarks scripts
uv run --locked pytest -q
```

Be specific and respectful in reviews. Explain the behavior you observed and give others enough detail to reproduce it. Maintainers handle [releases](docs/Publishing.md) separately.
