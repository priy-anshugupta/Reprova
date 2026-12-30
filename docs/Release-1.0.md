# Reprova CLI 1.0.0

Install [Reprova CLI 1.0.0](https://pypi.org/project/reprova-cli/1.0.0/) for the supported reviewed-case CLI, Python SDK and comparison formats. [Release files](https://github.com/priy-anshugupta/Reprova/releases/tag/v1.0.0) · [Compatibility policy](Compatibility.md)

## Install and verify

Use a fresh Python 3.12 virtual environment with Git and a Docker engine running Linux containers. The example commands use files from the root of a [1.0.0 checkout](https://github.com/priy-anshugupta/Reprova/tree/v1.0.0).

```sh
python -m pip install "reprova-cli==1.0.0"
reprova --version
reprova validate --case docs/examples/signup/case.json --json
reprova setup
reprova verify --case docs/examples/signup/case.json --patch docs/examples/signup/partial.diff
reprova verify --case docs/examples/signup/case.json --patch docs/examples/signup/correct.diff
```

Expect `reprova-cli 1.0.0`. Run the comparisons separately if your shell stops on nonzero exits. The first intentionally returns 1 because signup at age 17 is still possible. The second should verify the registered ages and return 0. Use `reprova report` to open the latest evidence path.

## Changes from the initial alpha

- Implicit PR comparisons read the target contract even with a head pin. Commit reviews preserve scope on replay. Plan mode records the selected case digest, checks and runner.
- Generated JavaScript, TypeScript, Go and Java checks record actual observations for both passing and failing calls. Unsupported or lossy values block verification. The [language guide](Languages.md) lists the supported data domains.
- Python check authors can choose supplied or canonical dictionary order. Comparisons distinguish positive and negative floating-point zero. Use the [migration examples](CLI.md#input-order-and-numeric-values) for existing cases.
- Verification highlights the first counterexample and suggests the next command. Export a Python regression test and preview the verified examples as a preservation case on the exact repaired files. [Walkthrough](Beta1.md#keep-a-repair-working-across-changes)
- `reprova suite` and `sdk.verify_suite` run a collection of reviewed case and patch pairs. Plan mode previews all entries. Each comparison retains its own evidence and can be inspected independently.
- The read-only GitHub workflow checks the PR state, branch and both revisions before showing a verdict. CI can emit a limited JSON receipt for use in other steps. Regenerate the workflow in a disposable checkout and review the differences before updating an existing installation.
- The [1.x compatibility policy](Compatibility.md) identifies supported CLI, schema and SDK interfaces. The new distribution checker verifies release artifacts and can compare a saved registry response offline.
- Patch reads and patched snapshots enforce size limits. Evidence validation rejects linked manifests and incomplete inventories. Explicit patch replay preserves commit scope and requires access to the original commits.

## Upgrade and rollback

1. Record the current package and Docker image IDs. Retain the original distributions and evidence. Use a separate environment for this build.
2. Refresh the shared JavaScript and TypeScript runner with `reprova setup --language javascript --rebuild`. The updated recipe pins the Node build image, refreshes Vitest and its dependencies, and disables npm install scripts. Rebuild dependent custom images separately. Existing local image tags are reused until you request a rebuild.
3. Validate each case. Resolve ambiguous Python argument order, JS numeric limits and unsupported Java or Go values. Prefer a supplied framework test for unsupported types.
4. Reverify important historical decisions with the corrected release. A different worker or generated-test digest requires the original environment for historical replay. Keep both records.
5. Test a known good fix and a known regression in a disposable project. Compare the selected check IDs, inputs, findings and revision scope before changing any CI pin.
6. To roll back, restore the previous environment, reviewed workflow revision and images. Leave existing evidence intact. See [release recovery](Publishing.md#recovery) for registry reconciliation.

## Qualification boundaries

Release checks cover the installed CLI, deterministic repairs and regressions, evidence replay, hosted workflows and language-specific containers. The engineering and security review was internal. Use the [independent developer exercise](Independent-test.md), validate representative projects and arrange independent review of runner isolation and data handling before relying on the platform for unfamiliar code.

A successful scoped comparison does not qualify an entire repository. Give reviewers the project test results, exclusions and relevant limitations. Keep automatic discovery advisory and review all model-suggested requirements before use.
