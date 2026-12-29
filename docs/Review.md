# Review a bug fix

Reprova can check a mixed commit, look for a related failing input and export the failure as a standalone test. The optional investigation agent reads a report and tries structured calls against the original Python source in Docker. The scorer makes the final decision from the recorded executions.

Start with the [local setup](../README.md#quickstart). Use reviewed repositories and runner images only. The examples below use fresh output paths. Run from the Reprova checkout.

## Compare three fixes without AI

```sh
uv run reprova demo coupons --change correct --out coupon-review
uv run reprova challenge --case coupon-review/case.json
uv run reprova challenge --case coupon-review/case.json --policy repeat --seed distinct --budget 1 --out coupon-review/expanded.json
```

Inspect `expanded.json`. The additional input is `["A","B","B"]`. Confirm that the stated rule permits it and that the expected price is 850. Set `approved` to `true` in the new file only after checking it. Changes to the original files invalidate the approval.

```sh
uv run reprova compare --case coupon-review/expanded.json --patch coupon-review/first-code.diff --patch coupon-review/correct.diff --patch coupon-review/alternative.diff --out coupon-review/comparison.html
```

The first patch removes subsequent copies of the first coupon only. It passes all five original checks. The extra check catches it. Both valid alternatives pass. The command prints the run IDs, the first distinguishing input and each result. Exit code 1 is intentional when a patch requires changes. The largest exit code among completed runs is returned. A blocked execution can stop the comparison. [Example report](examples/reports/patch-comparison.html)

### Choose an explicit rule

The suggestion command offers a hypothesis based on the issue text. Pass a policy and seed without `--out` for a preview. For `--out`, place the JSON file beside the case. Use 1 to 20 additional checks, default 3. A contradictory known expectation stops expansion.

| Policy | Required seed and interpretation |
| --- | --- |
| `repeat` | List of one to five items. Duplicating an existing item does not change the result. Prioritize an item never repeated in the suite. |
| `permute` | List of one to five items. Reordering preserves the result. |
| `trim` | String. Surrounding whitespace has no effect. |
| `casefold` | String. Changing letter case has no effect. |
| `threshold` | Integer input with boolean result. The result flips at this integer and stays the same one step above it. |

These policies require a single positional input. Keyword arguments stay fixed. Use the [matrix and follow-up commands](CLI.md#explore-every-small-input) for bounded exhaustive checks or a separate review of an earlier comparison.

### Keep a regression test or suggest it again

Substitute the rejected run ID for RUN_ID.

```sh
uv run reprova export-test RUN_ID --check repeat_1 --out coupon-review/test_coupon_repeat.py
```

Run the file with plain pytest in the project where the original module is importable. For an existing test, the command prints its node instead of copying fixtures. An existing output file is never overwritten. The report contains local inputs. Review it before sharing.

When a later base contains the fix, reuse the earlier example as a preservation check. Choose a new case with a matching language and function, without the same input. Review the saved proposal as above. Its baseline must pass before it can identify a new regression.

```sh
uv run reprova remember RUN_ID --check repeat_1 --case cases/later.json --out cases/remembered.json
```

## Review a commit that includes tests

Provide a case with repository-relative paths and an approved production allowlist. The target and head must already be in the local Git repository. Reprova pins commits, uses the unique merge base and leaves your checkout unchanged.

```sh
uv run reprova review --repo ./project --base main --head HEAD --case cases/cart.json --plan
uv run reprova review --repo ./project --base main --head HEAD --case cases/cart.json --interactive --author-test tests/test_cart.py::test_duplicate
uv run reprova review --repo ./project --case cases/cart.json --pr "owner/repository#123" --json
```

- `--plan` reads the complete inventory without executing tests. A manual path or missing production edit exits 3. A proposed plan is not execution evidence.
- `--interactive` displays the checks and an optional additional input for approval before displaying the change inventory. Approval is for this run only. Noninteractive runs use the supplied contract exactly. Do not use `--interactive` with `--json` or `--plan`.
- `--pr` reads public GitHub metadata and rechecks both commit IDs and the open state before recording a result. Supply a public PR URL, `owner/repository#123` or a number with a GitHub origin. By default Git objects must already be present. Add `--fetch` to fetch missing objects from the public repository. This leaves your checkout and `FETCH_HEAD` alone. No pushes, posts or merges occur. For shallow history with no common ancestor, obtain the missing history before retrying.
- The scoped result covers edits to existing allowed production files only. The planner records all changed paths and blob identities. It recognizes test naming conventions, including JavaScript fixtures under `test/`, and Markdown or reStructuredText under `docs/` and `changelog.d/`. Inspect classifications. Filenames cannot prove runtime isolation. Unknown paths, unsupported modes, deletions, moves, config edits and new production files need manual review.
- Repeat `--author-test` for up to 20 exact, non-parameterized pytest nodes in changed test files. Reprova runs these head tests in a separate Docker comparison against both production versions. Only selected files and the existing snapshot are available. Missing fixtures can make this run inconclusive. A detected assertion transition alone does not establish that the assertion tested the right rule. Inspect this result alongside full CI. It never changes the independent verdict.
- The existing `verify` command and CI default still reject mixed diffs. Use `ci --mixed` with the existing CI arguments for an explicitly scoped Markdown summary. Mixed reviews cannot be submitted through the existing full-diff publisher.

For exported mixed-commit evidence use `reprova replay BUNDLE --repo ./project` with the original commits available. This reconstructs the scoped diff and checks the independent rows. Separate author-test observations are retained in the original report. Run `review` again to repeat those observations.

## Use the local investigation agent

The first example uses the generated coupon project. Select a model already installed in Ollama. No cloud model or new model download is required.

```sh
uv run reprova investigate --repo coupon-review --file cart.py --issue coupon-review/issue.md --model qwen3:1.7b --out coupon-review/proposal.json
```

The agent sends the issue and selected base excerpts to local Ollama. It accepts data-only calls to supported public Python functions. For explicit examples it can extract literal inputs and numeric outputs and ask the model which property to explore. Otherwise it asks the model for a primary, control and companion. It probes the base in Docker, allows one bounded revision, and stops on changed symptoms or ambiguous requirements. A probe is a single trial. Verification repeats three times per revision.

Review `proposal.json` and its sibling `proposal.context.json`. They contain source digests, selected locations, attempt counts and optional rule suggestions. A cited sentence may be insufficient to establish the rule. Check the entire report and correct unsupported assumptions. If a question file is created, use `--answer` with the completed revision-bound file. An approved standalone draft can be passed to `reproduce`, `verify` or `review`.

For an end-to-end interactive review of a local Git project, specify an issue, a fresh output file and the approved Python sources. Repeat `--file` for additional modules. Keep solution hints out of the issue.

```sh
uv run reprova review --repo ./project --base main --head HEAD --interactive --issue issue.md --file cart.py --model qwen3:1.7b --out proposed.json --author-test tests/test_cart.py::test_duplicate
```

The initial investigation sees only the merge-base files and issue. It never receives the candidate test or diff from Reprova. Inspect the proposed calls, optional rule and file inventory. The saved draft stays unapproved. The final journal contains the actual approved checks. [Example from the local Ollama and Docker run](examples/reports/agent-review.html)

## Reproduce the historical mixed-commit audit

After [fetching the pinned public objects](../benchmarks/phase2/README.md), run the following from the repository root.

```sh
uv run --locked python benchmarks/phase2/mixed.py
uv run --locked python benchmarks/phase2/mixed.py --docker
```

The first command verifies scoped blob matches for the 21 eligible inventories and reports the other three. The second also exercises python-semver #484 in Docker using the independent fixture in `cases.py` and two actual head tests. That benchmark adds a generated test outside Git, so rerun the benchmark script to reconstruct its environment. The 21 planned comparisons have not all been executed as full projects.
