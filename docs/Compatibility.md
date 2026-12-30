# Reprova 1.x public interfaces

Use `reprova --version` to identify an installation. The distribution is `reprova-cli`, the console command is `reprova`, and the supported Python imports are in `reprova.sdk`. See the [release notes](Release-1.0.md) for installation and upgrade guidance.

## What a decision means

A reviewed case defines an original symptom or preservation rule, expected outputs, controls, registered files and allowed production edits. Reprova executes each revision three times. Preserve the report, the evidence bundle and the exact source, change and runner if another reviewer needs to repeat a comparison.

| Decision | Meaning | Exit |
| --- | --- | --- |
| `REPRODUCED` | The registered original symptom matched the baseline observation. | 0 |
| `VERIFIED_FOR_SCOPE` | The symptom reproduced and the candidate passed the registered checks. | 0 |
| `NO_REGRESSION_OBSERVED` | The declared preservation checks passed on both revisions. | 0 |
| `CHANGES_REQUIRED` | A reviewed requirement still fails or previously passing behavior regressed. Inspect the finding and its input. | 1 |
| `NOT_OBSERVED` during reproduction | The primary example already passed on the original. Check the revision. | 1 |
| Invalid input or argument | Correct the case or command. | 2 |
| `BLOCKED`, `REVIEW_REQUIRED`, inconclusive or wrong symptom | Resolve the prerequisite or investigate the evidence before deciding. | 3 |

A report covers the registered files and examples only. Review excluded paths and run the project's tests independently. Discovery without a tracked case is advisory. It can request review or report insufficient evidence. It cannot verify a repair. A successful plan, inspection or replay confirms the requested operation. A replay of a rejected change returns 0 and retains the rejection in `result.exit_code`.

## Supported surface

The 1.x compatibility commitment covers the documented invocations of `--version`, `setup`, `doctor`, `schema`, `validate`, `reproduce`, `verify` with a reviewed case, `review`, `suite`, `ci`, `inspect`, `report`, `export`, `export-test`, `preserve` and `replay`. It includes the [case v1 schema](case-v1.schema.json), exit meanings above and SDK functions below. Use `reprova validate --case reprova.json --json` for semantic rules beyond JSON Schema.

Within 1.x, bug fixes can reject ambiguous inputs or correct an incorrect decision. Clients should accept new optional fields and treat unrecognized decisions as requiring review. Removing a supported command, changing required fields or repurposing an exit code requires a major release. No date for a major release is implied. Keep the original package and image for historical replay. A change to the worker, generated test or image can change the seal even on a compatible interface.

Human-readable tables, HTML layout, timings, internal modules and journal storage are implementation details. Automatic discovery, model-assisted authoring, mutation diagnostics, dependency preparation, the local HTTP API, MCP and uploading GitHub checks remain previews. Their measurements do not expand the scope of a verified case.

### Compatibility matrix

Reference coordinators use CPython 3.12 on Windows or Linux with Git and Linux containers. The package accepts Python 3.12 and later. Qualify newer interpreters and other operating systems for your environment. Python is the only profile with a trusted host mode. Use that mode only with trusted local code.

| Case | Supported execution | Boundaries for generated calls |
| --- | --- | --- |
| Python | pytest | Reviewed JSON positional and keyword values. Explicit dictionary order when sorting changes the input. |
| JavaScript | Node Test, Jest, Vitest | Named exports with JSON values that round-trip safely. |
| TypeScript | Node Test, Jest, Vitest | Same data domain as JavaScript. Strict compilation is available per case. |
| Go | go test | One root package. Scalar `int`, `float64`, `bool` or UTF-8 string return value. |
| Java | JUnit Jupiter | Static method. Integer, double, boolean or string result. |

Use exact framework test nodes for unsupported values, object state and exceptions. The [language guide](Languages.md) describes selectors, package layouts and runner setup. A compiler failure, skipped test, missing observation or unexpected exception cannot stand in for the reported symptom.

## Multi-language suites

A suite is an ordered list of 1–32 independent cases with unique IDs. Each entry points to one case and a patch against that case's original files. Paths are relative to the manifest directory. Keep files inside the suite tree. Case repository paths are relative to the case file. Use regular files without symlinks or parent traversal.

