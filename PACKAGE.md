# Reprova CLI

Distribution `reprova-cli` · Command `reprova` · MIT · Copyright 2026 Priyanshu Gupta

Test a bug fix against the original symptom, a working example and additional behaviors you want to protect. Reprova compares both versions and saves an HTML report with the exact inputs and outputs.

## Install Reprova 1.0

Use Python 3.12 or newer, Git and Docker running Linux containers. Install in isolation with [uv](https://docs.astral.sh/uv/) because the PyPI package named `reprova` is a different project.

```sh
uv tool install "reprova-cli==1.0.0"
reprova --version
reprova --help
```

With pip, activate a fresh virtual environment and run `python -m pip install "reprova-cli==1.0.0"`. The supported 1.x interfaces include the reviewed-case CLI, case v1, comparison JSON, and the Python SDK in [the compatibility guide](https://github.com/priy-anshugupta/Reprova/blob/v1.0.0/docs/Compatibility.md). Keep the project’s own tests in CI.

## Try it

In a Python repository, `reprova verify --pr 123` checks a public open PR using the target branch's tracked contract when available. Without a case it screens selected behaviors and traces changed lines. An authenticated GitHub CLI can supply an earlier linked report. Use `reprova verify --base main --head HEAD --issue bug.md` for a local report. Advisory exit 1 means review a repeatable change with line evidence. Exit 3 means insufficient evidence. Use `reprova init --auto` to define the expected behavior.

```sh
reprova demo --change correct
reprova demo --change first-only
reprova report
```

The first demo builds a missing Python runner using the packaged Dockerfile. This needs network access on first use. The second command deliberately exits 1. The fix handles a repeated coupon but breaks two distinct coupons. Open the report path to see both behaviors. Neither demo requires an AI model.

## Use it in a Python project

Run `reprova init --auto` at the repository root. Provide a function, a failing example with observed and expected results and a known working example. Review suggestions before accepting them. For an existing case run `reprova challenge --auto` to preview additional examples. The optional `REPROVA_JOBS` setting permits up to three simultaneous Docker trials.

```sh
reprova reproduce
# After editing a tracked production file
reprova verify
# Alternatively, supply a patch against a clean original tree
reprova verify --patch fix.diff
reprova review --base main --head HEAD --plan
reprova review --base main --head HEAD
```

For a public GitHub PR, use `reprova review --pr 123` with a GitHub origin and both commits available. Add `--fetch` to request missing commit objects from GitHub. No comments or changes are posted.

## Keep a regression test

Use `reprova export-test RUN_ID --check CHECK_ID --out test_saved.py` for a confirmed Python call. Preview the checks for future changes with `reprova preserve VERIFIED_RUN` in the fixed tree. Use `reprova suite suite.json --json` for a collection of explicit cases and patches.

## Limits

A passing comparison covers the declared examples and selected files only. Keep normal CI. Use trusted code and runner images. The reviewer executes selected code in offline containers, which do not guarantee protection from hostile code. Keep local evidence under `.reprova/` private. Automatic discovery is advisory. AI tools, the local API, MCP and GitHub check submission remain previews. Additional language profiles require separate runner builds.

[CLI guide](https://github.com/priy-anshugupta/Reprova/blob/v1.0.0/docs/CLI.md) · [Source for 1.0.0](https://github.com/priy-anshugupta/Reprova/tree/v1.0.0) · [Report an issue](https://github.com/priy-anshugupta/Reprova/issues)
