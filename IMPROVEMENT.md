# Reprova improvement plan

**Decision memo · 25 December 2026 · Baseline `5582d18` · Implementation update below**

## Implementation status

**Updated comparison.** On the original 130 development PRs, the current checks reached candidate edits on 58 PRs (44.6%), up from 55. The invalid fraction of additional calls fell from 65.7% to 47.9%. This is a tuned comparison. A fresh independent cohort and external developers remain outstanding.

**Consolidated readiness work.** The planner now filters speculative arguments, reconstructs stateful fixtures, supports pinned local dependency images, and skips unrelated diff paths. Explicit examples and two reviewed packaging policies extend incomplete-fix detection. See [the regression study](benchmarks/readiness/README.md). External testing remains open and PyPI publication remains on hold.

**Fixture support.** Automatic review now reconstructs simple base-test fixtures, nested constructors and shared objects inside the isolated runner. Complex setup and yield fixtures remain unsupported. The prior PR benchmark is unchanged.

**Entry point discovery implemented.** Reprova now traces Python callers, imports and simple method calls in the base revision. [Paired results](benchmarks/routes/README.md) show candidate reach rising from 35 to 55 of 130 earlier PRs and from 6 to 10 of 26 held-out PRs. Automatic discovery alone missed the distinction between the earlier and corrected revisions in both known CI-green cases. Next prioritize object and fixture setup, especially where signature guesses failed. Keep independent requirements and external validation as release criteria.

**Requirements and coverage update.** [Reviewed expected outputs](docs/Requirements.md), incomplete-fix evidence, optional wider sampling, feedback on missed lines, a local requirements agent and parallel advisory execution are implemented. The [130-PR study](benchmarks/breadth/README.md) found a larger bottleneck. Only 35 comparisons reached an edit. Invest next in project-specific entry points, independent correctness labels and [external trials](docs/Independent-test.md). Keep model suggestions review-only. See the [internal architecture review](docs/Architecture-review.md) before release.

**30 December · [54 new PRs with independent issue probes](benchmarks/targeted/README.md)** — Issue-derived tests exposed a repeatable output change and reached the edit on 21/54 PRs. The existing checks did so on 0/54 of the same PRs. Reach on either side improved from 23 to 35 PRs. The combined screen reached 36. Keep the fixed examples alongside the new probes and keep the advisory result separate from verification. Two historical runtime failures remain in the primary denominator. No AI model was involved in the new gain.

**Next validation** — Independently label the intended behavior on the 21 differences before estimating bug detection. Inspect the remaining coverage gaps, especially module-level data changes and unsupported extensions. Expand to more projects and languages before generalizing from the Markdown-heavy sample.

**30 December · [66-PR blind comparison](benchmarks/blind/README.md)** — No independent probe changed from pass to fail or fail to pass. The single local AI selector added 494 seconds and demonstrated no advantage over the rule. Leave selection optional. The follow-up extracted 27 author examples across seven PRs, including 19 that failed before and passed after. These are separate from independent verification.

**[Zero-configuration PR screening](docs/Automatic-review.md)** — Run `reprova verify --pr 123`. Favor the tracked target contract. Otherwise report observed changes and insufficient evidence without approving the patch. The next priority is independent input generation grounded in issue examples and measured changed-line coverage. Do not enable automatic merge approval from the advisory result.

