# Check a pull request without a case file

From a local Git checkout of a public GitHub repository, use the PR number or its full URL. The machine needs Git and Docker with Linux containers. Install this checkout of Reprova in an isolated tool environment with `uv tool install .` before switching to the project. No AI key is needed.

~~~sh
reprova verify --pr 123
reprova verify --pr 123 --json
~~~

For a local branch, replace the PR number with the branch it targets. Both commits must already exist locally.

~~~sh
reprova verify --base main --head HEAD
~~~

The live command checks both GitHub SHAs, fetches missing objects without switching branches, finds the merge base and rechecks freshness after execution. A moved PR or failed freshness check blocks the result. A shallow checkout may need more history. Live checks require a public open PR. Use pinned local commits for merged work. The first Docker image build requires network access. Do not run untrusted code on a sensitive machine. Use a disposable runner for unfamiliar patches.

## Two levels of evidence

**Tracked contract.** When `reprova.json` is tracked on the target, the ordinary scoped review uses that contract and the merge base. The PR cannot supply a replacement. The normal verification report and exit codes apply. Custom runner images require an explicit review. The local uncommitted case is ignored in automatic mode. Keep using `--case` and `--head` for explicit, pinned workflows.

**Advisory screen.** Without a contract, the tool can look for behavioral changes but cannot decide the intended fix. It reads only file names changed by the PR before selecting inputs. The Python discovery pass reads original source files and the first 100 conventional test files in Git order. It recognizes literal equality asserts on imported public functions, direct doctest examples, simple integer comparisons and single arguments annotated as int, str or bool. It tries adjacent numbers, string and list variations, or both boolean values. Up to 24 distinct calls are considered. Unannotated functions with no suitable examples or integer comparisons may need `reprova init --auto`.

Three package layouts have built-in check sets that take priority when the corresponding package changes. These are sqlparse, markdown and src/dotenv. Each set contains 20 examples. If multiple such packages change, the first matching profile in this order is used. These expectations are hypotheses about library behavior. Versions and formatting conventions may differ.

The Docker worker runs the same checks once per revision. A changed observation or assertion transition triggers a second run in fresh containers with reversed ordering. An inconsistent repeat blocks the result. The JSON report includes both SHAs, changed and excluded paths, the selected calls, image ID, fingerprints and observed differences. Redirect it to a file for later use. Advisory results do not create a sealed HTML verification report.

| Advisory outcome | Exit | Interpretation |
| --- | --- | --- |
| NEW_MISMATCH | 1 | An example matched on the original and failed on the candidate. Check whether the new behavior is deliberate. |
| BEHAVIOR_CHANGED | 1 | A probe changed or a previously failing example now matches. Inspect the actual input before deciding. |
| REVIEW_REQUIRED | 3 | An example failed on both revisions. It may be an incorrect expectation. |
| NO_CHANGE_OBSERVED | 3 | These probes found no change. This is insufficient evidence to approve the fix. |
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
