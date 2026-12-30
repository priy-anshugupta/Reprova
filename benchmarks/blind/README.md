# Does an AI selector help on unfamiliar pull requests?

**30 December 2026 · 66 merged PRs · No demonstrated detection gain.** A fixed set of 20 examples per library did not expose a single assertion transition. Both selectors had zero opportunities to beat the other. This round cannot tell us which would find more real defects. It does show the cost of selecting checks when the available pool is poorly targeted.

## What we measured

The [protocol](protocol.md) was committed locally in `d6df340` before collection. The independent probes, selection code and Docker execution path were committed in `fdb166e`. We used only metadata and paths to select PRs. One local Qwen3 1.7B model (Ollama model digest prefix `8f68893c685c`) saw short check descriptions and public PR titles. No candidate tests, diffs, execution results or expected values were sent to it. The title can disclose implementation hints and prior training exposure is unknown. The selector was evaluated without a second reviewer. We did not measure unconstrained AI test writing.

We took the first 22 eligible PRs by creation date per repository. Of 102 merged PRs screened up to those cutoffs, 36 had no matching Python package change. There were 66 different head commits. All 66 original and candidate package trees differed. The sample includes features, performance changes and maintenance. A descriptive title filter in [score.py](score.py) matched 28 possible bug fixes. These are not 66 confirmed bugs, 66 CI survivors or a random sample of all PRs.

Both selectors got the same title-specific shuffle, with the rule taking the two highest token-overlap scores and using that shuffle to resolve ties. All 20 examples ran in each worker. We scored each two-check choice from the same rows to remove timing and environment differences. Shortlists were not executed separately. The model and the rule never selected exactly the same pair. The full selector prompt was frozen before running any package code. A subsequent local-model availability check does not change the selection prompt.

