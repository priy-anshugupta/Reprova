# Phase 2 historical issue replay

[Open the issue review](../../docs/examples/phase2/index.html) or inspect [the JSON results](../../docs/examples/phase2/results.json). Each row links to the original GitHub issue, the fix and its first parent. [sources.json](sources.json) pins the Git revisions, production paths, file digests and patch digest. The Python scripts live here so the source tree can be audited without downloading the repositories.

## What was measured

The cohort consists of five issues each from python-semver, node-semver, shopspring/decimal, JSON-java and date-fns. Selection required an identifiable issue, an accessible fix and behavior that could be checked in a small dependency-free snapshot. Go issues 390 and 406 cover distinct operations in one commit. The 25 issues therefore cover 24 distinct fixes. Results from a single project per language cannot establish language-wide accuracy.

The test authors had access to the issue and upstream fix. These are targeted regression tests. No model independently discovered the defects. We measured Reprova's ability to reproduce and evaluate them. No repository-supplied build scripts or complete upstream suites were run.

Each case has one symptom, one related failing example and one passing control. The symptom and companion must fail for the expected reason three times before the fix and pass three times after it. The control must pass throughout. Only selected production files change. After applying the diff, the harness compares every changed file to the corresponding Git blob in the fix. All verification runs use fresh Docker containers with networking disabled.

Each of the five additional pairs adds a preservation assertion. A second pass compares an upstream fix and an intentionally flawed edit under the same expanded test seal. The bad edit must satisfy the primary and control while missing the related case and breaking the previously passing preservation assertion. These edits are local experiments and do not describe defects in the upstream fixes. Expanded pairs do not add new issues to the count.

## Reproduce locally

Use Python 3.12, Git, uv and Docker with Linux containers. Start at the project root. The first commands use the network to install packages, build runner images and fetch public Git objects. The bare repositories stay under the ignored .reprova/p2 directory.

~~~sh
uv sync --locked
docker build -t reprova-runner:local runner
docker build -t reprova-node:local runner/node
docker build -t reprova-java:local runner/java
docker build -t reprova-go:local runner/go
uv run --locked python benchmarks/phase2/fetch.py
~~~

Run all cases, challenges and the evidence audit sequentially. The report command writes the local HTML and JSON review in docs/examples/phase2. If a run fails, correct the reported setup or snapshot issue before generating a new review. Keep the evidence journal under the same REPROVA_HOME throughout.

~~~sh
uv run --locked python benchmarks/phase2/replay.py
uv run --locked python benchmarks/phase2/challenges.py
uv run --locked python benchmarks/phase2/report.py
~~~

For one language use `replay.py typescript`. For one issue use `replay.py go-406`. The same case ID selects a pair in `challenges.py` when it is listed in EDITS. The static report includes recorded run IDs, verdicts, image IDs and seals. Raw phases remain in the local journal. Rebuilding an image or upgrading a worker changes the seal. A new benchmark run creates fresh evidence.

## Scope and troubleshooting

- Python hash randomization and memory addresses in pytest assertion explanations produced uneven diagnostics even with three failures. The final assertions isolate the boolean condition from process-dependent values. Reprova keeps strict stability checks and identifies the fields that differ.
- TypeScript 3129 includes the byte-identical rounding helper at both its old and new import paths on both trees. This isolates the operation change from a helper rename. TypeScript 3730 uses a controlled clock and a Date subclass with a two-hour offset to exercise the date-extension behavior. Its dependency closure uses strict TypeScript checking.
- The Python challenge checks the subclass and replacement value. An earlier assertion only checked the type, so returning the unchanged instance evaded that assertion. The separate preservation check still rejected the patch.
- The first Windows archive attempt converted line endings. The harness turns off Git autocrlf during export. The source lock rejects changed bytes.
- This is a development benchmark with known answers. It cannot estimate production false-approval rates, model quality, whole-repository compatibility or security of untrusted code.

