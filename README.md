# ![Reprova — Verify the fix. Find what it missed.](docs/brand/banner.svg)

Reprova is a command-line tool that checks whether a patch fixes a reported bug, misses related cases, or breaks behavior that used to work. It runs the same checks on the original and patched code and shows the exact inputs and outputs behind each finding.

[![PyPI](https://img.shields.io/pypi/v/reprova-cli?color=0073b7)](https://pypi.org/project/reprova-cli/)
[![Checks](https://github.com/priy-anshugupta/Reprova/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/priy-anshugupta/Reprova/actions/workflows/test.yml?query=branch%3Amain)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab)](pyproject.toml)
[![License](https://img.shields.io/badge/License-MIT-08786c)](LICENSE)

[Quickstart](#quickstart) · [Verification](#verify-a-fix) · [Supported languages](#supported-languages) · [Benchmarks](#benchmarks) · [CLI reference](docs/CLI.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## One passing test can miss a bug

An app requires users to be **18 or older**. Someone reports that a 16-year-old signed up.

A developer changes `age >= 16` to `age >= 17`. The test for age 16 now passes. Reprova also tests age 17 and finds that **a 17-year-old can still register**.

Changing the rule to `age >= 18` blocks both underage signups and lets an 18-year-old in.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/signup-summary.png">
  <img src="docs/images/signup.gif" alt="The first fix blocks age 16 but allows age 17. The second blocks both and still allows age 18." width="100%">
</picture>

<details>
<summary>See the CLI output and try both fixes</summary>

The [original function](docs/examples/signup/signup.py) allows anyone aged 16 or older. The [case file](docs/examples/signup/case.json) defines the expected results for ages 16, 17 and 18. Reprova runs those same three checks against the original code and each patch.

With [Reprova installed](#quickstart) and Docker running, run these commands from the root of a Reprova checkout.

```sh
cd docs/examples/signup
reprova verify --case case.json --patch partial.diff
reprova verify --case case.json --patch correct.diff
```

**[First fix](docs/examples/signup/partial.diff) · `age >= 17`** — The row `block_age_17` fails. Reprova reports `PARTIAL_FIX` and exits with code 1.

![First fix allows a 17-year-old to register, so Reprova requests changes](docs/images/signup-partial.png)

**[Second fix](docs/examples/signup/correct.diff) · `age >= 18`** — All three rows pass. Reprova reports `VERIFIED_FOR_SCOPE` and exits with code 0.

![Corrected fix passes the checks at ages 16, 17 and 18](docs/images/signup-correct.png)

The animation summarizes two Docker runs with Reprova CLI 0.1.0a1. The terminal captures highlight age 17 and omit local report paths.

</details>

## Quickstart

**Reprova CLI 1.0.0** · [1.x interfaces and support](docs/Compatibility.md) · [Release notes](docs/Release-1.0.md)

Use Python 3.12+, Git and Docker with Linux containers. Install in a fresh virtual environment.

```sh
python -m pip install "reprova-cli==1.0.0"
reprova --version
reprova --help
```

To install from a checkout, use `python -m pip install .`. For development, run `uv sync --locked` followed by `uv run reprova --version`. The distribution is **`reprova-cli`** and the executable is **`reprova`**. A different project owns the PyPI name `reprova`.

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

Automatic discovery targets Python and remains advisory. Reviewed cases support the following runners. Use [multi-language suites](docs/Compatibility.md#multi-language-suites) to check several repairs with one command.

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

[Method and raw results](benchmarks/routes/README.md) · [Comparison with pytest and Hypothesis](benchmarks/breadth/README.md) · [Incomplete fixes after green CI](benchmarks/natural/README.md) · [Release readiness](docs/Readiness.md)

## Get help and contribute

- [Open an issue](https://github.com/priy-anshugupta/Reprova/issues/new/choose) for setup help, a bug, agent feedback, a documentation correction or a feature request.
- [Report a missed fix or false alarm](https://github.com/priy-anshugupta/Reprova/issues/new?template=verification.yml) with a small input, the expected result and what Reprova reported.
- [Report a vulnerability privately](https://github.com/priy-anshugupta/Reprova/security/advisories/new). Keep secrets, private code and full reports out of public issues. See the [security policy](SECURITY.md).
- [Read the contribution guide](CONTRIBUTING.md) to run a comparison locally and prepare a pull request.

## Development

From a source checkout with [uv](https://docs.astral.sh/uv/) installed, run the local checks.

```sh
uv sync --locked
uv run ruff check src tests benchmarks scripts
uv run ruff format --check src tests benchmarks scripts
uv run pytest -q
uv build
```

[Integration tests](docs/Validation.md#installation-checks) · [Release process](docs/Publishing.md) · [Architecture and trust boundaries](docs/Architecture-review.md) · [Local API and MCP](docs/Local-API.md) · [Open issues](https://github.com/priy-anshugupta/Reprova/issues) · [MIT license](LICENSE)
