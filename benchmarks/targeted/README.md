# Independent tests from original issue reports

30 December 2026 · [Study plan](protocol.md) · [Pins and probe hashes](cohort.json) · [Worker evidence](measured.json) · [Scored rows](results.json)

## Results

**21 of 54 PRs had a repeatable behavioral difference on a test that reached the changed code, up from 0 of 54 with the earlier checks.** This is a gain of 38.9 percentage points. A percentage increase relative to zero is undefined. These are differences between revisions. We have no labels saying that any of the 21 changes were defective.

| Measure | Fixed probes | Issue probes with control | Combined CLI pool |
| --- | ---: | ---: | ---: |
| PRs reaching changed lines on either revision | 23/54 | 35/54 | 36/54 |
| PRs reaching changed lines on the candidate | 22/54 | 34/54 | 35/54 |
| PRs reaching changes on both revisions | 18/54 | 30/54 | 31/54 |
| PRs with a repeatable difference and a changed-line hit | 0/54 | 21/54 | 21/54 |
| PRs with a signal that reached both sides | 0/54 | 19/54 | 19/54 |
| Distinct candidate line hits summed across completed PRs | 169 | 324 | 335 |

The issue arm reached changed lines in 13 PRs the baseline missed, lost reach in one, and tied on 40. For repeatable changes it gained 21 and lost none. All 21 had candidate-side evidence. Two of six SQL and 19 of 48 Markdown PRs yielded signals. The share reaching either side grew from 42.6% to 64.8% (+22.2 percentage points). Run both sets by default to retain complementary coverage. There are still 18 PRs without confirmed reach in the combined pool, including the two primary runtime failures.

We generated 992 independent calls across 53 reports. [Markdown #1625](https://github.com/Python-Markdown/markdown/pull/1625) yielded none and remained in the denominator. Python 3.12 completed 52 PR pairs and reversed the order on 28. Those 52 included 954 generated probes. Of the 992 planned, 93 were unavailable, including 38 from the two blocked PRs. Of the remaining 899, 135 exposed a confirmed difference with changed-line evidence and 38 revealed an output difference without matching line evidence. Those 38 received no detection credit. The shared control did not account for any of the gains. The candidate line count across completed comparisons was 1,003 including comments and other non-executable lines.

## Runtime follow-up

On the primary image, [Markdown #1193](https://github.com/Python-Markdown/markdown/pull/1193) and [#1188](https://github.com/Python-Markdown/markdown/pull/1188) failed package import. A separate import diagnostic found a call to the old `entry_points().get` API. We reran only these two with the original frozen probes under [Python 3.11](legacy/Dockerfile). Both imported. Neither fixed pool exposed a change. The generated probes exposed one repeatable difference with hits on both revisions for #1188. Neither pool reached a changed line on #1193. These [secondary results](legacy.json) leave the predeclared comparison unchanged.

## Design

The question was whether Reprova could reach a modified line and reveal a repeatable behavioral difference more often with an earlier issue report. We compared the two methods on the **same** new PRs. The [first round](../blind/README.md) motivated the experiment. Its PRs do not appear here.

We committed the plan in `e8812dc`, then locked the inputs, generator and tracing implementation in `0a3e2ef` before running the pairs. The frozen SHA-256 is `9c62ad4941bfb058df4ccca9b97faf8b901426ff6362bde4767845b670f79467`. A regeneration check using the original issue reports matched all 54 sets of calls. The saved cohort contains issue numbers, dates, paths, SHA pins and test IDs. The original bodies remain in the ignored workspace.

- We searched merged GitHub PRs created since 2019 in descending creation order. Six sqlparse PRs qualified and Python-Markdown supplied the remaining 48. This is a convenience sample heavily weighted toward rendering. We did not screen out PRs whose reports lacked usable examples.
- Only earlier same-project issues linked to close on merge were eligible. The original header and body had to predate PR creation, including the last edit when present. The search excluded previously evaluated PRs, duplicates, unsupported risk and performance topics, and changes outside the package. See [collection and exclusion rules](collect.py). Exclusion counters include rows inspected while paging.
- We used package paths and the original issue. No PR title, proposed code, author tests, CI verdict or subsequent discussion went into the probes. The developers could inspect aggregate report formats and affected file names. These are historical public records. Blinding here concerns generation inputs, not all possible prior exposure.
- We compared the 20 existing checks from `19614ce` to up to 19 independently generated calls and the same first control. The per-PR budget never exceeded 20 in either arm. One issue yielded no usable probe and scored as a miss. The scorer also reports generated probes alone and the full combined screen. No AI model was used in this round.
- Both arms ran together on identical pinned Python package trees, in separate network-disabled Docker containers for the base and head. Calls used a shared typed observation mechanism. A change in any comparable return value triggered a new pair of containers with the entire order reversed. The study retains a signal only if the same call returned the same two distinct values in both orders and hit at least one identical changed line on the same side twice. Coverage of unchanged probes is measured on the first run. The CLI takes a stricter whole-run stability check for interactive use.
- The tracer compares Python call-phase line events with zero-context Git diff coordinates. Removed lines can be hit only in the original and additions only in the head. Coverage excludes imports, collection and invalid calls. Module-level constants, other threads, non-Python code and branch edges may be invisible. A test hitting a line does not prove causation. Error states are retained, never counted as detections.
- A **signal** is a typed output difference with the evidence above. A **covered PR** has at least one valid check that reached the edit. A change may be deliberate. There is no independent ground-truth label for a correctly fixed bug, so these results cannot estimate precision, recall or incomplete fixes caught after CI. The fixed and generated screens also share one execution environment per revision, which limits causal claims about running an arm alone.

## Separate live check

An isolated wheel install ran [Python-Markdown #1688](https://github.com/Python-Markdown/markdown/pull/1688) from an existing Git checkout. The CLI found [issue #1096](https://github.com/Python-Markdown/markdown/issues/1096). Both groups reached changed code. Three generated calls exposed a difference in nested HTML rendering while none of the fixed examples changed. The combined screen reached 5 of 6 removed lines and 91 of 272 added lines. The advisory result was `BEHAVIOR_CHANGED` with exit 1. This PR is excluded from all paired counts. [Redacted live result](live.json)

## Reproduction

To recompute the results without calling GitHub or running packages, use the saved digests and traces.

~~~sh
uv run --locked python benchmarks/targeted/score.py
~~~

For an independent execution, use a fresh disposable checkout with Git, uv, an authenticated GitHub CLI and Docker running Linux containers. The restore script checks the issue text against the original inputs and refuses a changed cohort. Historical revisions and reports can become unavailable. Review the upstream code on an isolated machine before execution.

~~~sh
uv run --locked python benchmarks/targeted/restore.py
uv run --locked python benchmarks/targeted/run.py
uv run --locked python benchmarks/targeted/archive.py
uv run --locked python benchmarks/targeted/score.py
~~~

The last two commands rewrite the evidence files in that disposable checkout. [Collection](collect.py) and [freezing](freeze.py) are for drawing another sample, not necessary for replay. The archive stores output digests and line numbers instead of copying upstream code or full issue reports.

For the optional runtime diagnostic after restoring the inputs, run these commands.

~~~sh
docker build -t reprova-round2-legacy:local benchmarks/targeted/legacy
uv run --locked python benchmarks/targeted/legacy_check.py
~~~
