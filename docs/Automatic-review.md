# Check a pull request without a case file

Use [reviewed rules and coverage feedback](Requirements.md) for expected outputs, incomplete-fix counterexamples, optional local interpretation and a second pass on uncovered changes. These options remain advisory.

From a local Git checkout of a public GitHub repository, use the PR number or its full URL. The machine needs Git and Docker with Linux containers. Install this checkout of Reprova in an isolated tool environment with `uv tool install .` before switching to the project. No AI key is needed.

~~~sh
reprova verify --pr 123
reprova verify --pr 123 --json
~~~

For a local branch, replace the PR number with the branch it targets. Both commits must already exist locally.

~~~sh
reprova verify --base main --head HEAD
reprova verify --base main --head HEAD --issue bug.md --json
~~~

The live command checks both GitHub SHAs, fetches missing objects without switching branches, finds the merge base and rechecks freshness after execution. A moved PR or failed freshness check blocks the result. A shallow checkout may need more history. Live checks require a public open PR. Use pinned local commits for merged work. The first Docker image build requires network access. Do not run untrusted code on a sensitive machine. Use a disposable runner for unfamiliar patches.

## Independent issue probes

Without a tracked case, `--pr` uses an authenticated GitHub CLI when available to read up to five linked closing issues. It chooses the first same-repository issue that predates the PR and has no later edit. A moved PR blocks the result. Missing access or no qualifying issue leaves the ordinary probes active. Use `--issue bug.md` with `--pr` or `--base` to supply original text yourself. A local report takes precedence and has no independently established date. The report is limited to 64 KB and generation uses up to 16,000 characters.

For example, put this literal assertion in a Python code block in the report.

~~~python
assert fee(-5) == 0
~~~

For a uniquely identified public function on the original revision, Reprova can check the assertion and try nearby arguments. It never imports report code in the CLI. Reported calls are matched by function name and positional argument count. Literal arguments are data. An explicit non-null equality expectation becomes an advisory assertion. Neighboring calls are comparisons only. A test for the reported case and a probe for an adjacent input need not have the same correct answer.

Markdown, SQL and dotenv profiles extract fenced, indented or inline input examples and vary their context. The Markdown profile tries relevant bundled extensions. SQL probes can compare token structure, splitting and formatting. An extracted snippet can be ambiguous, especially if the report mixes examples of input and output. Read the proposed calls before treating a difference as a bug. Automatic generation uses no language model or candidate tests. The [paired study](../benchmarks/targeted/README.md) compares the two previously supported Markdown and SQL profiles with their issue probes.

## Finding a public call that reaches the change

Base tests can supply pytest fixtures from the test module and parent `conftest.py` files. Reprova follows dependencies, reads literal assignments and public constructors, and can replay up to eight public setup methods on known objects. It supports a final return or yield without teardown. Each call gets fresh state, including for module-scoped fixtures. The original tests and fixture bodies are never imported. Inspect `route.fixtures`, `route.objects` and `route.setup` in JSON. Branches, arbitrary factories, plugins and teardown are unsupported.

For projects with additional Python dependencies, prepare a trusted local image derived from the Reprova Python runner with your approved dependencies already installed. Obtain its full content ID using `docker image inspect --format '{{.Id}}' your-runner:local`. Pass that ID with `--dependency-image sha256:…` on an advisory comparison. The CLI validates the local ID and uses the same image on both sides. It never pulls or installs dependencies from the candidate.

The planner rejects obvious signature, primitive type and literal-option mismatches. Library profiles can exercise additional stateful operations, such as two HTTP request cycles in h11 or updating an indexed collection in Boltons. Use `--no-discovery` to disable the extra operations. Reports put counterexamples first and include a `next_step` field.

Discovery runs automatically on ordinary Python advisory screens, including fixed library profiles. You can compare the default with a second run using `--no-discovery`. Use `--guide` to try more inputs when lines remain uncovered. Tracked cases, approved rules and two-check shortlists retain their own checks.

~~~sh
reprova verify --base main --head HEAD --guide --json
~~~

Suppose `shop.fees._fee` changed and an unchanged function `shop.api.total` calls it through an import alias. Reprova follows imports, explicit re-exports and callers up to three edges back in the original Python tree. A literal argument from an earlier test of `total` can now reach the private helper. A comparison in the helper can supply another boundary input when guidance is enabled.

The planner adds up to 12 observational calls from earlier tests, simple parameter lists, constructors, method calls and signatures. It does not run the source of the tests. The worker runs the selected API in each isolated snapshot. It samples only the first 12 items of an iterator, checking a thirteenth to record truncation. The optional feedback pass shares eight extra inputs across strategies and varies arguments only for calls with valid paired results.

In JSON, `discovery.added` counts extra calls, `discovery.invalid` counts unusable pairs and `discovery.new_head_lines` counts candidate lines reached exclusively by these calls. For each discovered row, inspect `route.chain` for the inferred path, `route.source` for the input source, `constructor` for instance setup where applicable, and `hits.head` for the lines actually executed on the candidate. The chain is a static estimate. A line hit cannot confirm every inferred edge. Ambiguous aliases, dynamic dispatch, complex setup, unsupported outputs and dependencies can prevent useful comparisons. A missing or failed call cannot establish a fix.

See [the 130-PR replay and 26-PR held-out check](../benchmarks/routes/README.md).

### What counts as a hit

