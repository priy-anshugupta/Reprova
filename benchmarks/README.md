# Replaying two historical bugs

For the separate five-language campaign, see [Phase 2](phase2/README.md).

These are development fixtures with known solutions. They measure behavior in two specific modules under packaged dependencies. The reference changes were public during development. The negative patches were written for this demonstration. Neither case is a blind evaluation of a model.

| Case | Reviewed behavior | Incomplete change |
| --- | --- | --- |
| [Haystack 13507](https://github.com/deepset-ai/haystack/issues/13507) · [fix](https://github.com/deepset-ai/haystack/commit/63dcc3c4eee8db85dd50632ea6f28190a11e14e3) | Reject NaN at construction and when running the ranker in both modes. Keep boundary and finite-invalid controls. | Constructor-only validation misses runtime overrides. |
| [FastMCP 6183](https://github.com/PrefectHQ/fastmcp/issues/6183) · [fix](https://github.com/PrefectHQ/fastmcp/commit/b25a1c5e905538d386f88729d70c598271207375) | Run the same transformed tool twice in one event loop. Check the second result, schema and explicit arguments. | A shallow copy shares the nested list. |

## Recorded Docker results

| Case | Upstream production change | Deliberately incomplete change |
| --- | --- | --- |
| Haystack | [All five checks passed](../docs/examples/reports/haystack-upstream.html) | [Both runtime overrides still accepted NaN](../docs/examples/reports/haystack-partial.html) |
| FastMCP | [All three checks passed](../docs/examples/reports/fastmcp-upstream.html) | [The nested list and schema still changed](../docs/examples/reports/fastmcp-shallow.html) |

Each comparison ran three times on the base and three times on the candidate. The reports include the exact local image IDs, patch digests and test seals.

## Build and run

Start in the Reprova repository. Inspect the Dockerfiles and tests first. Each prepare command requires a fresh destination. It downloads the affected module from the fix commit and its first parent, checks hardcoded SHA-256 digests, and produces a local case and two source-only diffs. Only setup requires network access.

~~~sh
docker build -t reprova-runner:local runner
docker build -t reprova-haystack:3.4.1 benchmarks/haystack
docker build -t reprova-fastmcp:4.1.7 benchmarks/fastmcp
uv run python benchmarks/prepare.py haystack .reprova/ranker
uv run python benchmarks/prepare.py fastmcp .reprova/tools
uv run reprova evaluate --manifest .reprova/ranker/pairs.jsonl
uv run reprova evaluate --manifest .reprova/tools/pairs.jsonl
~~~

Read the individual decisions and unresolved counts. Each manifest should yield one accepted reference and one rejected alternative. Inspect a report with `uv run reprova inspect RUN_ID`. Keep the prepared source, patch and Docker image for replay.

Each snapshot imports its exact historical production module as a top-level file, with supporting code from Haystack 3.4.1 or FastMCP 4.1.7. Each profile uses hand-authored pytest checks. The FastMCP test uses asyncio.run with automatic plugin discovery disabled. Upstream tests, documentation and unrelated files are excluded. Transitive package versions may change on a rebuild. Replay verifies the local image ID. These checks cannot establish repository-wide correctness or an accuracy rate.
