# Reprova

**Reproduce a bug, compare a patch, and see exactly which behaviors changed.**

[![Checks](https://github.com/priy-anshugupta/Reprova/actions/workflows/test.yml/badge.svg)](https://github.com/priy-anshugupta/Reprova/actions/workflows/test.yml)
[![Python 3.12](https://img.shields.io/badge/coordinator-Python%203.12-3776AB)](pyproject.toml)
[![Local preview](https://img.shields.io/badge/status-local%20preview-08786c)](docs/Validation.md)

[Quickstart](#quickstart) · [Supported languages](#supported-languages) · [CLI guide](docs/CLI.md) · [Historical issues](benchmarks/phase2/README.md) · [Validation](docs/Validation.md)

Reprova is a local command-line tool for reviewing patches written by developers or coding agents. Give it a small set of files, the reported symptom, and the behavior you want to protect. It runs the same checks three times on the original code and three times on the patch, then saves an HTML report and replayable evidence.

## A fix that passes the example can still break the cart

A cart starts at 1,000. Coupon A saves 100 and B saves 50. Each code should count once. A developer fixes the double discount by applying only the first coupon.

| Input | Expected | Original | First coupon only | Correct fix |
| --- | ---: | ---: | --- | ---: |
| A, A | 900 | 800 | 900 · symptom fixed | 900 |
| A, B | 850 | 850 | 900 · regression | 850 |
| A, B, A | 850 | 750 | 900 · incomplete fix | 850 |

Reprova returns `CHANGES_REQUIRED` for the first patch. The report shows the new regression and the remaining failure separately. [Rejected patch](docs/examples/reports/coupon-review.html) · [Accepted patch](docs/examples/reports/coupon-fixed.html). Open the HTML files locally after cloning.

## Quickstart

Install [uv](https://docs.astral.sh/uv/), Git, and Docker with Linux containers. The project pins Python 3.12. The first setup downloads packages and builds the runner. The demo needs no model, API key, or GitHub account.

```sh
git clone https://github.com/priy-anshugupta/Reprova.git
cd Reprova
uv sync --locked
docker build -t reprova-runner:local runner
uv run reprova doctor
uv run reprova demo coupons --change correct
```

Expect `VERIFIED_FOR_SCOPE` and a path to `report.html`. Now try the first-coupon patch.

```sh
uv run reprova demo coupons --change first-only
```

This command intentionally exits with code 1. Open the printed report path or run `uv run reprova history --name coupons` to find both reviews.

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
docker build -t reprova-node:local runner/node
docker build -t reprova-go:local runner/go
docker build -t reprova-java:local runner/java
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
uv run ruff check src tests benchmarks
uv run ruff format --check src tests benchmarks
uv run pytest -q
uv build --wheel
```

See [integration setup](docs/Validation.md#installation-checks) for the Docker, language, dependency, and MCP suites.

**Use reviewed code and trusted runner images.** Docker trials disable networking and use a read-only case mount with resource limits. Containers share a kernel. The Python `--trusted-local` option runs code directly as your user. Review exported evidence for sensitive data before sharing it.
