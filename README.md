# ![Reprova — Verify the fix. Find what it missed.](docs/brand/banner.svg)

Reprova is a command-line tool that checks whether a patch fixes a reported bug, misses related cases, or breaks behavior that used to work. It runs the same checks on the original and patched code and shows the exact inputs and outputs behind each finding.

[![PyPI](https://img.shields.io/badge/PyPI-0.1.0a1%20%C2%B7%20alpha-0073b7)](https://pypi.org/project/reprova-cli/0.1.0a1/)
[![Checks](https://github.com/priy-anshugupta/Reprova/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/priy-anshugupta/Reprova/actions/workflows/test.yml?query=branch%3Amain)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab)](pyproject.toml)
[![License](https://img.shields.io/badge/License-MIT-08786c)](LICENSE)

[Quickstart](#quickstart) · [Verification](#verify-a-fix) · [Supported languages](#supported-languages) · [Benchmarks](#benchmarks) · [CLI reference](docs/CLI.md)

## See a partial fix

Both patches pass the reported case. Only the second adds the fee for a different amount. Watch the `companion` row change from `PARTIAL_FIX` to a pass.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/partial.png">
  <img src="docs/images/verify.gif" alt="Two Reprova runs. The partial patch returns 6 instead of 9. The corrected patch passes all three checks." width="100%">
</picture>

<details>
<summary>View both terminal captures and reproduce the comparison</summary>

From a [source checkout](docs/examples/keyword/) with the CLI installed and Docker running, run these commands from the repository root. The first verification deliberately exits with code 1.

```sh
cd docs/examples/keyword
reprova verify --case case.json --patch partial.diff
reprova verify --case case.json --patch correct.diff
```

**[Partial patch](docs/examples/keyword/partial.diff)** · The patch handles only the reported amount. The companion check still fails.

![Partial patch with CHANGES_REQUIRED and expected 9, got 6](docs/images/partial.png)

**[Corrected patch](docs/examples/keyword/correct.diff)** · The same three checks pass on the candidate.

![Corrected patch with VERIFIED_FOR_SCOPE](docs/images/correct.png)

Captured with Reprova CLI 0.1.0a1 in Docker. The terminal replay adds color, shortens waits and omits local report paths.

</details>

## Quickstart

You need Python 3.12+, Git and Docker running Linux containers. Install the [alpha](https://github.com/priy-anshugupta/Reprova/releases/tag/v0.1.0a1) in a fresh virtual environment.

```sh
python -m pip install "reprova-cli==0.1.0a1"
reprova --help
```

For an isolated command available across projects, use `uv tool install "reprova-cli==0.1.0a1"` instead. The distribution is **`reprova-cli`**. The command is **`reprova`**. A different project owns the PyPI name `reprova`.

### Review a pull request

From a local checkout of a Python project on GitHub, replace `123` with an open public PR number.

```sh
reprova verify --pr 123
```

To compare local commits, use the target branch and the proposed revision. Both must exist locally.

```sh
reprova verify --base main --head HEAD --json
```

Reprova compares the candidate with the merge base. For a live PR it checks that the revisions are still current before returning a result. The first run can download and build the Docker image.

**What happens next depends on the evidence available.**

| Available evidence | What Reprova does | How to use the result |
| --- | --- | --- |
| The target branch tracks `reprova.json` | Uses the target's expected results and file scope, even if the PR changes its own tests | Decide whether the fix satisfies those checks |
| No tracked case, supported Python code | Finds callable entry points, generates inputs and traces which changed lines each call reaches | Inspect repeatable differences and gaps in coverage |

Without a case, add `--issue bug.md` to supply the original report. Reprova can also use an authenticated GitHub CLI to find an earlier linked issue. [Automatic review](docs/Automatic-review.md) works without an AI model. A changed output can be intentional, and an unchanged output can mean the probes missed the bug.

## Verify a fix

Start on a commit that still has the bug. Run the setup wizard from your project's root and review the suggested inputs and expected results.

```sh
reprova init --auto
reprova reproduce
```

Edit the tracked production files declared in the case, then run the following before committing.

```sh
reprova verify
reprova report
```

A case records the reported failure, a known working input and any related cases you want to check. Reprova runs the checks three times per revision. It compares tracked edits against `HEAD` and excludes untracked files. For commits that mix production and test changes, use [commit review](docs/Review.md).

| Finding | Evidence |
| --- | --- |
| `PARTIAL_FIX` | The reported input now passes, but a related input still fails |
| `REGRESSION` | An input that passed before the patch now fails |
| `VERIFIED_FOR_SCOPE` | The candidate passed the declared checks in the recorded environment |

The first two are findings on individual checks. The last is a verdict on the scoped comparison. `reprova report` prints the path to the HTML report. Keep the local evidence in `.reprova/` private and review it before sharing.

### Using results in CI

Only a comparison with explicit expectations can verify a fix. Keep running the project's own test suite alongside Reprova.

| Exit | Scoped verification | Automatic review without a case |
| --- | --- | --- |
| `0` | Verification succeeded for the declared scope | Never returned as approval |
| `1` | The symptom was absent or a check found a violation | A repeatable change needs review |
| `2` | Invalid input or command | Invalid input or command |
| `3` | Blocked, unstable or insufficient evidence | No covered change, no observed difference or inconclusive evidence |

See the [GitHub Actions template](docs/examples/review.yml), [case format](docs/CLI.md#describe-your-own-case) and [requirements guide](docs/Requirements.md). The optional local AI agent can suggest a rule from an issue. Review the proposed expectations before using them.

## Supported languages

Automatic discovery targets Python. Explicit cases support the following runners.

| Language | Test framework | Runner |
| --- | --- | --- |
| Python | pytest | Python |
| JavaScript and TypeScript | Node Test, Jest, Vitest | Node |
| Go | `go test` | Go |
| Java | JUnit Jupiter | Java |

The [language guide](docs/Languages.md) covers supported function signatures and framework selection. See [dependency setup](docs/Dependencies.md) for projects that need additional packages.

**Execution safety.** Docker trials run with networking disabled, resource limits and a read-only case mount. Image builds may require network access. Use a disposable machine for unfamiliar code. Containers share a kernel, and `--trusted-local` runs Python code directly as your user.

## Benchmarks

How often did automatic discovery reach at least one changed line in the candidate?

| Python PR sample | Built-in checks alone | With caller discovery |
| --- | ---: | ---: |
| 130 PRs across 13 repositories | 35/130 (26.9%) | 55/130 (42.3%) |
| 26 held-out PRs from the same repositories | 6/26 (23.1%) | 10/26 (38.5%) |

Most PRs still had no hit on a changed candidate line. These figures measure **reach**. They do not measure the percentage of bugs detected or the fraction of changed lines covered.

[Method and raw results](benchmarks/routes/README.md) · [Comparison with pytest and Hypothesis](benchmarks/breadth/README.md) · [Incomplete fixes after green CI](benchmarks/natural/README.md) · [Alpha limitations](docs/Readiness.md)

## Development

From a source checkout with [uv](https://docs.astral.sh/uv/) installed, run the local checks.

```sh
uv sync --locked
uv run ruff check src tests benchmarks scripts
uv run ruff format --check src tests benchmarks scripts
uv run pytest -q
uv build
```

[Integration tests](docs/Validation.md#installation-checks) · [Release process](docs/Publishing.md) · [Architecture and trust boundaries](docs/Architecture-review.md) · [Local API and MCP](docs/Local-API.md) · [Report an issue](https://github.com/priy-anshugupta/Reprova/issues) · [MIT license](LICENSE)