Reprova obtains zero-context Git hunk coordinates. An insertion's preceding base line can locate a function for discovery but earns no coverage credit. Each Python call records the changed lines reached in its own revision. Runtime calls during import, module initialization and collection are excluded. The original side can show removed lines and the candidate side can show added lines. The denominator includes changed comments and other lines Python may never execute. This is a trace of Python line events in the test thread. It cannot establish branch coverage, reach into subprocesses, or prove a changed line caused an output.

The JSON includes `issue`, `coverage` with untouched coordinates, and per-row `origin`, `hits.base`, `hits.head` and `covered`. A behavior difference needs repeatable line evidence on at least one side to be actionable. Read the head hits separately when checking a new branch. For untrusted code, tracing inside the same worker is advisory. Updates to the Python worker change its identity. Earlier sealed runs may need their original checkout for exact replay.

## Two levels of evidence

**Tracked contract.** When `reprova.json` is tracked on the target, the ordinary scoped review uses that contract and the merge base. The PR cannot supply a replacement. The normal verification report and exit codes apply. Custom runner images require an explicit review. The local uncommitted case is ignored in automatic mode. Keep using `--case` and `--head` for explicit, pinned workflows.

**Advisory screen.** Without a contract, the tool can look for behavioral changes but cannot decide the intended fix. The generic Python baseline uses changed file names, original source and the first 100 conventional base test files in Git order. It recognizes literal equality assertions on imported public functions, direct doctest examples, simple integer comparisons and single arguments annotated as int, str or bool. It tries adjacent numbers, string and list variations, or both boolean values. This baseline is limited to 24 calls. Additional discovery uses base hunk locations to prioritize functions and their callers. For library profiles, discovery reads up to 80 earlier test files within a 4 MB budget. Complex projects may need `reprova init --auto`.

Three package layouts have built-in check sets that take priority when the corresponding package changes. These are sqlparse, markdown and src/dotenv. Each set contains 20 examples. If multiple such packages change, the first matching profile in this order is used. These expectations are hypotheses about library behavior. Versions and formatting conventions may differ.

The Docker worker runs the same checks once per revision. A changed observation or assertion transition triggers a second run in fresh containers with reversed ordering. An inconsistent repeat blocks the result. The JSON report includes both SHAs, changed and excluded paths, the selected calls, image ID, fingerprints and observed differences. Redirect it to a file for later use. Advisory results do not create a sealed HTML verification report.

| Advisory outcome | Exit | Interpretation |
| --- | --- | --- |
| NEW_MISMATCH | 1 | An example matched on the original and failed on the candidate. Check whether the new behavior is deliberate. |
| BEHAVIOR_CHANGED | 1 | A probe changed or a previously failing example now matches. Inspect the actual input before deciding. |
| REVIEW_REQUIRED | 3 | An example failed on both revisions. It may be an incorrect expectation. |
| NO_CHANGE_OBSERVED | 3 | These probes found no change. This is insufficient evidence to approve the fix. |
| NO_COVERAGE | 3 | No comparable check reached the changed lines, or only untraced observations differed. Expand the test inputs or provide a contract. |
| INCONCLUSIVE or blocked | 3 | A runtime error, unsupported case, unstable result or missing dependency prevents a conclusion. |

Only comparisons with an explicit contract can return a successful verification. A clean advisory screen cannot turn a CI gate green. A probe without an expected result compares typed JSON observations across revisions. The implementation uses the assertion worker's null comparison to capture non-null results and treats matching nulls as observations. The assertion status of that internal comparison never counts as evidence of a defect.

## Optional investigation

When a change adds supported literal tests to sqlparse or Python-Markdown, `reprova verify --pr 123 --author-examples` can compare those examples separately. This optional mode parses the changed test files without executing their code. It recognizes straightforward sqlparse format or split equality checks and Markdown render assertions with allowlisted extension names. It projects up to 12 examples from up to 40 changed test files, using the same production snapshots in fresh containers and repeating both orders. It cannot reproduce arbitrary fixtures or original test semantics. Empty output means no supported examples. Author examples have their own results and never change the advisory verdict.

See the [66-PR study](../benchmarks/blind/README.md) before opting into the two-check shortlist.

~~~sh
reprova verify --pr 123 --shortlist
reprova verify --pr 123 --shortlist --model qwen3:1.7b
~~~

The first form ranks by shared words with the title. The second sends only the title and short labels to a locally installed Ollama model over loopback. The selector can choose two IDs. It cannot write tests, choose expected values, change the patch or issue a verdict. Invalid responses fall back to the rule. Both forms discard coverage. Run all available probes by default. A tracked case cannot be shortened.

## Limits to review

Python only for automatic discovery. The snapshots omit non-Python assets, custom test fixtures, installed project dependencies, and test setup. The tool does not install the project's requirements, run arbitrary build scripts or execute the author's changed tests. A changed file in the snapshot is not proof that a call reached it. Unsupported inputs, methods, decorators, shared state and import layouts can require a reviewed contract. Generated exploratory inputs might be out of domain. Only JSON-compatible return values can be compared. Dependency errors and exceptions are inconclusive.

The source of every candidate runs inside the existing read-only, network-disabled Docker runner. The runner is an execution boundary, not independent proof against malicious code that manipulates pytest inside the container. Review unfamiliar changes on a disposable host. Keep output private when it includes source-derived examples or results.
