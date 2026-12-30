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

Run `uv run --locked python benchmarks/breadth/release_check.py` after restoring the [original cohort](../breadth/README.md). This uses the 130 known PRs as a development comparison, excludes unusable outputs, and checks whether at least one comparable call reached an edited candidate line. It uses the earlier [route study](../routes/README.md) as the comparison point. Unchanged plans with identical checks, original snapshot, scope, adapters and runner reuse the earlier observations. Changed plans run in Docker. The input count covers new API scenarios and discovered calls beyond the original fixed profiles. A smaller count of failures can reflect fewer attempts, so check both the valid and invalid counts.

No contacted developer, independent audit or release to PyPI is represented by these measurements.
