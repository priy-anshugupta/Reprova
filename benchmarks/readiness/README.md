# Release engineering validation

## Two previously reviewed cases

[Recorded checks](reviewed.json) use the same [historical revisions](../natural/README.md) as before. The developer explicitly selects an applicable built-in policy. These cases informed the implementation, so they measure regression behavior only. The question is whether the CLI now shows exactly what an earlier CI-green revision missed.

| Policy | Earlier | Follow-up |
| --- | --- | --- |
| ABI compatibility, packaging #1555 | Incomplete fix. Standalone and prefixed abi3t still allowed abi3 | All sampled requirements met |
| Copy preservation, packaging #1504 | Incomplete fix. A slotted subclass lost state | Outputs matched. Insufficient changed-line coverage on the membership control |

All repaired symptoms and counterexamples ran on edited candidate lines and repeated in reverse order. The ordinary observational mode cannot infer these expectations. Use `uv run --locked python benchmarks/readiness/reviewed.py` with the existing historical checkouts and installed local model to rerun.

## Requirements interpretation

The [model record](agent.json) reuses the 16 previously labeled [reports](../breadth/holdout.json). With the added guardrails it made 10 correct proposals, zero wrong proposals and six abstentions. Previously there were four incorrect proposals. The report hash links the two records. These reports informed the guardrails and cannot estimate accuracy on unfamiliar requirements.

## Coverage and inputs

| Development measurement | Previous | After updates |
| --- | ---: | ---: |
| PRs reaching an edited candidate line | 55/130 (42.3%) | 58/130 (44.6%) |
| Edited candidate lines reached across PRs | 319 | 333 |
| Valid additional calls | 297 | 453 |
| Invalid additional calls | 568 | 416 |
| Invalid fraction of additional calls | 65.7% | 47.9% |

Of the 130 comparisons, 41 reused earlier unchanged plans. The correction changed nine plans relative to the initial measurement. Neither comparison estimates the probability of catching a bug.

The [initial measurements](initial.json) showed the cost of filtering. Candidate reach fell from 55 PRs to 53, with fewer invalid calls. We restored missing contexts through normal API examples for Click options, iterator combinations, semantic version comparisons and dotenv defaults, selected only when those public operations were connected to a touched definition. The [updated records](coverage.json) include per-PR counts. We reused unchanged observations. Because these changes used the observed misses, this is a development result on known projects.

Run `uv run --locked python benchmarks/breadth/release_check.py` after restoring the [original cohort](../breadth/README.md). This uses the 130 known PRs as a development comparison, excludes unusable outputs, and checks whether at least one comparable call reached an edited candidate line. It uses the earlier [route study](../routes/README.md) as the comparison point. Unchanged plans with identical checks, original snapshot, scope, adapters and runner reuse the earlier observations. Changed plans run in Docker. The input count covers new API scenarios and discovered calls beyond the original fixed profiles. A smaller count of failures can reflect fewer attempts, so check both the valid and invalid counts.

## Large diffs

On a synthetic Git change containing one Python file and 500 unrelated text files, the median elapsed time for finding the selected hunk coordinates fell from 2.219 seconds to 0.172 seconds over three trials per mode. Both modes produced identical target lines. The [timings](diff_speed.json) cover only this Git step on one Windows machine. Run `uv run --locked python benchmarks/readiness/diff_speed.py` for a local comparison.

No contacted developer, independent audit or release to PyPI is represented by these measurements.
