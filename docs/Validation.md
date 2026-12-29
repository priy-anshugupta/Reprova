# Validation and release boundaries

Reprova runs locally on Python 3.12. This record distinguishes executed comparisons from capabilities that still need separate validation. A passing review means the registered rules passed on the reviewed snapshot in the recorded environment.

See the [release readiness record](Readiness.md) for protocol v2, the isolated package checks, pinned Git performance and open release decisions. Earlier reports and studies below retain their original worker identities.

| Area | Verified in this workspace | Remaining limits |
| --- | --- | --- |
| 1. Runner and replay | Windows coordinator, fresh Linux containers, digest validation, controls, history and evidence replay. Complete bundles are staged before publishing them to the journal. | Docker shares a kernel. Machine loss can leave files to reconcile. No claim of safe execution for arbitrary hostile repositories. |
| 2. Reproduction | Reviewed Ollama coupon proposal, clarification binding, import probe, missing intent and bounded correction. | Small synchronous public functions, explicit source inventory and JSON calls. Other languages use the [native profiles](Languages.md). A blind model quality study remains open. |
| 3. Verification | Three runs on each tree, exact source inventory, repeated symptoms, partial fixes and regressions. | The expected behavior still requires a trustworthy specification. Tests execute together within each trial. |
| 4. Impact | Commit and local patch inputs, symbol deltas, import chains, proposed renames, optional follow-up and preservation-only evidence. | Static discovery misses dynamic dispatch. Additions, deletions and file moves outside the approved snapshot are blocked. |
| 5. Additional checks | Finite property enumeration, reduction in a frozen corpus, mutation survivors, reviewed exclusions and separate follow-up runs. | No general state-machine generator. Mutations are screened once and cannot establish correctness. |
| 6. Optional context | Seven title queries with lexical, CodeAtlas and hybrid strategies. Verified fallback behavior and model-free evidence retrieval. | The adapter invokes the local CodeAtlas CLI. File retrieval does not measure test generation. |
| 7. Integrations | MCP stdio client, local HTTP app, idempotent retries, cancellation, event resumption, Git commit comparison, hosted branch checks, offline GitHub check preview and simulated stale or denied publication. | Publishing a check on a live consumer PR remains untested. |
| 8. Evaluation | [Seven parser cases](CodeAtlas-evaluation.md), [two historical modules](../benchmarks/README.md), [deterministic release suite](examples/release-v2.jsonl), evidence gallery and local CLI package. | Independent labels, unfamiliar issue holdouts, comparative generation study and outside maintainer replay are still needed for external claims. |

## Phase 2 historical issue validation

See the [interactive results](examples/phase2/index.html), [pinned source inventory](../benchmarks/phase2/sources.json) and [reproduction instructions](../benchmarks/phase2/README.md). All 25 selected issues reproduced on the first parent of the fix and passed the targeted production patch. Each language contributed five cases from one project. The 25 issues span 24 distinct commits, since one decimal patch covers two issues. Each comparison used three fresh containers per revision.

The additional challenge pairs exercise both incomplete fixes and regressions. Each pair includes an expanded reference run and a deliberately flawed alternative. These runs share a test seal within each pair. They are separate from the count of historical issues.

The TypeScript strict option was added during this campaign. Earlier native runs used the worker before that change. Existing evidence records each worker digest. Fresh comparisons on the new worker produce new seals. The initial Python hash and slice diagnostics, the TypeScript setup issue and the revised challenge test are described in the replay guide.

## Phase 1 engineering checks

All 173 collected tests passed across local runs on Windows with Linux containers. The core suite covered 87 tests, the native runner suite covered 50, and 36 covered Phase 1 changes. Docker Desktop restarted during additional checks. After recovery, a 78-test run passed all 36 Phase 1 checks and 42 native checks. The eight full comparison cases had passed in the 50-test run. The stricter error assertions were also checked separately with eight broken patches and eight runtime exceptions. These totals count each collected test only once.

The wheel installed in a separate Python 3.12 environment. Its CLI checked the Gradle dependency fingerprint and its mutation screen detected the arithmetic change with no unresolved variants. An initial install requires package registry access or a complete local cache. Docker images are built separately with the commands below.

- **Offline dependencies.** The [npm, Go, Maven and Gradle examples](examples/dependencies/index.html) import real packages. Each reproduced a failing baseline and passed its proposed fix in fresh containers with networking disabled. Image preparation requires registry access. A changed Gradle lockfile was rejected until the image was rebuilt.
- **Mutation screening.** On the four native billing examples, changing addition to subtraction produced a failure in every language. The Python suite also checks mutation survivors. The parser filters literal concatenation and comments. It cannot infer every operand type, so compilation failures remain unresolved.
- **Draft proposals.** Local Qwen3 1.7B produced the expected primary, control and companion inputs on the first attempt in Python, JavaScript, TypeScript, Java and Go. These were five translations of one example with explicit values. A reviewer still needs to confirm the specification.
- **Optional CodeAtlas.** Hybrid search with adaptive local evidence returned the operation without provider fallback in six examples (Python keyword arguments, TypeScript and four dependency cases). The dependency manifests stayed out of snippets. The local parser also contributes evidence, so these results do not isolate the effect of CodeAtlas.
- **Search timing.** On a local synthetic query with 80 repetitions across 400 small files, the median of five calls fell from 497 ms to 200 ms. Both returned the same top ten. This comparison focused on repeated terms under variable machine load. It does not predict end-to-end verification time.

