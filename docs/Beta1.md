# Reprova CLI 0.1.0b1 · Local beta preview

This historical beta introduced the review and preservation workflow after the [alpha 2 corrections](Alpha2.md). These examples also work with 1.0. See the [current interfaces](Compatibility.md) for the 1.x support policy.

## Keep a repair working across changes

Run these commands at the Git project root. Keep the same evidence store throughout. Set `REPROVA_HOME` to an absolute directory if you switch working directories. Trust the code, case, dependencies and runner before executing them.

**1. Check the contract and scope.** Start with a project that has a reviewed `reprova.json` and a repair branch based on `main`.

```sh
reprova validate --case reprova.json --json
reprova review --base main --head HEAD --plan --json
```

Validation checks case structure, input order and generated assertions without importing the project or starting Docker. Inspect `approval_required`. Validation alone cannot verify the source inventory, runner, dependencies or intended behavior. The plan identifies the local case path and byte digest, checks, requested runner, target, merge base, head and excluded paths. Its readiness field concerns the diff scope. The actual execution records the resolved image and evidence seal.

For automatic review with a tracked target case, use `reprova verify --base main --head HEAD` or `reprova verify --pr 123`. The explicit `review` command uses the case you supply or your local default. Confirm the origin in the report.

**2. Keep a failing example.** For tracked edits against HEAD, run `reprova verify`. For committed changes, run `reprova review --base main --head HEAD`. Check the first finding, its input, the original and proposed results, and the expected value. Use the printed command, substituting your actual run and check IDs.

```sh
reprova export-test REJECTED_RUN --check CHECK_ID --out test_saved.py
python -m pytest -q test_saved.py
```

Run pytest in the project's own trusted test environment. Confirm the test fails for the intended assertion on the partial repair, then passes after the complete fix. Existing test nodes keep their original fixtures. Only generated Python calls have standalone export. Keep the broader project suite in CI.

**3. Carry the examples forward.** Rerun the comparison against the original broken base. After a `VERIFIED_FOR_SCOPE` result, check out the exact fixed files, including registered test files. Preview all the checks. Save only after reviewing every expectation.

```sh
reprova preserve VERIFIED_RUN --json
reprova preserve VERIFIED_RUN --approve --out next.json
reprova validate --case next.json
```

The command verifies the stored manifest and seal, requires passing candidate checks, and compares the registered files byte for byte with their candidate digests. This includes line endings. It retains controls and turns the other checks into preservation checks, removing original symptom observations. Output is a new JSON file at the repository root. It never overwrites the existing contract. Prior proposal approvals do not transfer. The operator explicitly approves the new case when saving.

**4. Review the next change.** Use `reprova review --case next.json --base main --head HEAD` after the fix is on main. To use automatic review, adopt the reviewed file as the target branch's tracked `reprova.json` through your normal review process. Each comparison checks the new baseline again. Expect `NO_REGRESSION_OBSERVED` for passing checks and `CHANGES_REQUIRED` for a confirmed regression. An already failing preservation check cannot earn a pass. If an old primary already passes, locate the original successful repair run.

## Compatibility for CLI integrations

The initial compatibility scope covers Python cases, validation, reproduction, comparison, review planning, inspection, test export, preservation and replay. Native languages, discovery, AI suggestions, SDK, API, MCP and GitHub check submission remain previews. Use a CPython 3.12 coordinator with Git and a Linux Docker engine for the reference workflow. Windows and Linux have a separate installed CLI check with a trusted built-in example. Other Python versions and environments require individual qualification.

Use `reprova schema` for the [case v1 JSON Schema](case-v1.schema.json). Existing cases require no new version key. Use `validate` for cross-field rules such as control counts, allowed roles, file restrictions and input fidelity. The schema describes structure and cannot express every runtime constraint.

For the following JSON outputs, read `schema` first, ignore unknown additive fields and preserve the distinction between command success and a recorded verdict. Use `--json` where offered.

| Schema | Fields to use |
| --- | --- |
| `reprova.result.v1` | `decision`, `reproduction`, `exit_code`, `run_id`, `rows`, `seal`, `origin`. New results include `mode`, `reason_code`, `next_action` and an optional `suggested_command`. CLI display adds the local report path. |
| `reprova.advisory.v1` | `mode=advisory`, `decision`, `exit_code`, `coverage`, `rows`, `next_action`. Advisory screening cannot approve a repair. |
| `reprova.plan.v1` | `ready`, `target`, `base`, `head`, `case_sha256`, `runner`, `checks`, `paths` |
| `reprova.validation.v1` | `case`, `checks`, `runner`, `approval_required` |
| `reprova.preservation.v1` | `origin`, `case`, `saved`. A preview has a null saved path. |
| `reprova.replay.v1` | `replayed`, `exit_code`, `result`. A matching replay returns 0 even when the nested decision rejected the repair. |
| `reprova.error.v1` | `error`, `exit_code`, `reason_code`, `next_action` for argument, validation and handled runtime errors |

Exit 0 indicates command success. Exit 1 reports a finding or an absent symptom during reproduction. Exit 2 indicates invalid arguments or input. Exit 3 indicates insufficient evidence, a blocked operation or manual review. A successful `inspect` reads an existing decision. Check its stored `exit_code` separately. Avoid interpreting an unknown decision as approval.

The evidence formats remain `reprova.bundle.v1` and `reprova.comparison.v2`. Retain the original runtime, files, patch and seal. Historical runs may lack guidance and candidate digests. Reverify a repair with this version before using `preserve` when those digests are absent. A runner, source, generated-test or protocol mismatch should stop replay. Keep sensitive inputs and results local unless reviewed for sharing.
