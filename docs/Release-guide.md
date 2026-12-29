# Reprova local release guide

The [quick start](../README.md) covers installation and the first comparison. This guide covers the remaining workflows and their limits.

## From a report to a reviewed test

Start with the example in cart-lab or supply your own reviewed Python module and issue. The example assumes Ollama is running with qwen3:1.7b installed locally.

~~~sh
uv run reprova draft --repo cart-lab --file cart.py --issue cart-lab/issue.md --model qwen3:1.7b --out cart-lab/proposal.json
~~~

Draft screens for common patch markers and PR links. Check prose for solution hints yourself. When expected behavior is unclear, fill in the answer field in the emitted question JSON. Run the same command again with `--answer cart-lab/proposal.question.json`. A report or source edit invalidates the answer. The English intent check is heuristic.

Before sending context to the local model, Reprova imports the selected modules in an offline Docker worker. For custom dependencies pass a reviewed local image using `--image`. Drafting runs import-time code. Keep sensitive files outside the selected inventory. The context receipt contains the report revision, source hashes, image ID, model revision and response digests for successful drafts, including any retry.

Read the three rules and check every value against the requirement. A small model can produce the right number and a misleading description. Correct mistakes, set approved to true and run `uv run reprova reproduce --case cart-lab/proposal.json`. Review the generated pytest file in the evidence directory.

## Inspect a change and follow up

~~~sh
uv run reprova verify --case cart-lab/case.json --patch cart-lab/adjacent.diff
uv run reprova followup RUN_ID --repo cart-lab --patch cart-lab/adjacent.diff --domain benchmarks/coupons.json
uv run reprova strength --case cart-lab/case.json --patch cart-lab/correct.diff --domain benchmarks/coupons.json
~~~

The first two commands intentionally exit 1. Use the ID printed by the first command. The follow-up validates the original snapshot, patch and environment. It reruns the expanded suite three times per tree with a separate seal and parent ID. A failure found in this step does not change the recorded blind decision. Open the [sample follow-up](examples/reports/followup.html) to see the reduced input. Subsequence reduction requires the same property or rule, target, arguments other than the list, finding, expected value and observed output.

Without a domain, follow-up selects up to 20 additional undecorated top-level synchronous pytest functions from registered test files. Linked files come first. Unlinked files remain eligible when the graph is incomplete. Register parametrized and class methods explicitly. With the coupon example the only existing test is already mandatory. In that case the command reports no new checks. The report shows added and deleted Python symbols, old and new line ranges, and possible renames based on uniquely matching normalized bodies. Whole-file renames, additions and deletions are still refused.

Strength screens individual mutations once in Python, JavaScript, TypeScript, Go and Java. For external packages, first create a [prepared case](Dependencies.md) and pass that case to strength. With a domain it first checks the property against the real change and then suggests inputs that expose survivors. Run `uv run python benchmarks/survivor.py` for the four-item boundary demonstration. The short examples missed a comparison mutation. AAAB and BBBA exposed it. For a reviewed equivalent variant, pass `--equivalent reviewed.json` containing a JSON object mapping the exact mutation digest to the reason for excluding it. Unresolved mutations stay in the denominator. This diagnostic cannot reject a patch.

## GitHub advisory checks

Run the [manual workflow template](examples/review.yml) or use the local ci command from the README. Keep the CI run ID, target, head and repository. Preview a check offline with the same trusted checkout and evidence store.

~~~sh
uv run reprova publish RUN_ID --pr "owner/repository#123" --repo PATH --case reprova/case.json --target TARGET_SHA --head HEAD_SHA
~~~

Only the explicit `--submit` flag sends a check. Use a separate trusted publishing process with REPROVA_CHECKS_TOKEN set to an authorized GitHub App installation token for that repository. Keep this credential out of review jobs. The publisher verifies the CI comparison against the local commits and checks the live PR head and target before creating a [GitHub check run](https://docs.github.com/en/rest/checks/runs#create-a-check-run). Repeated submissions check up to ten pages of 100 results each for a matching identifier. If more history remains and no match was found, publication stops before posting. Serialize publication for the same PR. Missing access or a superseded revision exits 3 and keeps the evidence. A change during the final network request can leave a check on the old head. Reprova always addresses the reviewed SHA.

## Release evidence

| Exercise | Local result |
| --- | --- |
| [Nine comparisons with protocol v2](examples/release-v2.jsonl) | Three valid patches accepted and six faulty patches rejected. All six rejections replayed. The first-code shortcut was tested with the approved repeat example. The gate checks that every finding matches. |
| [Previous eight comparisons](examples/release.jsonl) | Earlier development baseline with three accepted fixes and five replayed rejections. |
| [Historical module checks](../benchmarks/README.md) | Both upstream changes passed. Both deliberately incomplete changes failed. |
| Local model | A reviewed three-check coupon draft reproduced the reported result. The model's initial wording needed editing. |
| GitHub | Local commit comparison, offline check preview and simulated HTTP responses. Live submission remains untested. |

Run `uv run python benchmarks/release.py .reprova/release-run.jsonl` with a fresh output path. The [manual release workflow](../.github/workflows/release.yml) builds the wheel and can include both historical environments on the default branch. The local setup used Windows, Python 3.12 and Linux Docker containers. The [hosted Ubuntu fixture run](https://github.com/priy-anshugupta/Reprova/actions/runs/52550177483) passed on the validation branch with historical environments disabled.

## Independent study

The [screening log](../benchmarks/selection.csv) distinguishes candidate issues from known development examples. No issue in the log has satisfied all enrollment requirements. The planned study requires ten unfamiliar issues, passing baseline suites, at least one valid and one faulty patch per issue and independent judgments from two reviewers.

Keep labels and private checks outside all model workspaces. For each assigned patch and arm, record one JSON line with the following fields. Preserve rows even if execution fails.

| Field | Meaning |
| --- | --- |
| issue, arm, patch | Stable issue ID, S0 through S5 as defined in the PRD, and the full candidate patch SHA-256 digest |
| baseline_passed, baseline_evidence | Boolean and a reference to the existing suite run |
| reviewers | Object mapping two distinct reviewer IDs to correct, incorrect or unsure |
| run_id, replay | Local Docker evidence ID and optional replay child ID. Use null for missing runs. |
| confirmed_checks, note | Array of independently confirmed relevant check IDs and an optional explanation |

Run `uv run reprova study --manifest assignments.jsonl`. The scorer checks stored evidence and patch identity. It treats baseline evidence, reviewer identities and relevance labels as operator attestations. It reports missing outcomes, unpaired cases, disagreements, incorrect acceptances, unconfirmed rejections and replay rates. Only confirmed relevant findings count as detections. Estimates include seeded 95% bootstrap intervals grouped by issue when there are at least two issues. Compare arms only on matched cohorts. The scorer cannot conduct independent human review, run third-party comparison methods or establish that an assignment log is complete. No pilot accuracy is claimed.
