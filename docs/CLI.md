# Using Reprova from the command line

Start with the [quickstart](../README.md#quickstart). Run all commands from the repository root.

The [1.x compatibility guide](Compatibility.md) covers supported interfaces, suite verification and CI receipts. The [review walkthrough](Beta1.md) covers exporting a failing example and protecting the fix in later reviews.

To check a PR before writing a case, run `reprova verify --pr 123`. See [automatic review](Automatic-review.md) for supported Python layouts, interpretation, exit codes and the optional two-check selector.

For the optional investigation agent, mixed commits, challenge rules, patch comparison and standalone tests, use the [review guide](Review.md).

## Start in your own project

From the Reprova checkout run `uv tool install .`. Then change to your own Git project. The installed CLI includes the runner recipes and templates. Install Docker separately and start its Linux engine. Use `reprova setup` to build the default image ahead of time. Use `--rebuild` to refresh an existing tag deliberately. TypeScript and JavaScript share the Node image.

Suppose your committed `fees.py` defines `def fee(n): return n` and fees must never go below zero. Run `reprova init --file fees.py --function fee`. Enter the following answers.

| Prompt | Answer |
| --- | --- |
| Intended behavior | Clamp negative fees to zero |
| Failing arguments | `[-1]` |
| Observed result | `-1` |
| Correct result | `0` |
| Working arguments and expected result | `[1]` then `1` |
| Add a related example | `y` |
| Related arguments and expected result | `[-2]` then `0` |
| Save | `y` |

Review `reprova.json`. Keep `.reprova/` out of version control. The case contains the examples and should be committed only when appropriate. For a `src/` layout the wizard sets the import root. Pass `--include path/to/file.py` repeatedly for additional files to import. The wizard accepts positional inputs. Use the full case format for keyword arguments, fixtures, multiple editable files and other languages.

1. Run `reprova reproduce` on the original code. Expect `REPRODUCED`.
2. Try `return 0 if n == -1 else n`. Run `reprova verify`. It reports a partial fix for `[-2]`.
3. Change the function to `return max(0, n)`. Run `reprova verify` again. Expect `VERIFIED_FOR_SCOPE`.
4. Run `reprova report` for the latest validated HTML path or `reprova report RUN_ID` for a specific comparison.

Plain `verify` uses the original files from HEAD and the combined staged and unstaged diff of tracked files. Run from the repository root. No stashing or checkout is required. Untracked files are excluded. A change to HEAD or to the tracked diff during comparison stops the verdict. When a fix is committed, use `reprova review --base main --head HEAD`. Use `reprova review --pr 123 --fetch --plan` for a public PR inventory before running without `--plan`. Review the selected files and trust the code before executing it.

The demo, reproduce, verify and review commands prepare missing bundled images automatically. Setup can download dependencies. `doctor`, `--plan`, the Python SDK, offline replay and custom images never silently trigger an image build. A Docker failure never switches to host execution.

### Automatic edge cases and faster trials

Use `reprova init --auto` to detect a single top-level Python module and propose related checks after entering the observed failure and one working example. For example, “Clamp negative fees to zero” with -1 and 1 prompts for approval of checks including -2 and 0. Explicit integer cutoffs such as “at least 18” can suggest neighbors for a boolean result. Supported list and text rules include duplicate handling, permutation, surrounding whitespace and case folding. These are heuristics. Confirm the intended domain and expected results. Acceptance defaults to no. When no supported rule applies, the wizard can offer inputs and ask for a result.

For an existing case run `reprova challenge --auto --budget 3`. To save an unapproved proposal use `--out expanded.json` beside the original. Inspect the output and set `approved` to true only if all inferred examples are correct. The file is bound to the original source inventory. For a working-tree edit create the proposal against the clean base first and use `reprova verify --case expanded.json --patch fix.diff` with that original tree available.

Use `REPROVA_JOBS=3 reprova verify` on POSIX, or set `$env:REPROVA_JOBS = "3"` in PowerShell before verification. Values 1 through 3 bound the number of simultaneous Docker trials for a single revision. Default 1. Higher values can triple peak resource demands. Baseline workers always finish before patch evaluation. Trusted host execution and sessions with progress callbacks remain sequential. The result records the chosen concurrency in `timing.parallel_trials`. [Measured comparison](../benchmarks/natural/README.md#time-for-repeated-trials)

### GitHub Actions

Run `reprova workflow` to write a manual advisory workflow in a consumer repository. It refuses to overwrite an existing file. Set the repository variable `REPROVA_REVISION` to a **reviewed 40-character commit** containing this installer in `priy-anshugupta/Reprova`. This requires making that source revision accessible to the runner first. Commit the reviewed workflow and `reprova.json` to the consumer's default branch. From Actions, select **Reprova review** and enter an open PR number targeting that branch. No API write permission is used. The workflow reads the case from the trusted target, runs the production diff in Docker and checks both commits again before displaying a summary. The action supports the default Python image. It does not execute an entire upstream suite.

### Python SDK

Install the project into the calling application's isolated environment with `python -m pip install /path/to/Reprova`. Run `reprova setup` once. The SDK uses Docker and returns the same serializable result as the CLI. A rejection is a result. A blocked prerequisite raises `sdk.Blocked`.

~~~python
from reprova import sdk

baseline = sdk.reproduce("reprova.json")
if baseline["reproduction"] == "REPRODUCED":
    result = sdk.verify("fix.diff", case="reprova.json")
    print(result["decision"], result["run_id"])
~~~

Use a clean original tree for this example. The [supported SDK functions](Compatibility.md#python-sdk) also include `validate`, `inspect_run`, `verify_suite` and `replay`. The SDK uses installed runners and keeps setup explicit.

## Compare several patches

Create a new example directory once. The command refuses to overwrite an existing project. The generated files include the original source, an existing test, a contract and six alternative diffs.

~~~sh
uv run reprova demo --change correct --out cart-lab
uv run reprova reproduce --case cart-lab/case.json
uv run reprova verify --case cart-lab/case.json --patch cart-lab/adjacent.diff
uv run reprova verify --case cart-lab/case.json --patch cart-lab/alternative.diff
uv run reprova history --name coupons
~~~

Each execution creates a new run in `.reprova/`. Set `REPROVA_HOME` to use another location. Use `--json` on reproduce, verify, demo, history, inspect, doctor, export and replay to get machine-readable output. The reporting commands inspect the SQLite journal and verify file checksums.

Use a private directory that you control. Choose a regular directory for the evidence store, with no links for the journal, bundle or its members. When replaying a scoped commit review, keep both commits available even if you also supply the original patch. Reprova rechecks the original scope and exclusions.

You can verify another change against a previously sealed run. Replace RUN_ID with the identifier from reproduce. Replace REVIEW_ID with the identifier from verify.

~~~sh
uv run reprova verify RUN_ID --repo cart-lab --patch cart-lab/first-only.diff
uv run reprova inspect REVIEW_ID
uv run reprova export REVIEW_ID --out evidence
uv run reprova replay evidence --repo cart-lab --patch cart-lab/first-only.diff
~~~

Replay recomputes the tests on the exact original sources, runner and patch. A reproduced rejection is a successful replay. For a reproduction-only bundle omit the patch. Pass `--manifest SHA256` from a trusted export for independent integrity checking. Checksums alone do not authenticate the author. The exported folder includes test code, case inputs, assertion diagnostics, source hashes and report. The original repository and candidate patch stay outside the export. Keep the image available locally, and use the same Reprova checkout.

## Describe your own case

Save JSON or TOML beside the repository. Paths are relative to the case file, unless you pass `--repo`. The file list is an explicit allowlist of UTF-8 files for the selected language, including the tests and package initialization files your project requires. Only files in `source` can change. For Python src-layout projects set `import_root = "src"`. Use `base_sha = "snapshot"` for the listed working-tree bytes, or set a full Git commit for reproducible tracked files.

~~~toml
id = "cart"
repo_path = "./cart-lab"
issue = "AA should cost 900. It costs 800. Different coupons may be combined."
files = ["cart.py"]
source = ["cart.py"]

[[checks]]
id = "one"
role = "control"
rule = "A saves 100"
call = "cart.total"
args = [["A"]]
expected = 900

[[checks]]
id = "duplicate"
role = "primary"
rule = "A repeated code counts once"
call = "cart.total"
args = [["A", "A"]]
expected = 900
observed = 800

[[checks]]
id = "distinct"
role = "preserve"
rule = "A and B can be combined"
call = "cart.total"
args = [["A", "B"]]
expected = 850
~~~

- **control** must pass on both trees. A failure blocks the decision.
- **primary** must exhibit the stated wrong result on the original. A different symptom prevents a positive fix verdict.
- **preserve** records behavior that already works. A new relevant failure is a regression.
- **companion** tests a related requirement that may already fail. If the primary passes but this still fails, the fix is incomplete.

For an existing pytest, replace call, args, expected and observed with `node = "test_existing.py::test_single"` and a specific assertion message substring in `failure`. Include the test file in files, outside source. A control node does not need a failure string. For regression checks without a bug report, supply a control and a preserve check, omit the primary and use `verify --preservation-only`.

### Input order and numeric values

Starting with 0.1.0a2, a Python call whose supplied dictionary or keyword order would change during sorting requires an explicit `input_order` on that check. Use `"preserve"` for insertion order or `"canonical"` for sorted keys throughout nested arguments. For example, this check passes the keys in the order z, a.

```json
{
  "id": "first_key",
  "role": "companion",
  "rule": "Return the first key",
  "call": "sample.first_key",
  "input_order": "preserve",
  "args": [{"z": 1, "a": 2}],
  "expected": "z"
}
```

Python comparisons distinguish numeric types and the sign of floating-point zero. In JavaScript and TypeScript, the Number values `1` and `1.0` are identical. Use supplied framework tests for unsafe integers, negative zero or outputs that JSON cannot represent faithfully. See [alpha 2 compatibility notes](Alpha2.md).

### What verification means

Reprova compiles explicit expected values into framework assertions and hashes the test bytes, source inventory, case and environment. The first comparison reads the candidate after running the base. Each tree runs three times in fresh workers. Python checks share a pytest process per repeat. Reprova records pytest phases and normalizes other frameworks into the same outcome format and refuses a passing verdict for inconsistent, skipped or unrelated required checks. The report covers only the declared checks. A bundle cannot show whether a human author already knew the solution.

| Exit | Meaning |
| --- | --- |
| 0 | Requested evidence obtained or replay matched |
| 1 | Reported symptom absent, or confirmed violation on a change |
| 2 | Invalid input or CLI usage |
| 3 | Blocked, inconclusive, unconfirmed or inconsistent evidence |

For commands supporting `--json`, invalid arguments produce one error object on stdout with `error` and `exit_code`. Keep stderr separate from the JSON stream.

## Git and GitHub

With `verify --pr 123 --head SHA`, the head pin checks that GitHub still reports that revision. The target branch selects the tracked contract even if the current directory contains a different case. Use `--case` or a sealed run ID to select your own checks explicitly.

~~~sh
uv run reprova import-issue PrefectHQ/fastmcp 6183 --out issue.md
uv run reprova verify --case case.toml --head FULL_LOCAL_COMMIT_SHA
uv run reprova verify --case case.toml --head FULL_LOCAL_COMMIT_SHA --pr "owner/repo#123"
~~~

The issue importer reads a public issue through GitHub's API. Review the report for solution hints. Commit verification requires a registered full base SHA. Optional public PR metadata checks the exact head and unique merge base. Have both commits and their history in the local checkout. The verify command reads local commits and leaves your checkout and the pull request unchanged. Review refers to the selected commit, not the current PR state after the run. For this preview, use modifications to existing declared production files only. Mixed changes, added files, deletes, renames and edits to test hooks are unsupported.

## Optional AI drafting

Start a local Ollama service with a model you already have. Pass its exact local model name. Only select files you approve for this service. It receives the issue, names of public functions and selected source excerpts. Drafting is separate from execution.

~~~sh
uv run reprova draft --repo cart-lab --file cart.py --issue cart-lab/issue.md --model qwen3:1.7b --out cart-lab/proposal.json
~~~

Review every proposed input, expected output, observed symptom and rule. Small models can invent input codes or calculate the wrong amount. Correct the JSON, then set `"approved": true` and run `uv run reprova reproduce --case cart-lab/proposal.json`. Changed source bytes invalidate the proposal. The model may supply JSON calls to named module functions only. Reprova constructs the test source. One correction request is allowed on invalid output. Drafts work best for small synchronous functions with JSON inputs and results. Use existing pytest nodes for exceptions and custom objects.

Drafts support named arguments and keyword-only parameters on fixed-signature Python functions. For example, a proposed call to `total(10, fee=2)` uses `"args": [10], "kwargs": {"fee": 2}`. Reprova checks the signature without executing annotations or default expressions. It rejects missing required keywords and duplicate inputs expressed in different argument styles. Use a supplied test for variable-length signatures.

Try the [reviewed billing example](examples/keyword/case.json) with Docker running and the local runner image installed. The first patch fixes only the reported amount and should exit 1. The second handles the companion case too and should exit 0.

~~~sh
uv run reprova verify --case docs/examples/keyword/case.json --patch docs/examples/keyword/partial.diff
uv run reprova verify --case docs/examples/keyword/case.json --patch docs/examples/keyword/correct.diff
~~~

### Optional CodeAtlas

Search defaults to local BM25. CodeAtlas runs on a temporary copy, without hooks, embeddings, a persistent session or modifications to your source. Select it explicitly for search or draft. Add `--fallback` only to permit switching to lexical retrieval. No provider is needed to verify or replay an existing case.

Use `--adaptive` on `search` or `draft` to prioritize a named function's operation and a related test call from the approved files. This local AST pass examines up to three candidate implementation files and three test files. It shares a two-range allowance with explicit CodeAtlas `read_next` hints. It cannot find tests outside the supplied inventory. Draft inputs are production files, so use search on a case that includes test files to inspect test context.

Search returns `status`, `unresolved`, provider attempts, snapshot and excerpt hashes, and delivered character count. An `OK` result means no tracked retrieval gap was detected. It does not certify that the material answers the issue. `PARTIAL` identifies truncation, missing ranges, fallback or another reported gap. The 9,000-character ceiling applies to delivered source text. The upstream token estimate and actual model usage are separate measurements. A stale index or stale source packet gets one fresh attempt. Draft receipts omit excerpt text but retain paths, symbols and digests.

~~~sh
uv run reprova search --case cart-lab/case.json
uv run --isolated --with "codeatlas-ctx @ git+https://github.com/priy-anshugupta/CodeAtlas@44b5800b26aba6c2c61c5d5f5c0205f05cffbd00" reprova search --case cart-lab/case.json --strategy atlas
~~~

## Additional checks

~~~sh
uv run reprova expand --case cart-lab/case.json --seed distinct --policy repeat --out cart-lab/expanded.json
uv run reprova strength --case cart-lab/expanded.json --patch cart-lab/correct.diff
uv run reprova evaluate --manifest cart-lab/pairs.jsonl
~~~

Expand declares an explicit rule. Repeating any item or permuting the seed list must preserve its expected result. Choose `repeat` or `permute` only if the rule holds, review the generated case, then verify it. Strength screens individual arithmetic and comparison mutations on a passing implementation with one execution per variant. It is advisory. Surviving changes may be equivalent. Evaluate reads a user-supplied JSONL file like this, with paths relative to the manifest.

~~~jsonl
{"case":"case.json","patch":"first-only.diff","label":"incorrect"}
{"case":"case.json","patch":"correct.diff","label":"correct"}
~~~

## Explore every small input

After creating cart-lab, generate the 31 ordered sequences of zero to four coupons plus the existing pytest check. The table in [coupons.json](../benchmarks/coupons.json) defines the price for each distinct subset. The empty key means no coupons. Keys follow alphabet order. Review this rule before accepting the generated cases.

~~~sh
uv run reprova matrix --case cart-lab/case.json --domain benchmarks/coupons.json --out cart-lab/matrix.json
uv run reprova verify --case cart-lab/matrix.json --patch cart-lab/adjacent.diff
uv run reprova impact RUN_ID --repo cart-lab --patch cart-lab/adjacent.diff
~~~

Use the verification ID in place of RUN_ID. The report looks for shorter failing subsequences among the recorded checks. It preserves the finding category, keeps the original example and only claims shorter subsequences passed when every one was tested successfully. Enumeration allows at most 100 sequences. Reduction considers one list argument of up to eight items.

Impact follows static imports up to three hops on both revisions and ranks up to 20 nearby test files. Add `--strategy atlas` with CodeAtlas installed to supplement the built-in links. Use `--fallback` to permit built-in results when Atlas fails. File suggestions never change a verdict. Dynamic imports and unregistered files can be missed.

## Let an assistant request a review

Register one case and the specific diffs an assistant may compare. The output file contains local paths. Keep it private and outside the assistant's writable directories when using this as an access boundary. The server trusts its operator and registry. Other tools granted to an assistant can give it broader access.

~~~sh
uv run reprova register --case cart-lab/case.json --patch cart-lab/correct.diff --patch cart-lab/first-only.diff --out .reprova/cart-registry.json
uv run --extra mcp reprova mcp --registry .reprova/cart-registry.json
~~~

Use the second command as a stdio server in an MCP client with this repository as its working directory. The server reads the registry once. The case seal includes the source, checks, worker and Docker image ID. Each patch has its own digest. Register again under a new name if inputs change.

1. Call `reprova_catalog` for the case ID, revision, policy and change IDs.
2. Pass the case ID, revision, policy and a new idempotency key to `reprova_reproduce` or add a change ID for `reprova_verify`. A completed session run ID can also anchor the comparison.
3. Poll `reprova_status` with the returned job ID. Get per-check outcomes through `reprova_evidence`. Use the persistent evidence ID in the local CLI for the full report.
4. Use `reprova_cancel` to stop future trials. The active trial may finish. A completed final trial retains its result.

There is one worker, a maximum of four outstanding jobs and 100 new jobs per server session. Job IDs, ordered events and retry keys persist for the same registry and evidence directory. No model or CodeAtlas dependency is needed.

The [optional localhost API](Local-API.md) shares the registry, runs and job history with MCP. It supports live events, reconnecting, cancellation, inspection and idempotent submission. Run `uv run --extra api reprova api --registry .reprova/cart-registry.json` after registration.

## Compare several reports

Use `uv run reprova gallery RUN_A RUN_B --out review.html` to group verified local evidence by seal. The HTML works offline. Two additional examples show [unstable output](examples/reports/unstable.html) and [a change without a stated fix requirement](examples/reports/unknown-intent.html).

For search and drafting, `--strategy hybrid` interleaves bounded excerpts from built-in search and CodeAtlas. Use `--strategy atlas` to isolate CodeAtlas results. Neither mode silently falls back when the provider fails.

## Review a Git change

The [manual GitHub Actions template](examples/review.yml) assumes a reviewed copy of this project in tools/reprova and a tracked reprova/case.json on the default branch. Install it only in a trusted repository. It checks the selected target and PR head again before showing a summary. It does not publish comments or create a Checks API result.

~~~sh
uv run reprova ci --repo PATH --case reprova/case.json --target TARGET_SHA --head HEAD_SHA --summary review.md
~~~

Use full local commit IDs and a new summary path. The contract comes from the target commit, uses repository-root paths and must refer to the unique merge base or use snapshot. The entire diff must fit the registered production scope. A test change or extra file blocks the comparison. The Markdown summary omits raw values and logs.

## Historical examples

Follow the [benchmark guide](../benchmarks/README.md) to run Haystack and FastMCP in separate Docker profiles. These are small, known historical examples with hand-authored checks.

## Boundaries and development

Use only reviewed projects, profiles, test cases, patches and bundles. Docker runs as a non-root user with networking disabled, a read-only snapshot, bounded scratch space and resource limits. It shares a kernel and cannot guarantee containment or truthful reports from arbitrary code. `--trusted-local` provides no sandbox. The bundled image contains pytest and its dependencies. For other projects, prebuild and review an image containing the needed packages and specify its local tag or digest as `image`. Automatic plugin discovery is disabled. Review local evidence for sensitive data before sharing. History stays local until removed.

~~~sh
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest -q
uv build --wheel
~~~
