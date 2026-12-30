# Reprova

**Reproduce a bug, compare a patch, and see exactly which behaviors changed.**

Have three concrete examples of a bug, a working input and a missed edge case? Run `reprova verify --base main --head HEAD --issue bug.md --rule examples`. See [the expected report format](docs/Requirements.md) and [stateful setup and dependency images](docs/Automatic-review.md#finding-a-public-call-that-reaches-the-change).

Automatic Python review can now follow callers from a changed helper back to a public API and try inputs from earlier tests. [See how discovery works](docs/Automatic-review.md#finding-a-public-call-that-reaches-the-change) and [where it still misses changes](benchmarks/routes/README.md).

Try the [requirements walkthrough](docs/Requirements.md) to catch a fix that handles one example but misses a related input. Start with `reprova requirements --issue bug.md` and inspect the proposed outputs. An optional local model can interpret the wording. [See the results on 130 PRs and the comparison with pytest and Hypothesis](benchmarks/breadth/README.md).

In a Python checkout, try `reprova verify --pr 123` with an open GitHub PR number. Without a tracked case, Reprova looks for an earlier linked issue, generates [independent probes](docs/Automatic-review.md) and shows the changed lines each call reached. It needs an approved specification to verify a fix. Use `reprova verify --base main --head HEAD --issue bug.md` to compare local commits with your original report.

[![Checks](https://github.com/priy-anshugupta/Reprova/actions/workflows/test.yml/badge.svg)](https://github.com/priy-anshugupta/Reprova/actions/workflows/test.yml)
[![Python 3.12](https://img.shields.io/badge/coordinator-Python%203.12-3776AB)](pyproject.toml)
[![Alpha](https://img.shields.io/badge/status-alpha-08786c)](docs/Readiness.md)

[Quickstart](#quickstart) · [Supported languages](#supported-languages) · [CLI guide](docs/CLI.md) · [Historical issues](benchmarks/phase2/README.md) · [Validation](docs/Validation.md)

Reprova is a local command-line tool for reviewing patches written by developers or coding agents. Give it a small set of files, the reported symptom, and the behavior you want to protect. It runs the same checks three times on the original code and three times on the patch, then saves an HTML report and replayable evidence.

**A patch can pass its author's test and still miss part of the rule.** In the [agent-assisted review](docs/examples/reports/agent-review.html), the author's duplicate-coupon test turns green. Repeating a different coupon still produces the wrong price. [Compare three fixes](docs/examples/reports/patch-comparison.html) to see the exact input that separates them. Open the HTML files locally.

[Review mixed commits, investigate an issue and export a regression test](docs/Review.md) · [Research and upgrade decisions](IMPROVEMENT.md)

[Try the independent review exercise](docs/Independent-test.md) · [Two real fixes after green CI](benchmarks/natural/README.md) · [MIT license](LICENSE)

## A fix that passes the example can still break the cart

A cart starts at 1,000. Coupon A saves 100 and B saves 50. Each code should count once. A developer fixes the double discount by applying only the first coupon.

| Input | Expected | Original | First coupon only | Correct fix |
| --- | ---: | ---: | --- | ---: |
| A, A | 900 | 800 | 900 · symptom fixed | 900 |
| A, B | 850 | 850 | 900 · regression | 850 |
| A, B, A | 850 | 750 | 900 · incomplete fix | 850 |

Reprova returns `CHANGES_REQUIRED` for the first patch. The report shows the new regression and the remaining failure separately. [Rejected patch](docs/examples/reports/coupon-review.html) · [Accepted patch](docs/examples/reports/coupon-fixed.html). Open the HTML files locally after cloning.

## Quickstart

Install [uv](https://docs.astral.sh/uv/), Git and Docker with Linux containers. Python 3.12 is the tested version. For the alpha release use `uv tool install "reprova-cli==0.1.0a1"`. The PyPI distribution called `reprova` is a different project. To try a reviewed source checkout, run the following from its root.

```sh
uv tool install .
reprova demo --change correct
reprova demo --change first-only
reprova report
```

The demo builds a missing Python runner from the installed package. Initial setup needs network access. The tests run offline without a model or API key. The first fix passes. The second deliberately exits 1 because it breaks valid coupon combinations. Open the path printed by `reprova report` to see why.

## Review your first fix

Start in your own Git project with the original bug committed. The wizard asks for a public Python function, an observed failure, a working example and an optional related input. It reads source without importing it.

```sh
reprova init --auto
reprova reproduce
# Edit the tracked production file to fix the bug.
reprova verify
reprova report
```

With `--auto`, review the suggested examples and results before accepting them. For an existing case run `reprova challenge --auto` to preview extra checks. Automatic suggestions require no model. Plain `verify` checks tracked edits against HEAD. It excludes untracked files and blocks changes outside the declared production files. For committed changes or pull requests that include tests, use `reprova review --base main --head HEAD` or `reprova review --pr 123 --fetch`. Read the [walkthrough](docs/CLI.md#start-in-your-own-project) for exact inputs, the [package guide](PACKAGE.md) for setup and the [release checklist](docs/Readiness.md) for current limitations.

## Supported languages

Each case uses one language and framework. Build the base runner above, then build only the extra profiles you need.

| Language | Test frameworks | Runner | Example case |
| --- | --- | --- | --- |
| Python | pytest | Base | [Keyword arguments](docs/examples/keyword/case.json) |
| TypeScript | Vitest, Jest, Node Test | Node | [Typed function](docs/examples/languages/typescript/case.json) |
| JavaScript | Node Test, Jest, Vitest | Node | [Named export](docs/examples/languages/javascript/case.json) |
| Go | `go test` | Go | [Package function](docs/examples/languages/go/case.json) |
| Java | JUnit Jupiter | Java | [Static method](docs/examples/languages/java/case.json) |

```sh
reprova setup --language javascript
reprova setup --language go
reprova setup --language java
```

The [language guide](docs/Languages.md) covers test selection, supported call shapes, and TypeScript strict mode. For projects with packages, [prepare a dependency image](docs/Dependencies.md) from an npm lockfile, Go modules, a flat Maven POM, or a Gradle lockfile. Complex builds and custom build scripts require additional setup.

## Review a patch

Try the [TypeScript billing case](docs/examples/languages/typescript/case.json) with the Node runner. The original function returns 10 when the bill is 10 and the fee is 2.

```sh
uv run reprova reproduce --case docs/examples/languages/typescript/case.json
uv run reprova verify --case docs/examples/languages/typescript/case.json --patch docs/examples/languages/typescript/correct.diff
```

Replace `correct.diff` with `partial.diff` to see a change that fixes only the reported amount. For your own project, [write a JSON or TOML case](docs/CLI.md#describe-your-own-case) listing the files to include and the production files the patch may edit. Use existing tests or declare calls with expected results.

| Check | Question it answers |
| --- | --- |
| Primary | Did the original code produce the reported wrong result? |
| Control | Does a known good example still work on both revisions? |
| Companion | Does the fix cover a related input? |
| Preserve | Did the change break behavior that previously worked? |

A verified patch passed the declared checks in the recorded environment. The result makes no claim about untested behavior. Reprova can withhold a verdict when execution fails, a control breaks, or repeated evidence disagrees.

## Evidence and integrations

- **Replay** · Inspect the local journal under `.reprova/`, export a run, or [replay a review](docs/CLI.md#compare-several-patches) with matching source, patch, and runner.
- **Test strength** · [Screen mutations and explore inputs](docs/Release-guide.md) to find gaps in the checks. Mutation results are advisory.
- **Optional AI drafting** · [Ollama can propose checks](docs/CLI.md#optional-ai-drafting) for review. Built-in search works locally. [CodeAtlas](https://github.com/priy-anshugupta/CodeAtlas) is optional for repository context.
- **Automation** · Use [local HTTP and MCP](docs/Local-API.md) with an approved registry, or [compare Git commits](docs/CLI.md#review-a-git-change) in CI. The included review workflow is a manual template.

## Public pull request pilot

Reprova reproduced **10 reported symptoms in four new Python projects**. Nine proposed revisions passed the scoped examples. On [JMESPath #393](https://github.com/jmespath/jmespath.py/pull/393), three of the PR's own tests confirmed the remaining lexer offset error. Five open PRs were checked against live GitHub metadata. No reviews were posted.

In a separate experiment, three of nine deliberately weakened fixes passed the PR authors’ changed tests. Reprova’s full set of approved examples caught all three. With two examples per fix, one investigator caught two and then three after reshuffling. Two agents caught two both times. Reprova keeps one optional investigator. [See each result](benchmarks/pr_pilot/results.md) or [repeat the study](benchmarks/pr_pilot/README.md).

## Historical validation

Reprova reproduced **25 selected issues across five repositories** and verified their scoped upstream fixes. Five additional deliberately flawed patches each triggered an incomplete-fix finding and a regression. The tests were written with access to the known fixes. Two Go issues share one commit.

[Reproduce the benchmark](benchmarks/phase2/README.md) · [Browse the results](docs/examples/phase2/results.json) · [Open the offline review](docs/examples/phase2/index.html) · [Read the limitations](docs/Validation.md)

## Development

| Directory | Contents |
| --- | --- |
| [src/reprova](src/reprova/) | CLI, verification engine, workers, reports, integrations |
| [runner](runner/) | Docker build contexts for the base and language profiles |
| [tests](tests/) | Unit tests and opt-in integrations |
| [benchmarks](benchmarks/) | Historical reproductions, challenge patches, and retrieval experiments |
| [docs](docs/) | Guides, example cases, and saved reports |

```sh
uv sync --locked
uv run ruff check src tests benchmarks scripts
uv run ruff format --check src tests benchmarks scripts
uv run pytest -q
uv build
```

See [integration setup](docs/Validation.md#installation-checks) for the Docker, language, dependency, and MCP suites.

**Use reviewed code and trusted runner images.** Docker trials disable networking and use a read-only case mount with resource limits. Containers share a kernel. The Python `--trusted-local` option runs code directly as your user. Review exported evidence for sensitive data before sharing it.
