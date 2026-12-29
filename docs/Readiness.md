# Reprova release readiness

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

For the 31 files under `src/reprova` in commit `5582d18`, the per-file reader made 93 Git calls and took 30.16 seconds. The batched reader made two Git calls and took 0.534 seconds. Concatenating the bytes in sorted path order produced the same SHA-256 value in both runs, `10fc7c5ae937b3b3ac39307896f2bdb91b1e45642df0076e8f0849ec8546b6e7`. These are single local observations on Windows with other activity running. They measure snapshot loading only.

### Real GitHub check

The installed wheel ran [JMESPath #411](https://github.com/jmespath/jmespath.py/pull/411) directly through the public `jmespath.search` API. The case uses three checks and no benchmark adapter. The original commit reproduced both membership errors. The proposed production edit fixed both. Exact boolean membership kept working. Three fresh Python containers ran per revision. This revisits a case from the earlier pilot and does not increase the pilot sample.

To repeat the recorded comparison with the Git objects in a local checkout, run the following from the Reprova repository.

~~~sh
reprova review --case docs/examples/jmespath-411.json --repo PATH_TO_JMESPATH --base 2812594e69d43098ef60f81f4efc404c071b0418 --head 223379c8457f0238fec1bfaed355c8c31fc61270
~~~

For a fresh live plan, use `--pr 411 --fetch --plan` instead of the two revision options in a repository with a matching public GitHub origin. Check the new scope and PR state before executing. Both revisions and the full file inventory are in the [saved review](examples/reports/jmespath-411.html).

## Installation and release gates

The local build produced a wheel and source archive. Both passed `twine check --strict`. The wheel included all four Docker recipes, the Node manifests, both HTML templates and the consumer workflow. A Docker build using the wheel's Python recipe succeeded. A separate `uv tool install .` in an isolated tool directory installed the executable and passed `reprova doctor`.

The integration run collected 197 tests and passed all 197 with Docker, native languages, prepared dependency profiles and MCP enabled. During development, 25 additional tests were added and passed in separate runs. The final inventory contains 222 tests. The [package tests](../tests/test_package.py), [Git reader tests](../tests/test_snapshots.py) and [release gate](../tests/test_release.py) cover the additions. This was a set of local runs, not a single clean remote CI run on a release tag.

From the installed SDK in Docker, a candidate that returned `{"flags":[1]}` received `CHANGES_REQUIRED`. A candidate returning `{"flags":[true]}` received `VERIFIED_FOR_SCOPE` under the same examples. The CLI exercise below also passed with a fresh Git repository. The two active workflows, the generated workflow template and the inactive publication example passed actionlint 1.7.12.

1. From the repository root run `uv sync --locked --all-extras` and `uv build --out-dir dist/preview`. Install just the resulting `reprova_cli` wheel in an empty Python 3.12 environment. Avoid older wheels in the parent directory.
2. Run the installed environment's Python with `-I scripts/check_package.py`. It checks packaged runner files against the source, initializes a temporary repository, rejects a partial fix to negative fees and accepts a complete commit. It uses Docker and never publishes anything.
3. Run `python -I benchmarks/release.py NEW_RESULTS.jsonl` in that environment. The [v2 run](examples/release-v2.jsonl) recorded nine decisions, including three accepted patches and six rejections. All six rejections replayed. The first-code shortcut has an explicit additional requirement. Every finding must match the expected set.
4. Exercise native languages, prepared dependencies, API and MCP transport per the [validation guide](Validation.md). Check the [consumer workflow](../src/reprova/review.yml) with a reviewed revision in a test repository before recommending it to maintainers. Local workflow lint cannot verify remote permissions or runner setup.

## Decisions before public distribution

- **License**. The owner approved the [MIT license](../LICENSE) with copyright 2026 Priyanshu Gupta.
- **Identity**. The [existing reprova distribution](https://pypi.org/project/reprova/) is another project. The approved distribution name is `reprova-cli`. The command and Python import remain `reprova`. Install in isolation. The name has not been reserved at PyPI.
- **Publication**. The [PyPI example](examples/publish.yml) is deliberately outside GitHub's workflow directory. It builds a source archive and wheel, checks version and license, and separates the upload from the build. Activation would require owner approval, a protected release environment, an authorized [PyPI Trusted Publisher](https://docs.pypi.org/trusted-publishers/using-a-publisher/) and an intentional release tag. The active workflows contain no package upload step to PyPI.
- **Validation**. Before broad adoption, have maintainers judge unfamiliar fixes without seeing benchmark answers. Record missed issues, false rejections, setup time, and whether reviewers keep the exported tests. The small [selection experiment](../benchmarks/pr_pilot/results.md) supports keeping one optional investigation agent. It cannot establish universal correctness or demand.
