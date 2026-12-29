# Public Python PR pilot

[Results by PR](results.md) · [Measured rows and model selections](results.json) · [Upstream confirmation](upstream.json) · [PR revisions](pins.json)

## Decision

Keep the second reviewer experimental. With two checks per patch, one investigator caught 6/9 synthetic defects in either ordering. The two roles caught 7/9 and 6/9. They used twice as many model calls. On the reshuffle the reviewer helped on #1389 and displaced a useful choice on #1413. Run the entire approved set when feasible. The six checks together caught 9/9 by construction.

The authors' changed test functions already caught six of the nine partial fixes, including both cases where the second role helped. Among the three that passed those tests, one investigator caught two and then three. Two roles caught two both times. [See the exact inputs](../../IMPROVEMENT.md#where-extra-checks-helped).

## What was tested

Ten pull requests from four Python projects outside Reprova’s earlier historical cohort. The new examples cover iterators, numeric formatting, lexer offsets, membership semantics and metadata parsing. Five PRs were open and five closed without merge at capture. GitHub metadata was read through the public API. The five open PRs also went through Reprova’s live target and head checks before and after execution. The closed PRs used pinned local Git objects.

The sample was chosen for specific, deterministic symptoms, a small dependency footprint and an existing production file plus tests. It is a convenience sample. Screening also found unsuitable layouts. For example, more-itertools #1414 changes a stub, JMESPath #364 changes a JSON fixture, and the shallow fetch for humanize #507 did not resolve a common ancestor. They were outside the ten-case study. Neither closed status nor passing the selected examples is a ground-truth label for the complete fix.

[The cases](cases.py) were manually specified from public problem descriptions and base code. The author of this pilot could see solution hints in PR descriptions. These are newly selected examples for Reprova. Model pretraining exposure is unknown. The check-selection contexts contain only the rewritten requirement, primary and control examples, and candidate labels and arguments. No patch, test outcomes, variant definitions, or candidate expected values are provided to the selectors.

## How a real PR is run

1. Fetch the original base and head objects into bare repositories. Confirm the unique merge base. Use only the Python files under the declared package, a small fixed adapter and an offline Docker runner. Humanize builds usually generate a version file. The pilot supplies a constant version string on both revisions when that module is missing.
2. Use one primary, one control and six candidate checks. Adapters convert iterators to lists, map selected exceptions and non-finite results to stable labels, and normalize the process-specific iterator representation in #1389. They do not implement a repair.
3. Run the same sealed checks three times per revision. Reprova compares the approved production edit to the actual head blob. The head's tests remain separate. The pilot tests a specific contract, not every claim in a PR or the full project suite. For example, #411 tests array membership only.
4. Preserve the exact base and head IDs, path inventory, image and worker IDs, patch and test seals, trial counts and observed rows. The full local journal retains worker phases. The checked-in JSON contains summaries without third-party source. Regenerate these benchmark-specific adapters using the scripts here instead of replaying a plain Git-only snapshot.

### Independent confirmation of JMESPath #393