## Language adapter checks

On the [four billing examples](Languages.md), all eight combinations of language and framework ran generated calls and separately supplied test files. The base failed the two fee examples and preserved the zero-fee control. The full correction passed three repeated candidate trials. A partial correction missed the companion input, and a syntax error blocked the comparison. A fresh replay and a complete partial-fix comparison were also run for each language with its default framework.

These cases exercise the same small defect across runtimes. They measure adapter behavior, not accuracy on eight independent issues. The pinned CodeAtlas CLI returned hybrid search results without fallback for all four source files.

## Context and drafting checks

The [retrieval audit](examples/atlas/retrieval-audit.json) uses the same seven title queries and pinned files as the earlier evaluation. Built-in and hybrid search each included the expected file seven times. CodeAtlas alone included it four times. The audit records packet digests, coverage warnings, character counts and provider attempts. The optional local AST pass was off for this comparison. A file hit says nothing about whether the operation or its tests appeared in the delivered lines.

With the pinned CodeAtlas CLI, the Prism environment-read case returned the implementation in both Atlas and hybrid context and linked the regression test on both sides of the patch. A separate synthetic billing example used local Qwen3 1.7B and a required keyword-only fee. After checking the three drafted calls against explicit examples, Docker reproduced the primary and companion failures, preserved the control, and verified the correction. A [partial fix](examples/keyword/partial.diff) that special-cased the primary amount failed the companion check. The [general correction](examples/keyword/correct.diff) replayed successfully against the same seal. This is one example, not a model accuracy estimate.

GitHub metadata and check history were read from two live PRs. The final write was simulated locally. [GitHub Actions passed on the public validation branch](Readiness.md#hosted-checks-and-local-walkthrough). A consumer workflow on a live pull request and check publication still need validation with an authorized installation.

The separate [public PR pilot](../benchmarks/pr_pilot/results.md) exercised five open PRs with live metadata checks and five closed PRs using pinned Git objects. Each comparison ran three times per revision in Docker. The [protocol](../benchmarks/pr_pilot/README.md) documents the adapters, independent confirmation of the JMESPath issue and a two-role selection experiment on nine synthetic partial fixes. These examples do not establish a real-world false-positive rate.

## Installation checks

The Windows development suite ran with both optional integrations installed and REPROVA_TEST_DOCKER and REPROVA_TEST_MCP enabled. In the earlier Python-only run, all 87 tests passed in 149.58 seconds. The rebuilt Windows wheel also passed an isolated adaptive search on the billing case. In the earlier Linux packaging run, the installed wheel passed 63 tests in a network-disabled container. The three skipped tests require host Docker access or the optional API. No Docker socket was shared with that container.

~~~powershell
uv sync --locked --all-extras
docker build -t reprova-runner:local runner
foreach ($profile in "node", "go", "java") {
    docker build -t "reprova-$($profile):local" "runner/$profile"
    if ($LASTEXITCODE) { throw "Profile build failed" }
}
foreach ($manager in "npm", "go", "maven", "gradle") {
    uv run --locked reprova prepare --case "docs/examples/dependencies/$manager/case.json" --build
    if ($LASTEXITCODE) { throw "Dependency preparation failed" }
}
$env:REPROVA_TEST_LANGUAGES = "1"
$env:REPROVA_TEST_DEPENDENCIES = "1"
$env:REPROVA_TEST_DOCKER = "1"
$env:REPROVA_TEST_MCP = "1"
uv run --locked --all-extras pytest -q
uv run --locked ruff check src tests benchmarks
uv run --locked ruff format --check src tests benchmarks
uv build --wheel
~~~

## Evidence gallery

- [CodeAtlas comparison table](examples/atlas/index.html) groups runs by verified seal.
- [Verified coupon change](examples/reports/coupon-fixed.html) and [regression](examples/reports/coupon-review.html) show the same rule on different patches.
- [Incomplete fix](examples/reports/haystack-partial.html) shows two ways to bypass constructor validation.
- [Unstable output](examples/reports/unstable.html) demonstrates abstention using changing container hostnames.
- [Unspecified fix behavior](examples/reports/unknown-intent.html) reports only the preserved rules.
- [Property follow-up](examples/reports/followup.html) identifies the smallest confirmed subsequence in the tested domain.

See the [release guide](Release-guide.md) for independent evaluation requirements. Reviewer identities and baseline attestations cannot be inferred from these development fixtures.