**Validation branch** — [Hosted checks and release fixtures](docs/Readiness.md#hosted-checks-and-local-walkthrough) passed. The [568-file snapshot comparison](docs/Readiness.md#snapshot-measurement) recorded identical file contents with three Git calls instead of 1,136. In a separate [23-file review](benchmarks/natural/README.md#time-for-repeated-trials), three concurrent Docker trials reduced mean elapsed time by 29% on the test machine. Parallel trials are opt-in with `REPROVA_JOBS=3`.

**Field validation update** — [Two retrospective PR comparisons](benchmarks/natural/README.md) reproduced gaps in real earlier revisions with successful CI. Local Docker trials can now run concurrently within each revision. `init --auto` and `challenge --auto` propose extra cases for human review. The distribution name is `reprova-cli` under the [MIT license](LICENSE). The [outside tester exercise](docs/Independent-test.md) is available. Human usability and blind discovery remain unmeasured.

**Pre-publication update** — [Release readiness and architecture review](docs/Readiness.md). The CLI now includes project setup, a tracked-edit comparison, public PR shortcuts and a read-only Actions template. The second Python trial reverses test order. Generated comparisons check nested JSON types. [Nine Docker cases](docs/examples/release-v2.jsonl) passed the release checks including the previously omitted first-code shortcut. PyPI publishing remains disabled.

The [review guide](docs/Review.md) covers the new commands. The baseline experiments and proposed evaluation below describe the reasoning behind the work.

| Work | Status |
| --- | --- |
| Mixed commits | `review` and `ci --mixed` support a scoped comparison. The planner identified 21 eligible inventories across 24 commits. The python-semver #484 Docker review ran independent checks and two selected head tests separately. |
| Second examples | `challenge` supports five explicit rules. Repeating the previously untested coupon first caught the shortcut in **one** additional check. |
| Optional investigation agent | A local Qwen 3 1.7B run selected the repeat rule on an explicit coupon issue. The reviewer approved the example in a controlled demo. [Open the result](docs/examples/reports/agent-review.html). A single demonstration cannot establish a gain over model-free selection. |
| Test export, comparison and history | `export-test`, `compare`, `remember` and grouped HTML findings are implemented. [Open the comparison](docs/examples/reports/patch-comparison.html). |
| [Public PR pilot](benchmarks/pr_pilot/results.md) | Reproduced 10/10 symptoms in four new Python projects. Five open PRs received live read-only checks. Nine revisions passed the scoped examples. The remaining lexer defect also failed three of the PR's own tests. |
| [Second agent experiment](benchmarks/pr_pilot/README.md) | Implemented an independent reviewer for the benchmark. A second role improved check selection in only one of two orderings. Keep one optional investigator in the product. |
| Still open | Independent maintainer interviews, blinded evaluation of naturally occurring incomplete fixes, provider comparisons and authorized live check publication. Automatic repair remains deferred. |

Build the review step a maintainer needs **after a bug fix passes CI**. Show the smallest confirmed example you found where the fix still violates the reported rule, explain where that rule came from, and give the maintainer a test they can keep.

**Next release target** — Accept a typical fix that includes tests, check one approved behavior beyond the reported example, and show any remaining failure directly in the review. Start with Python libraries using pytest. Keep the existing five-language verification path working.

| Decision | Why now |
| --- | --- |
| Support commits that change both code and tests | All 24 full upstream diffs in the local sample hit the current path restriction. |
| Suggest a second example before reading the fix | Three extra checks caught a shortcut that passed all five demo checks. |
| Keep one optional AI assistant | The pilot tested selection among approved examples. Whether the investigator can derive the right rule from a new issue and save reviewer time remains open. |

[Local experiments](#local-experiments) · [Research](#research) · [Product design](#product-design) · [Build order](#build-order) · [AI decision](#ai-decision) · [Validation](#validation) · [Reproduction](#reproduction)

## Why would someone install this?

Imagine a maintainer reviewing a pull request that fixes duplicate coupons. The author added a test. CI is green. The maintainer has three questions.

1. Does the new test actually demonstrate the reported bug on the old version?
2. Does the fix handle a second valid example of the **same rule**?
3. Did the change break an example that worked before?

A maintainer can answer all three with pytest and two checkouts. Reprova earns its place if it finds a missed case with less effort, distinguishes an incomplete fix from a new regression, and lets another developer reproduce the result. The strongest test of demand is whether a maintainer **keeps the generated test and uses Reprova again**.

Start with small, deterministic APIs such as parsers, validators, pricing functions and data transformations. An issue often contains an input, an expected result and a rule that extends to nearby cases. For a one-line fix with exhaustive existing tests, ordinary CI may already be enough. For a visual defect, a flaky distributed workflow or an underspecified redesign, this version should say what it cannot establish.

**What would change the plan?** If maintainers already find the same failures as quickly with their normal tools, focus on exporting and replaying the evidence as a lightweight CI utility. If they spend more time specifying rules than writing a regression test, simplify intake before adding more automation.

## Local experiments

### 1. Can Reprova review the original commits in its own benchmark?

I checked the [pinned history](benchmarks/phase2/sources.json) against the actual [diff reader and patch gate](src/reprova/trees.py). The 25 issues contain 24 distinct fixes because two Go issues share one commit. **All 24 complete diffs were blocked** under their existing production allowlists. Every fix also changed a test or fixture. For all 24, applying just the declared production diff reproduced the corresponding head file bytes exactly.

| Other paths in the upstream commit | Fixes | Proposed handling |
| --- | ---: | --- |
| Tests or fixtures only | 17 | Isolate author tests. Keep independent checks frozen. |
| Tests plus docs or changelog | 4 | Also identify and disclose reviewed non-executable files. |
| Broader changes | 3 | Require an explicit scope or environment decision. |
| **Total** | **24** | **21 candidates for a simpler intake path** |

The three exceptions matter. `python-515` changed CI and dependencies, `typescript-3129` moved a helper and edited callers, and `typescript-3730` changed package files and several functions. Treating every extra path as harmless would hide real work.

**The 21/24 figure describes changed paths only.** This experiment used Git and patch application. It ran no upstream code. Files classified by name can still affect runtime. These fixes were selected for small snapshots. The [historical benchmark](benchmarks/phase2/README.md) deliberately tests targeted diffs and remains valid for that purpose. The experiment measures the gap between those inputs and an ordinary commit.

### 2. Can an incomplete fix pass Reprova itself?

I constructed a new patch for the [coupon demo](src/reprova/demo.py). It removes later copies of the first coupon but leaves duplicates of other coupons untouched. It fixes `A,A`, preserves `A,B` and even fixes `A,B,A`. I compared it with the two valid implementations already in the demo.

| Same three patches, different checks | Incomplete patch | Correct via `set` | Correct via `dict.fromkeys` |
| --- | --- | --- | --- |
| 5 default checks | Verified for scope | Verified for scope | Verified for scope |
| 8 checks after repeating items in `A,B` | 1 partial-fix finding | Verified for scope | Verified for scope |
| 32 checks including the finite matrix | 10 partial-fix findings | Verified for scope | Verified for scope |

The critical input was **`[A, B, B]`**. The expected total was **850**. Both the original and incomplete patch returned **800**. The reported example was fixed, yet the same requirement remained broken elsewhere. A review looking only for newly broken behavior would miss it. The ten matrix failures are examples of the same problem.

The [existing expansion rule](src/reprova/analysis.py) found the failure with three extra checks. No model was involved. The [matrix](benchmarks/coupons.json) confirmed that all shorter sequences passed. The cheap expansion alone cannot establish minimality.

These nine comparisons used the bundled Python demo, three fresh local worker runs per revision and a temporary journal. Docker was unavailable. This is a constructed example with a known rule, outside the independent evaluation. It demonstrates a capability and a gap in the default experience. It gives no estimate of real-world accuracy.

## Research

### What the evidence supports

- **Review effort is a plausible problem.** In the [2025 Stack Overflow survey](https://survey.stackoverflow.co/2025/ai), 66% of respondents to the frustration question cited nearly correct AI output. In the [2026 survey](https://survey.stackoverflow.co/2026/ai), 48% indicated trust when they could easily validate answers. Neither survey establishes demand for Reprova.
- **Run available developer tests first.** [Wang et al.](https://arxiv.org/abs/2503.15223) studied three repair tools on SWE-bench Verified. They found that 7.8% of all studied patches were counted as correct despite failing developer tests. They also found behavioral differences between plausible and reference patches. A difference alone cannot identify which implementation satisfies the requirement.
- **A test that turns green can still be weak.** [CoHarden](https://arxiv.org/abs/2607.19843) studies reproduction tests that admit plausible wrong fixes. A separate [mutation-guided study](https://arxiv.org/abs/2604.01518) found surviving variants on 77% of SWE-bench Verified instances. The latter uses a reference solution, which a live PR reviewer typically lacks. Use survivors to suggest questions. Only confirmed failures on the submitted code should count against it.

These are surveys and benchmark studies, including preprints. Their percentages do not predict Reprova’s detection rate.

### What other tools already do

The comparisons below use published documentation and papers. I did not run a competitive benchmark.

| Alternative | Existing capability | Consequence for Reprova |
| --- | --- | --- |
| [Spectra](https://github.com/Aashutosh-Mahajan/Spectra) and [GitHub Copilot review](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/code-review) | Repository analysis and PR review suggestions | Let reviewers keep those tools. Give them executable evidence for a specific issue. |
| [trustbut](https://github.com/isAlmogK/trustbut) | Checks whether changed tests fail on the original code and reports weakened tests | Support author-test checks as a baseline. Show which requirement those tests left uncovered. |
| [CounterPatch](https://github.com/kirilkirkov/counterpatch#how-it-works) | Generates inputs, compares revisions, confirms differences, shrinks examples and writes pytest reproducers | Its documented comparison ignores fail/fail cases. Look for an approved companion case that still fails after the primary example passes. |
| [ReProAgent](https://github.com/iSEngLab/ReProAgent), [ReproAgent](https://github.com/kyy-logs/ReproAgent) and [SWT-Bench](https://swtbench.com/) | Issue-to-test generation, execution feedback, replay or evaluation of reproduction tests | Measure how many plausible bad fixes the generated test rejects, alongside reproduction success. |
| [Attest](https://github.com/Master07/attest) | Exercises a running UI against an approved requirement, a fix and a deliberately wrong fix, with a verifiable receipt | Independent verification and wrong-fix challenges already exist. Its reported held-out misses illustrate the cost of leaving a path unspecified. |
| [Hypothesis](https://hypothesis.readthedocs.io/en/latest/tutorial/replaying-failures.html) | Saves and replays failing examples | Reuse established input generation where practical. Add requirement history and evidence across revisions. |
| [TestGRAD](https://arxiv.org/abs/2610.10242) and [RETRACE](https://arxiv.org/abs/2608.08950) | Research on distinguishing candidate patches and independently checking alignment with an issue | Patch ranking and independent agents are established ideas. Require concrete evidence before recommending a candidate. |

**Position to test** — “Your fix passes the reported example. Here is the other input that still breaks the same rule, why that input is valid, and the test to keep.” This is narrower and easier to demonstrate than a claim of unique AI verification.

## Product design

A maintainer can start from a local branch and a bug report. The following example assumes a local Ollama model, an approved Python file and a fresh output path. Use the actual finding ID printed by the review.

```sh
reprova review --base main --head HEAD --interactive --issue issue.md --file cart.py --model qwen3:1.7b --out proposed.json
reprova export-test RUN_ID --check repeat_1 --out test_coupon_repeat.py
```

> **Changes required · Incomplete fix**
>
> The original example `[A, A]` now returns 900. Repeating the second coupon in `[A, B]` still gives an extra discount.
>
> | Input | Expected | Original | Patch | Meaning |
> | --- | ---: | ---: | ---: | --- |
> | A, A | 900 | 800 | 900 | Reported symptom fixed |
> | A, B | 850 | 850 | 850 | Existing behavior preserved |
> | A, B, B | 850 | 800 | 800 | Same rule still violated |
>
> **Why this test applies** — The issue says each code counts once. The approved rule allows repeating any existing code without changing the total. The failure repeated three times on each revision.
>
> **Scope** — Coupon calculation only. Open the evidence, replay the comparison or export the failing pytest.

Show this detail locally. Keep shared summaries free of raw inputs and logs by default.

### The key upgrade is choosing the next example

For each behavior, record the source of the rule, the allowed inputs, the expected outcome or relation, and who approved it. Reuse the existing primary, control, preserve and companion roles. A candidate result, a model guess or a majority vote among patches cannot establish the expected behavior.

| Evidence available | What Reprova should do |
| --- | --- |
| Explicit example in an issue or an approved existing test | Verify the precise symptom. Show the source next to the assertion. |
| Confirmed rule such as “each code counts once” | Expand a known passing input by repeating each distinct item. Prefer examples exercising a different position or value. |
| Two plausible interpretations | Ask one concrete question that distinguishes them. For example, “Should a second, different coupon also reduce the total?” Save the answer against the issue and source revision. |
| New behavior with no approved expectation | Show the observed difference for review. Withhold a correctness claim for that behavior. |
| No reliable control or unstable execution | Show the failed stage and a way to resolve it. Never report an unexecuted check as passed. |

For a second demo, use [python-semver issue 484](https://github.com/python-semver/python-semver/issues/484) from the [existing fixtures](benchmarks/phase2/cases.py). The reported behavior involves incrementing `rc3` to `rc4`. A second example crosses a digit boundary, `rc9` to `rc10`. A preservation check protects dotted `rc.3` to `rc.4`. This forces a useful generalization beyond coupon lists. The current fixture uses a handwritten pytest around a class API. Keep it as a development example, separate from unseen evaluation cases.

## Build order

Each stage has a release check. The order reflects dependencies and the two local experiments.

### P0.1 — Handle ordinary mixed commits

**Change** [`trees.py`](src/reprova/trees.py), [`ci.py`](src/reprova/ci.py), [`engine.py`](src/reprova/engine.py) and [`cli.py`](src/reprova/cli.py). Add a review planner in front of the existing strict patch gate. Keep direct `verify` behavior compatible.

1. Pin base and head. Record every changed path, status and blob identity. Keep candidate data outside the first test-author context. Show an explicit plan before execution.
2. **Independent checks** use the approved base inventory and frozen test bytes against base and declared production edits. Record both the full diff identity and the exact subset tested. Verify the resulting production blobs against the head. Label the result as scoped.
3. **Author tests** get a separate result. Where supported, run the same reviewed head tests on both production versions. Show whether a test reaches the intended assertion on the old code and passes on the patch. A test passing on both may protect existing behavior. Import errors, changed fixtures and missing APIs require separate diagnoses.
4. Account for excluded docs and fixtures. Stop automatic approval on unclassified runtime files, changed build configuration, test hooks, dependency changes, unsupported moves or a stale head. Never silently drop a path. Keep full-project CI visible as a separate result.

**Release check** — Reconstruct all 24 path inventories. Produce explicit plans for the 17 test-only extras and four with documentation. Route the other three to manual scope review. Exercise at least one real Python mixed commit end to end in a prepared container, plus synthetic cases for a changed fixture, a deleted assertion and a moved head. Report actual executions separately from plans. The existing [validation limits](docs/Validation.md) still apply to untrusted code and live GitHub publication.

### P0.2 — Make a second example routine

**Change** [`intake.py`](src/reprova/intake.py), [`analysis.py`](src/reprova/analysis.py), [`properties.py`](src/reprova/properties.py) and [`followup.py`](src/reprova/followup.py).

- Start with an existing test or explicit example. Suggest one supported rule, show the concrete extra inputs and request approval when needed. Never assume order or duplicates are irrelevant to every list.
- Try a small set of distinct inputs first. Reuse repeat and permutation, then add approved numeric boundaries and string-format variants. Prefer a cheap challenge over enumerating every combination.
- Freeze approved checks before opening the candidate. Keep later patch-aware exploration under a new seal linked to the original result. Test any new finding on the real patch. A surviving mutation is a lead, never grounds for rejection.
- Group equivalent failures by requirement and outcome. Show one short example and the number of other failures. State the search bounds and distinguish “shortest found” from exhaustive minimality.

**First selection algorithm** — For a confirmed repeat rule, list the distinct items that have already appeared twice in a test. Pick a passing seed containing an item missing from that list. Repeat that item first, skip existing inputs and stop at the configured check budget. In the demo, `A` already repeats in `A,A` and `A,B,A`. Only `B` lacks a duplicate. Appending it to `A,B` gives the decisive example immediately. Compare this proposed ordering against the existing full expansion on unseen cases.

**Release check** — The eight-check fixture catches the first-code shortcut and accepts both valid alternatives. An order-sensitive function gets no unapproved permutation rule. A case with conflicting expected values requests clarification. A follow-up cannot overwrite the initial review. Verify the semver example through a reviewed existing test before extending model-generated call support.

### P0.3 — Leave behind a test a developer can keep

**Change** [`domain.py`](src/reprova/domain.py), [`report.html`](src/reprova/report.html) and the [bundle exporter](src/reprova/engine.py). Reprova already emits `test.patch` for generated checks. Add selection of a single finding, a descriptive test name and a normal pytest file that runs without Reprova. Link existing test nodes instead of copying incomplete fixture dependencies.

**Release check** — Run the exported test with plain pytest in a clean project. A partial-fix example fails on the original and incomplete versions and passes on both valid versions. A regression example passes on the original and fails on the regressing version. Preserve expected failure reasons and never overwrite the developer’s files by default.

### P1 and later — Where the earlier ideas fit

| Earlier idea | Decision and dependency |
| --- | --- |
| One-command GitHub PR verification | After local mixed commits, resolve a PR to exact commits and show a read-only summary. Validate against a live opt-in PR before claiming support. |
| Autonomous investigation, reproduction and natural-language intake | Pilot one optional assistant after the no-model flow works. Use the issue, approved base context and bounded retry described below. |
| AI counterexample discovery | Ship approved deterministic challenges first. Test AI only on rules the built-in methods miss. |
| Patch Battle | Extend the [gallery](src/reprova/gallery.py) with the first input distinguishing two fixes under identical checks. Allow a tie. When intent is missing, ask the reviewer. |
| Interactive dashboard and explanations | Improve the existing offline report first. Lead with the decisive example, changed scope and replay action. Build a separate dashboard only if repeated reviews demand it. |
| Repository memory, previously called Bug DNA | Reuse approved regression tests and their source requirements. Suggest reruns on relevant edits. Revalidate stale rules and keep raw inputs local. |
| Root cause investigation | Use [impact analysis](src/reprova/impact.py) to identify related code. Label unconfirmed causes as hypotheses. |
| Autonomous repair loop | Defer. Let an external coding agent request another registered review through [MCP](docs/Local-API.md). Preserve prior failures and reserve unseen checks for final evaluation. |

## AI decision

**Keep verification model-free. Use one optional assistant to propose checks.** The hard language task is translating an issue into a justified, executable requirement. Git operations, test generation from typed inputs, execution, reduction, comparison and scoring already have predictable implementations.

[Google Research’s study of 180 agent configurations](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/) found that the effect of extra agents depends on how easily the work can be split. Reprova’s first review is mostly sequential. A rule must be settled before its test can be trusted. Parallel execution of independent trials does not require several reasoning agents.

The [local selection experiment](benchmarks/pr_pilot/results.md) gave each method two choices among six checks. On nine deliberately weakened patches, the investigator caught six in both orders. Adding an independent reviewer caught seven in the first order and six after reshuffling, with twice the model calls. Asking the investigator to reconsider caught six both times. The reviewer alone varied from five to seven. The evidence is too sensitive to option order to justify making a second role standard.

Run all approved checks when they are cheap. All six together caught all nine by design. The benchmark required each weakened patch to fail at least one companion. The public PRs and these synthetic edits serve different purposes. The public PR results test the review workflow. The weakened patches test selection under a budget. Neither establishes the rate of false objections or improvement over existing CI.

### Where extra checks helped

The [PR authors’ changed tests](benchmarks/pr_pilot/results.md#what-did-the-authors-tests-already-catch) caught six of nine local partial fixes. The three survivors were all from more-itertools. One investigator detected two of these in the first ordering and all three in the second. Two agents caught two in either ordering. The first-round gain on #1408 added no coverage beyond the author's changed tests.

| Real PR used as a starting point | Example the local partial fix passed | Extra example that exposed the local edit |
| --- | --- | --- |
| [Running mean #1397](https://github.com/more-itertools/more-itertools/pull/1397) | Window size one preserved `[1e16, 1.0]`. | Negate the first value. The local edit lost its sign. |
| [Weighted sample #1413](https://github.com/more-itertools/more-itertools/pull/1413) | Requesting one item from an empty population returned `[]`. | Request two in non-strict mode. The local edit raised `IndexError`. |
| [Replacement windows #1368](https://github.com/more-itertools/more-itertools/pull/1368) | A two-item window over empty input returned `[]`. | Use a three-item window. The local edit invented a `None` element. |

The submitted PRs passed those examples. The failures above came from our local variants. Prioritize varying one meaningful input at a time when the requirement supports it. Show which additional check detected something the author's selected tests missed. Revisit the agent count on independently labeled changes that pass the complete project suite.

| Stage | Proposed responsibility | Boundary |
| --- | --- | --- |
| Read the issue | Use [existing search and Ollama drafting](src/reprova/draft.py) to locate the relevant public function and supporting example. | Only approved pre-fix context. Exclude the candidate, repair transcript, future comments and hidden labels. Record supplied context and its origin. |
| Propose a rule | Return a structured check, source excerpt location, valid input range and one discriminating example or clarification. | The maintainer confirms inferred intent. The coordinator validates arguments and compiles tests. No arbitrary model-written commands. |
| Reproduce | Allow one correction for an invalid call or setup mismatch using base-only feedback. | Never change the expected value just to make the test fail. Stop on ambiguous requirements or budget exhaustion. |
| Judge and explain | [Scoring](src/reprova/scoring.py) assigns the verdict. Render evidence directly from recorded rows. | No AI vote, confidence percentage or model dependency during replay. |

Keep built-in retrieval as the default. In the [local CodeAtlas study](docs/CodeAtlas-evaluation.md), revised lexical and hybrid search each located the target file in 7/7 tuned queries, versus 4/7 for CodeAtlas alone. That small retested sample measures file hits. Compare useful checks per minute on unfamiliar issues before changing providers.

Consider a second, isolated assistant only if failure analysis shows that the first repeatedly misses a distinct class of requirements. Give both designs the same total budget and test on the same hidden cases. Two agents sharing the repair transcript would defeat the independence goal.

## Validation

### Test the need before scaling

1. **Observe five maintainers** reviewing recent fixes in their own repositories. Ask them to show the last almost-correct fix that passed CI, how they caught it, and the test they eventually kept. Record setup time and the points where they leave their normal workflow.
2. **Compare workflows** on comparable unfamiliar changes, alternating which workflow comes first. Give reviewers their normal CI and coding assistant in both conditions. Add Reprova in one. Measure time to a correct decision, false objections, clarifications, test adoption and voluntary reuse on a second PR. Avoid showing one reviewer the answer to the same bug twice.
3. **Pilot decision** — As a proposed internal target, continue investing in a standalone interface if at least three of five maintainers voluntarily reuse it and median active review time improves without more incorrect decisions. If they only keep the exported tests, prioritize a CLI or editor action. A five-person pilot is too small to estimate market demand.

### Compare against strong alternatives

Reuse the [paired study implementation](src/reprova/study.py). Start with ten unfamiliar Python issues. For each, find a plausible incorrect patch and a correct patch that both pass the same documented repository suite. Include a second valid implementation when available. Separate natural failures from authored shortcuts. Keep exclusions and environment failures visible.

| Comparison | Question |
| --- | --- |
| S0 existing CI and S1 genuine author tests | How much does the project already catch? Record missing author tests explicitly. |
| S2 one independent, well-prompted test | Could a developer obtain the same result with one prompt? |
| S3 frozen base checks and approved companions | Does independent comparison catch additional bad fixes? |
| S4 add property search and mutation follow-up | Which extra failures justify the compute? |
| S5 add optional retrieval and impact selection | Does the added context help at the same budget? |

Run a separate matched experiment with no model, one draft, and one assistant allowed a base-feedback retry. Keep issue access and approval rules fixed. Use the PRD ceiling of ten active minutes per comparison and, where a model is used, 12,000 input and 2,000 output tokens total per arm and candidate. Log cost, retries, manual corrections and setup separately. For supported cases also compare plain pytest plus a targeted Hypothesis property and CounterPatch. Label these external comparisons separately.

**Prevent misleading wins.** Two reviewers independently label each patch using documented requirements and private checks. Hide reference fixes and labels from generators. Record disagreements as unscored. Use the same frozen suite for all candidate fixes to an issue. Keep patch-aware follow-ups separate. Use Docker-backed evidence for the scored study. Log the complete diff identity alongside each scoped patch digest.

**Report counts before percentages.** Count a detection only when a reviewer confirms the rejection reason and a clean replay reproduces it. Report missed incorrect patches, correct patches rejected, valid alternatives accepted, blocked runs, unresolved labels, per-issue gains and losses, and time per confirmed additional defect. Keep all assigned eligible patches in denominators. The existing study code reports relevance and replay separately, so also calculate their intersection. A high test count or mutation score alone cannot justify adoption.

**Proposed engineering gate** — Expand the pilot only if the assisted workflow catches at least two additional incorrect patches over the strongest simpler baseline across ten pairs, loses no previously caught case, introduces no false rejection and replays every claimed counterexample. If model-free expansion ties AI, keep AI optional for setup only. Investigate every failure before a larger, repository-disjoint study. Do not advertise pilot outcomes as general accuracy.

## Reproduction

Both experiments use the repository at `5582d18`. From its root, run `uv sync --locked`. Copy either Python block into a temporary script and run it with `uv run --locked python path/to/script.py`. The examples call internal APIs tied to this revision.

<details>
<summary>Check the 24 original diffs and their scoped production blobs</summary>

Use the pinned bare repositories from the [phase 2 setup](benchmarks/phase2/README.md). If missing, `uv run --locked python benchmarks/phase2/fetch.py` downloads the pinned history. The check reads Git objects and applies patches in temporary directories. It runs no upstream tests.

```python
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from reprova.trees import apply, git, revision_diff, Blocked

seen, counts = set(), Counter()
for name, item in json.loads(Path("benchmarks/phase2/sources.json").read_bytes()).items():
    base, head, paths = item["base"], item["fix"], item["paths"]
    key = item["repo"], base, head, tuple(paths)
    if key in seen:
        continue
    seen.add(key)
    repo = Path(".reprova/p2") / item["repo"].replace("/", "-")
    def blobs(sha):
        return {p: git(repo, "cat-file", "blob", f"{sha}:{p}") for p in paths}
    files = blobs(base)
    full = revision_diff(SimpleNamespace(base_sha=base), repo, head)
    try:
        apply(files, full, paths)
        counts["full accepted"] += 1
    except Blocked as err:
        counts[str(err)] += 1
    scoped = git(repo, "diff", "--no-renames", base, head, "--", *paths)
    assert apply(files, scoped, paths) == blobs(head)
    counts["scoped matches"] += 1
    names = git(repo, "diff", "--no-renames", "--name-only", base, head).decode().splitlines()
    extra = set(names) - set(paths)
    tests = {p for p in extra if p.startswith(("test/", "tests/", "src/test/"))
             or p.endswith(("_test.go", "/test.ts"))}
    docs = {p for p in extra if p.startswith(("docs/", "changelog.d/"))}
    others = extra - tests - docs
    group = "broader" if others else "tests+docs" if docs else "tests" if tests else "none"
    counts[group] += 1
    counts["with tests"] += bool(tests)
    print(name, group, len(others))
print(counts)
```

Expected counts are 24 blocks for non-production paths, 24 scoped byte matches, 24 with tests, 17 with only test extras, four with tests and documentation, and three broader changes. The path patterns are specific to this sample. They are unsuitable as a production allowlist.

</details>

<details>
<summary>Compare the three coupon patches under three suites</summary>

Run only with the reviewed built-in demo. The trusted-local backend has no sandbox. Each temporary journal is discarded when the script exits.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
import os
from reprova import demo, engine
from reprova.analysis import expand
from reprova.properties import Domain, enumerate_case

case, files, patches = demo.fixture("coupons")
domain = Domain.model_validate_json(Path("benchmarks/coupons.json").read_bytes())
expanded = enumerate_case(case, domain)
partial = demo.CART.replace(
    "in codes)", "in (codes[:1] + [x for x in codes[1:] if x != codes[0]]))"
)
patches["first-code"] = demo.diff("cart.py", demo.CART, partial)
with TemporaryDirectory() as directory:
    os.environ["REPROVA_HOME"] = directory
    for suite in (case, expand(case, 'distinct', 'repeat'), expanded):
        for name in ("first-code", "correct", "alternative"):
            run = engine.run(suite, files, local=True, patch=patches[name])
            failures = [r for r in run["rows"] if r["finding"]]
            print(len(suite.checks), name, run["decision"], len(failures))
            if failures:
                print(failures[0], run["reductions"])
```

Expected failure counts for the incomplete patch are 0, 1 and 10. Both valid alternatives have zero failures in all three suites.

</details>
