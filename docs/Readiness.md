# Reprova release readiness

See the [results directory](../results/README.md) for the versioned test records, release comparisons and historical benchmarks.

**[Reprova CLI 1.0.0](https://pypi.org/project/reprova-cli/1.0.0/)** · [Scope and qualification](Release-1.0.md) · [1.x public interfaces](Compatibility.md) · [Hosted checks](https://github.com/priy-anshugupta/Reprova/actions/workflows/test.yml). The records below describe earlier revisions. Independent user trials and external security review are still pending.

## Historical records

**[Alpha 0.1.0a1](https://pypi.org/project/reprova-cli/0.1.0a1/)** is available for early feedback on trusted repositories. All four [checks on the release tag](https://github.com/priy-anshugupta/Reprova/actions/runs/52734648617) passed. The [publishing workflow](https://github.com/priy-anshugupta/Reprova/actions/runs/52734648638) uploaded the wheel and source archive through PyPI Trusted Publishing. Both downloads matched the tested artifacts byte for byte. No outside developer feedback or independent security assessment has been received.

[Current validation records](../benchmarks/readiness/README.md) cover argument filtering, stateful calls, reviewed policies for historical fixes, agent calibration and a narrow diff timing measurement. The locked dependency audit reported no known advisories in 56 packages.

The [entry point study](../benchmarks/routes/README.md) adds 26 held-out PRs and replays the original 130 with unchanged baseline observations. The results support using discovery for review. A change may still be untested, and a reached line does not establish correct behavior.

## Earlier validation history

See the [130-PR evaluation](../benchmarks/breadth/README.md) and [architecture and trust review](Architecture-review.md). Independent labels for real-world correctness remain outstanding.

**Issue-driven screening, 30 December** — The [new 54-PR study](../benchmarks/targeted/README.md) measured 21 repeatable differences with changed-line evidence against zero for the fixed probes. These are advisory signals. They have no independent correctness labels. The installed CLI also identified an earlier linked issue on Markdown #1688. There has been no distribution or remote workflow execution of this revision.

**30 December 2026** — The [blind cohort](../benchmarks/blind/README.md) exposed a coverage gap in fixed probe sets. The [automatic screen](Automatic-review.md) remains advisory. The revised workflow includes its Docker tests locally. The previously linked hosted runs predate this work. No new branch push, external invitation or release was made during this evaluation.

**Decision on 29 December 2026 — validate on a separate branch.** The CLI and Python API can be tested from an installed wheel. PyPI publication remains on hold. The main branch and release tags are unchanged.

The [historical CI evaluation](../benchmarks/natural/README.md) uses two additional upstream pull requests. Earlier revisions passed the recorded PR workflows but failed a related example. Later revisions passed the identical checks. The [outside test](Independent-test.md) is ready for volunteers. No outside responses have been collected.

## What the verdict means

A developer supplies a report, an observed result and an approved set of behaviors. Reprova executes those checks against a baseline and a candidate production change. A passing result covers those files, inputs and the recorded environment. A failure includes a concrete example. Users still need ordinary CI and review of the specification.

[Installed CLI walkthrough](CLI.md#start-in-your-own-project) · [Real PR report](examples/reports/jmespath-411.html) · [Docker release observations](examples/release-v2.jsonl) · [Broader improvement plan](../IMPROVEMENT.md)

## Architecture changes

| Risk found | Change | Evidence or residual limit |
| --- | --- | --- |
| A nested integer could satisfy an expected boolean | The generated Python assertion compares types at each level. It is included in exported tests. Failure recording excludes values that would change type when converted to JSON. | A generated check expecting `{"values":[true]}` used to pass for `{"values":[1]}`. The [regression tests](../tests/test_package.py) cover nested booleans, floats, integers and tuples. |
| The same test order can conceal shared state | Protocol v2 requests original, reverse and original order for the three Python trials. The worker result must show the requested setup order. Disagreement prevents verification. | A Docker regression test simulates a fix that works only after a control call. The candidate is marked unstable. Two orders cannot rule out every dependency. Native test frameworks retain their existing order. |
| Ambiguous inputs or an unrelated assertion can mislead the scorer | JSON cases reject duplicate keys and non-finite numbers. The Python worker reports the full test path relative to the snapshot. Local and CI JSON cases use the same decoder. | This does not authenticate code running in the worker. Use reviewed code and trusted images. |
| Reports can overstate the scope | Results flag missing companion examples, inconsistent trials and separate author tests. Requested author-test failures are called out independently. | An independent verdict can pass even when a separately run author test fails. Read those results before merging. |
| Replaying a contradictory result could save a second verdict | Replay checks the prior decision, reproduction and typed rows before committing the new evidence bundle. Protocol and order are part of the seal. | Old reports remain readable. Replay older bundles with their original code and environment, or rerun as fresh v2 comparisons. A journal on a writable host is not an external attestation. |
| Code can move during verification | Tracked edits check HEAD and the diff again. Live PRs recheck both commit IDs and open status. Transient metadata reads retry up to three times. | No live verdict when freshness cannot be confirmed. Untracked files are outside a working-tree comparison. |
| Large projects pay a process startup cost per file | The shared [reader](../src/reprova/trees.py) verifies mode, path, individual size and total size before a single batch object read. The agent uses the same reader with tighter size limits. | [Snapshot tests](../tests/test_snapshots.py) cover missing paths, binary bytes, repeated blobs and truncated output. Very long path sets require multiple inventory requests. |
| A fresh installation needed files from a checkout | The wheel contains runner recipes, the Node dependency lock, reports and a manual workflow template. Automatic setup builds from an isolated directory containing only the necessary packaged files. | Git and Docker with Linux containers are external prerequisites. The first build can download dependencies. Existing tags are reused. Explicit rebuilding changes the runtime identity. |

### Snapshot measurement

The [snapshot benchmark](../benchmarks/snapshot_speed.py) loaded 568 Python files from [Haystack at 30ba18c](https://github.com/deepset-ai/haystack/tree/30ba18c590a18dcb4f004eaa72c2d6c9626c982c). The tracked-file logic from Reprova `5582d18` made 1,136 Git calls in 190.515 seconds. The batched reader made three calls in each run, taking 0.594 seconds before and 1.250 seconds after the comparison. Both returned the same ordered paths and all 6,691,033 bytes. These [local observations](../benchmarks/natural/snapshot.json) measure the Git read stage alone on a warm Windows checkout with other activity running. The separate [Docker benchmark](../benchmarks/natural/README.md#time-for-repeated-trials) measures comparison time.

Run `uv run --locked python benchmarks/snapshot_speed.py --fetch` to repeat the comparison. The command downloads the pinned Git objects into an ignored directory and reads the Python files under `haystack/` and `test/` without executing them. The baseline launches two processes per file and can take several minutes.

### Real GitHub check

The installed wheel ran [JMESPath #411](https://github.com/jmespath/jmespath.py/pull/411) directly through the public `jmespath.search` API. The case uses three checks and no benchmark adapter. The original commit reproduced both membership errors. The proposed production edit fixed both. Exact boolean membership kept working. Three fresh Python containers ran per revision. This revisits a case from the earlier pilot and does not increase the pilot sample.

To repeat the recorded comparison with the Git objects in a local checkout, run the following from the Reprova repository.

~~~sh
reprova review --case docs/examples/jmespath-411.json --repo PATH_TO_JMESPATH --base 2812594e69d43098ef60f81f4efc404c071b0418 --head 223379c8457f0238fec1bfaed355c8c31fc61270
~~~

For a fresh live plan, use `--pr 411 --fetch --plan` instead of the two revision options in a repository with a matching public GitHub origin. Check the new scope and PR state before executing. Both revisions and the full file inventory are in the [saved review](examples/reports/jmespath-411.html).

## Installation and release gates

The local build produced a wheel and source archive. Both passed `twine check --strict`. The wheel included all four Docker recipes, the Node manifests, both HTML templates and the consumer workflow. A Docker build using the wheel's Python recipe succeeded. A separate `uv tool install .` in an isolated tool directory installed the executable and passed `reprova doctor`.

### Hosted checks and local walkthrough

The [GitHub Actions run on b7aca9e](https://github.com/priy-anshugupta/Reprova/actions/runs/52550175838) passed all four jobs. The default Ubuntu job collected 228 tests, with 189 passed and 39 skipped in its first invocation. The Docker and MCP invocation passed 26 tests. Separate jobs covered JavaScript, TypeScript, Go, Java and dependency profiles. The invocations overlap, so adding their counts would overstate coverage. The [fixture workflow](https://github.com/priy-anshugupta/Reprova/actions/runs/52550177483) also passed on the validation branch with the optional historical environments disabled. Neither run published a check on a consumer PR.

On Windows a fresh clone of that revision and an isolated `uv tool install .` passed the [volunteer exercise](Independent-test.md) for the coupon bug. Setup reused an existing local Docker image. The complete change passed, reproduction confirmed the original failure, and the incomplete change returned exit code 1 with both a regression and a partial fix. The HTML file at the printed path contained both findings and the expected and observed values. This maintainer walkthrough provides no independent human feedback.

From the installed SDK in Docker, a candidate that returned `{"flags":[1]}` received `CHANGES_REQUIRED`. A candidate returning `{"flags":[true]}` received `VERIFIED_FOR_SCOPE` under the same examples. The CLI exercise below also passed with a fresh Git repository. The two active workflows, the generated workflow template and the inactive publication example passed actionlint 1.7.12.

1. From the repository root run `uv sync --locked --all-extras` and `uv build --out-dir dist/preview`. Install just the resulting `reprova_cli` wheel in an empty Python 3.12 environment. Avoid older wheels in the parent directory.
2. Run the installed environment's Python with `-I scripts/check_package.py`. It checks packaged runner files against the source, initializes a temporary repository, rejects a partial fix to negative fees and accepts a complete commit. It uses Docker and never publishes anything.
3. Run `python -I benchmarks/release.py NEW_RESULTS.jsonl` in that environment. The [v2 run](examples/release-v2.jsonl) recorded nine decisions, including three accepted patches and six rejections. All six rejections replayed. The first-code shortcut has an explicit additional requirement. Every finding must match the expected set.
4. Exercise native languages, prepared dependencies, API and MCP transport per the [validation guide](Validation.md). Check the [consumer workflow](../src/reprova/review.yml) with a reviewed revision in a test repository before recommending it to maintainers. Local workflow lint cannot verify remote permissions or runner setup.

## Release policy

- **License**. The owner approved the [MIT license](../LICENSE) with copyright 2026 Priyanshu Gupta.
- **Identity**. The [existing reprova distribution](https://pypi.org/project/reprova/) is another project. The approved distribution name is `reprova-cli`. The command and Python import remain `reprova`. Install in isolation.
- **Publication**. The [release workflow](../.github/workflows/publish.yml) tests the wheel and source archive. Pushing a new matching version tag on a commit from main starts [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/) and creates the GitHub release. Manual runs are rehearsals. See the [release process](Publishing.md).
- **Validation**. Before broad adoption, have maintainers judge unfamiliar fixes without seeing benchmark answers. Record missed issues, false rejections, setup time, and whether reviewers keep the exported tests. The small [selection experiment](../benchmarks/pr_pilot/results.md) supports keeping one optional investigation agent. It cannot establish universal correctness or demand.