[PR #393](https://github.com/jmespath/jmespath.py/pull/393) fixes relative token lengths by adding an offset. At the [pinned head](https://github.com/jmespath/jmespath.py/blob/b5a74bfc0b534c69318ca4a73c8cd81f54ccdcf3/jmespath/lexer.py), the cursor remains on the final character when the input ends. The reported end is still one character short in the three examples from [the PR's tests](https://github.com/jmespath/jmespath.py/blob/b5a74bfc0b534c69318ca4a73c8cd81f54ccdcf3/tests/test_lexer.py#L146-L194).

| Token | Original end | Proposed end | Expected exclusive end |
| --- | ---: | ---: | ---: |
| Quoted identifier | 2 | 6 | 7 |
| Raw string | 4 | 8 | 9 |
| Backtick literal | 6 | 10 | 11 |

[confirm_lexer.py](confirm_lexer.py) executes those exact head test nodes and the upstream test package initializer against both revisions. All three assertions failed in every trial. This checks the finding without the pilot adapter or model. The symptom is an offset in lexer metadata. No conclusion about query result correctness follows. No message, comment or change was posted to GitHub.

## Comparing one selector with two

**Question.** Given a limited test budget, does a second independent reasoning role select an additional useful case?

The nine PRs whose checks passed each have one intentionally weakened production edit in [pilot.py](pilot.py). The modifications include limiting a fix to a single window width, dropping a type comparison in one direction and omitting a formatting exception. None were submitted upstream. Eligibility requires a stable reproduction, matching seals on both candidate versions, a passing control and primary on the weakened change and at least one measured failing companion. #393 already failed the primary check, so it contributes to real-PR results only.

The local model is Qwen 3 1.7B via Ollama. Both roles use the same model and digest, temperature zero, the same six options and the same two-check budget. Roles are isolated prompts with structured outputs. This measures **selection**, not end-to-end autonomous test invention, independent model training or the performance of a second always-on product agent.

| Method | What it receives and returns |
| --- | --- |
| First two | Take two options from a seeded shuffle with no model. |
| Investigator | Rank two options in one model request. |
| Investigator with second pass | Give the same role its first pair and ask it to reconsider. Retain its final two. |
| Investigator and reviewer | Start a fresh context aimed at incomplete fixes. Take each role's first choice, falling back to the reviewer's second when they duplicate. |
| Reviewer alone | Use only the independent reviewer's ranked pair. This tests whether the prompt alone explains the result. |
| All six | Run all approved options, with no selection model. This is an upper bound on this deliberately constructed set. |

Each role chooses IDs only. [The selector](select_checks.py) does not read the score files. The first output is reused between conditions. The two-pass and two-role methods both use two model calls. Logged tokens can differ. Time includes contention with Docker and local model loading. The random expectation averages over all 15 ways of choosing two checks per case.

[Scoring](report.py) uses the selected subset of rows from the same sealed executions. No separate environment is rebuilt for each selection. These small examples are intended to be independent. A shared-process order effect is still possible. The full suite has no measured rejection on the nine accepted originals by construction. This design cannot estimate real-world false-positive rates. The weakened variants are authored from known requirements, not naturally occurring mistakes proven to pass upstream CI. Count the same cases once, even when the order is shuffled again.

## Comparison with the PR authors' tests

[author_tests.py](author_tests.py) identifies Python test functions containing added lines, including their decorators. It runs the whole changed function and every parameter, so the counts can include existing examples. The nine accepted PRs each touched one test module. Each trial includes that exact head module, the test package initializer if present and the same production files used in the pilot. The adapter is removed. The worker verifies that the targeted production module loaded from the snapshot.

Run each selected set three times on the scoped head and three times on the weakened patch. Check the node inventory, runner identity, patch digests and repeatability before scoring. A weaker fix counts as surviving only when both versions pass every selected author test. No claim about other tests in the project, alternative Python versions or GitHub Actions follows. This comparison was added after looking at the selection results. The model choices and weakened patches were held fixed.

## Repeat the study

Use the repository [setup](../../README.md#quickstart) and a running Docker engine with the base runner. Fetching public Git objects requires network access. The local model is required only to generate new choices. Use a fresh output path for each selection round. The scripts run from the Reprova root.

~~~sh
uv run --locked python benchmarks/pr_pilot/pilot.py fetch
uv run --locked python benchmarks/pr_pilot/pilot.py head 411 1408 393 579 1643 --live
uv run --locked python benchmarks/pr_pilot/pilot.py head 1397 1389 1413 1368 567
uv run --locked python benchmarks/pr_pilot/select_checks.py
uv run --locked python benchmarks/pr_pilot/select_checks.py --seed 2027 --out .reprova/p3/reorder.jsonl
uv run --locked python benchmarks/pr_pilot/pilot.py weak 1408 1397 1389 1413 1368 411 567 579 1643
uv run --locked python benchmarks/pr_pilot/confirm_lexer.py
uv run --locked python benchmarks/pr_pilot/author_tests.py
uv run --locked python benchmarks/pr_pilot/report.py --reorder .reprova/p3/reorder.jsonl --authors
~~~

If GitHub revisions moved, the live command should stop. To examine only the historic revisions run `pilot.py head` without `--live`. Use a clean working directory for study outputs. Logs and per-run files live under `.reprova/p3`. Use the same local evidence journal when scoring. The model seed stays fixed across rounds. Only presentation order changes.

For an offline consistency check, run `uv run --locked pytest -q tests/test_pr_pilot.py`. It checks the published pins, prompt digests, selected IDs, trial summaries and scores without contacting GitHub or Ollama. This checks the saved evidence. Reproducing the execution itself requires the steps above.