| Snapshot | PRs | Same passing assertion | Same mismatch | Inconclusive | Assertion transitions |
| --- | ---: | ---: | ---: | ---: | ---: |
| [sqlparse](https://github.com/andialbrecht/sqlparse) | 22 | 418 | 22 | 0 | 0 |
| [Python-Markdown](https://github.com/Python-Markdown/markdown) | 22 | 352 | 0 | 88 | 0 |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | 22 | 440 | 0 | 0 | 0 |
| **Total** | **66** | **1,210** | **22** | **88** | **0** |

Each cell counts a paired example once. The 1,320 comparisons required 2,640 individual check outcomes in 132 isolated containers. The primary signal was a change between a pass and an assertion failure. The 28 possible fixes also produced zero transitions. The full pools did not test every affected function. We did not run full upstream CI, measure performance regressions or establish correctness of these PRs.

| Method | Selected pairs of observations | Inconclusive pairs | PRs with a transition | Generation calls |
| --- | ---: | ---: | ---: | ---: |
| Rule | 132 | 11 | 0 | 0 |
| Local investigator | 132 | 7 | 0 | 66 |
| Full pool | 1,320 | 88 | 0 | 0 |

There were zero paired wins, zero losses and 66 ties. The model had no fallback and consumed 14,396 reported prompt plus response tokens and 494.272 seconds of local request time, about 7.49 seconds per PR. That excludes shared Docker execution and includes the first load and machine contention. Fewer unavailable checks did not translate to more detections. This experiment gives no estimate of recall, precision or cost per defect.

## Failures and corrections

- The first snapshot builder classified Markdown's test helper as production. All 22 Markdown comparisons stopped before execution. We retained the [preflight failures and exclusions](evidence/preflight.json), excluded test paths, and reran precisely those pins with unchanged checks and choices.
- In the blind run, four Markdown extensions needed package entry points absent in the unpackaged source tree. They failed to import on both sides of all 22 comparisons. The SQL spacing probe expected no padding despite requesting operator spacing and disagreed on both sides in all 22 cases. No such mismatch is counted as a defect.
- After unblinding we corrected extension qualification and the SQL spacing expectation in the CLI. These corrections do not replace the original pool. A separate [open PR check](evidence/live-final.json) on [Markdown #1771](https://github.com/Python-Markdown/markdown/pull/1771) produced 20 stable examples, with advisory exit 3. The PR touches table rendering. The pool has no dedicated table example, so the screen cannot establish that the PR works. The initial Git fetch timed out. We extended only fetch timeouts and reconfirmed both live revisions.

## Separate follow-up after unblinding

We reran all 44 sqlparse and Markdown pairs with the corrected CLI profiles. Of 880 comparisons, 874 were stable passes, six had the same SQL operator-spacing mismatch on each side and none were inconclusive. Older SQL versions format this operator differently. This is a warning against assuming a version-independent spacing policy. The unchanged dotenv pool was not rerun.

We also added a separate projection of simple assertions from changed test files. It recovered 27 supported examples on seven PRs. Of these, 19 failed on the original and passed on the candidate across six PRs, and eight already passed on both sides. Both revisions ran twice with reversed ordering. For the other 37 changes in the two supported projects, it found no supported new examples. The dotenv project has no author projection. [Post-study evidence](evidence/followup.json)

| Author examples from the PR | Failed before, passed after | Passed both |
| --- | ---: | ---: |
| [sqlparse #854](https://github.com/andialbrecht/sqlparse/pull/854) | 1 | 0 |
| [sqlparse #803](https://github.com/andialbrecht/sqlparse/pull/803) | 1 | 3 |
| [sqlparse #792](https://github.com/andialbrecht/sqlparse/pull/792) | 4 | 2 |
| [Markdown #1766](https://github.com/Python-Markdown/markdown/pull/1766) | 0 | 1 |
| [Markdown #1757](https://github.com/Python-Markdown/markdown/pull/1757) | 4 | 1 |
| [Markdown #1743](https://github.com/Python-Markdown/markdown/pull/1743) | 7 | 1 |
| [Markdown #1734](https://github.com/Python-Markdown/markdown/pull/1734) | 2 | 0 |

For example, the [installed wheel on sqlparse #803](evidence/wheel.json) showed that stripping two consecutive comment lines used to leave the second comment. The revised code returned the expected empty string. The fixed independent checks missed the change, and the CLI still returned advisory exit 3. A projection recreates a literal call in fresh containers. It does not run the original fixture or prove the author covered the entire requirement. These results do not count as blind discoveries or AI detections.

**Next experiment.** Before opening candidate changes, derive checks from original issue examples and executable properties specific to the affected function. Freeze the probes on another unseen cohort. Measure whether the probes actually execute changed lines and reproduce the reported symptom. Only then compare selection strategies on a pool with useful signal.

## Reproduce

[Selection and pins](evidence/frozen.json) · [Worker observations](evidence/raw.json) · [Per-PR scores](evidence/results.json)

The SHA-256 of the exact frozen bytes is `157c903865871d20c91ef39b1aa2eece19a0bad5604ae8f5e5a4dbbc15250bfd`. The scorer checks this binding, the inventory, selector choices and both test digests. Recompute scores offline from a checkout with its Python dependencies installed.

~~~sh
uv run --locked python benchmarks/blind/score.py benchmarks/blind/evidence
~~~

For a new Docker run, use a fresh disposable checkout on an isolated machine. The first step fetches the pinned upstream commits and checks their merge bases. It can fail if historical commits are no longer available. The scripts create ignored local files and do not contact the PR authors.

~~~sh
uv run --locked python benchmarks/blind/restore.py
uv run --locked python benchmarks/blind/execute.py
uv run --locked python benchmarks/blind/score.py
uv run --locked python benchmarks/blind/followup.py
~~~

To draw a different cohort, use [collect.py](collect.py) and [freeze.py](freeze.py) in a separate fresh checkout instead of restore. Collection uses authenticated GitHub CLI reads. Freezing requires a local Qwen3 1.7B model. Review the new selections and record the cohort digest before running. Keep all outcomes, including setup failures.