```json
{
  "format": "reprova.suite.v1",
  "entries": [
    {"id": "signup", "case": "signup/case.json", "patch": "signup/correct.diff"},
    {"id": "fees", "case": "languages/go/case.json", "patch": "languages/go/correct.diff"}
  ]
}
```

From the checkout, inspect the [five-language example](examples/suite.json) before running it.

```sh
reprova suite docs/examples/suite.json --plan --json
reprova setup
reprova setup --language javascript
reprova setup --language go
reprova setup --language java
reprova suite docs/examples/suite.json --json
```

JavaScript and TypeScript share the Node image. Suite execution uses installed runners and performs no automatic builds. Plan mode checks manifest structure, case compilation, approval flags, paths and byte limits. It reports selected runners, check counts, case and patch digests. It does not execute code, resolve Docker images or prove that a patch applies. Compare the plan digests with the run to detect changes between invocations.

The `reprova.suite-result.v1` response contains `mode`, `exit_code` and `entries`. Completed comparisons include a run ID, seal, decision and check IDs with findings. A runtime failure leaves a blocked entry and the remaining entries still run. Exit 3 takes priority over 1. Exit 0 on execution means every comparison passed. Invalid suite input stops preflight before the first comparison. No aggregate score hides an individual failure.

## Shared CI results

Run `reprova ci --case reprova.json --target TARGET_SHA --head HEAD_SHA --summary review.md --json` at the repository root. Supply full commit IDs and a new summary path. The target commit owns the case. Use `--mixed` when the change also contains supported test or documentation files. Inspect the excluded paths separately. The [manual workflow](../src/reprova/review.yml) checks PR state, branch and both revisions before exposing `decision` and `exit_code`. A failed setup or superseded PR must never be interpreted as a pass.

The `reprova.ci.v1` receipt contains the target, merge base, head, target case digest, runner image ID, run ID, seal, patch digest, scope flag and check statuses. A blocked comparison may contain only a reason and guidance. Input values, expected and observed values, source and test logs are excluded from this receipt. Keep identifiers non-sensitive. Normal verification reports contain raw values and must be reviewed before sharing.

For individual reviews, use `reprova.result.v1` with `decision`, `reproduction`, `exit_code`, `run_id`, `seal`, `rows` and `origin`. New results identify the producing package, language and framework. Handled command errors use `reprova.error.v1`. See the [JSON field reference](Beta1.md#compatibility-for-cli-integrations) for other response types. Keep `reprova.bundle.v1` and `reprova.comparison.v2` separate from the installed package version.

## Python SDK

```python
from reprova import sdk

case = "reprova.json"
details = sdk.validate(case)
if not details["approval_required"]:
    result = sdk.verify("fix.diff", case=case)
    saved = sdk.inspect_run(result["run_id"])
    print(saved["decision"], saved["exit_code"])
```

| Call | Behavior |
| --- | --- |
| `validate(case="reprova.json")` | Check structure and test generation without executing project code. |
| `reproduce(case="reprova.json", *, repo=None)` | Run the primary symptom on the registered baseline. |
| `verify(patch, *, case="reprova.json", repo=None)` | Compare the original and supplied change. |
| `verify_suite(path, *, plan=False)` | Plan or run independent comparisons. |
| `inspect_run(run_id)` | Validate the local journal, manifest and seal before reading a result. |
| `replay(bundle, *, repo, manifest, patch=None)` | Verify a trusted manifest digest and repeat the sealed comparison. Supply the original patch unless the stored review can reconstruct it. |

All six return dictionaries. A rejected change is a result. Handle `sdk.Blocked` for insufficient evidence or failed prerequisites, `ValueError` for invalid data and `OSError` for unavailable files. The SDK runs comparisons in Docker with no automatic setup. Keep the same absolute `REPROVA_HOME` when inspecting runs from another directory. A manifest digest must come from a trusted source. It cannot establish the truth of observations produced by hostile code.

## Maintenance

Report a reproducible bug with the version, platform, runner and a minimal case free of private data. Follow [private reporting instructions](../SECURITY.md) for sensitive issues. Maintenance targets the current 1.x line. No support period or automatic backport is promised for earlier prereleases. Before upgrading, retain the original bundles and runner images. Reproduce once on a disposable checkout before enabling a new version in CI.
