# Reprova evaluation · 130 unfamiliar merged PRs

**Only 35 of 130 comparisons reached an edited line.** Increasing the number of variations on an existing call rarely helped when the initial API selection missed the change. Prioritize discovering relevant entry points and collecting independently labeled real fixes. Keep coverage feedback optional.

## Real projects

The [protocol](protocol.md) preceded collection. We selected ten eligible changes for each of 13 Python projects, excluding previously evaluated PR IDs and heads. The selection used GitHub metadata, production paths, public merged PRs, a title exclusion filter, and a unique merge base. The collector reads a limited page of files per PR. This is a convenience sample. Neither the implementation nor author tests were used to propose correct answers.

[Revisions](pins.json) and [plans](plans.json) were locked before execution. All 130 distinct heads produced at least one valid typed comparison in isolated Docker containers. The project-specific adapters exercise a small cross-section of public behavior. Seventeen PRs had eligible earlier issues. Only one, [python-dotenv #523](https://github.com/theskumar/python-dotenv/pull/523), actually received additional issue probes. Ten of the thirteen profiles use only fixed library examples. No model ran on these PRs.

| Evidence | Initial | With coverage feedback |
| --- | ---: | ---: |
| PRs with candidate line hits | 35 | 35 |
| PRs with repeated differences and same-call hits | 1 | 1 |
| Distinct candidate line hits summed per PR | 244 | 252 |
| Distinct base line hits summed per PR | 238 | 246 |
| Valid input pairs | 1,239 | 2,097 |
| Invalid input pairs | 0 | 150 |
| Repeated changed input pairs | 1 | 3 |

The additional pass selected variations for 126 PRs and improved candidate reach inside one. [Click #3924](https://github.com/pallets/click/pull/3924) was the only comparison with a repeatable observed output change. That is a signal for review. We did not run full upstream suites, establish passing CI, independently label the correctness of those PRs or measure natural incomplete-fix recall.

| Repository | Reached of 10 |
| --- | ---: |
| pallets/click | 3 |
| more-itertools/more-itertools | 0 |
| pypa/packaging | 0 |
| mahmoud/boltons | 3 |
| tqdm/tqdm | 4 |
| pallets/markupsafe | 5 |
| python-attrs/attrs | 7 |
| python-hyper/h11 | 2 |
| python-semver/python-semver | 3 |
| theskumar/python-dotenv | 1 |
| Python-Markdown/markdown | 3 |
| andialbrecht/sqlparse | 3 |
| hukkin/tomli | 1 |

For efficiency the study executed a precomputed pool after the initial calls in each revision. It scored only extra inputs selected using initial line gaps. It checked that the selected inputs were in the pool. A difference triggered a fresh reverse-order run including the pool. The interactive CLI instead runs an additional comparison on demand and verifies original observations match. Retrospective scoring has different state and timing characteristics. Treat the result as an evaluation of the generation strategy. Observational calls use a null placeholder to capture returned values. A raw worker FAIL against that placeholder represents a returned value, not a defect. Invalid calls receive no reach credit.

## Controlled comparison

Seven small Python functions cover two clamps, absolute value, an inclusive predicate, trimming, lowercase conversion and stable deduplication. Each has two correct implementations, two incomplete ones and one unchanged version. The second incomplete implementation fails on a narrow input. All methods had the same two examples. Property tests and generated expectations had the same intended rule. The reference functions in [comparison.py](comparison.py) check the generated outputs. Reprova ran both revisions and a reverse repeat in Docker. [Pytest](compare_pytest.py) ran local synthetic candidates only.

| Method | Incomplete fixes flagged out of 14 | Correct implementations flagged out of 14 |
| --- | ---: | ---: |
| pytest with two examples | 0 | 0 |
| Reprova default approved rule | 8 | 0 |
| pytest with those generated inputs | 8 | 0 |
| Hypothesis with the property | 12 | 0 |
| Reprova wider search after tuning | 14 | 0 |
| pytest with wider inputs | 14 | 0 |

The seven unchanged implementations failed the original examples. Reprova recorded no repaired example and did not call them incomplete fixes. The controlled comparison uses the real rule generator, worker, traces and assessment function, with multiple fixtures in each batch. It bypasses automatic API discovery. The end-to-end CLI test separately uses real Git commits.

Hypothesis 6.179.0 ran through pytest 9.2.0 with deterministic generation, no database, no shrinking, and up to 50 examples per candidate. It used bounded integers, a small text alphabet and short lists. Default Reprova missed six of seven narrow defects. We then added `--deep` with up to 40 inputs using symmetric integer neighborhoods, individual characters and repeated list values. The second result reuses the same fixtures after inspecting failures. **It is a development result, unsuitable for ranking tools.** Both [initial](comparison.json) and [wider](deep.json) records include per-candidate outcomes and counterexamples. The practical benefit here is generating inputs and providing paired evidence. Pytest matched Reprova given those inputs.

For three default batches, the first two timings per batch compare normal order with one and two jobs. Sequential execution took 47.885 seconds total versus 30.043 seconds concurrently, about 37% less. The third timing is the separate repeat. Both execution modes gave identical evidence. These are single-machine timings under variable background load, with no large-project speed guarantee.

## Requirements interpretation

One optional local Qwen3 1.7B model selected an enum from compatible rules using the original report and two assertions. A wrong suggestion includes any rule proposed for an unsupported report. All suggestions required human approval.

| Data | Approach | Correct proposals | Wrong proposals | Abstentions |
| --- | --- | ---: | ---: | ---: |
| [First 14](first-interpretations.json) | Keywords | 4 | 1 | 9 |
| First 14 | Local agent | 8 | 3 | 3 |
| [Same 14 after guard changes](interpretations.json) | Keywords | 4 | 0 | 10 |
| Same 14 after guard changes | Local agent | 9 | 0 | 5 |
| [Fresh 16](holdout.json) | Keywords | 1 | 1 | 14 |
| Fresh 16 | Local agent | 10 | 4 | 2 |

The first error analysis showed that a threshold taken from a sample argument could mimic the intended threshold. We restricted threshold choices to prose and added ambiguity checks. We then froze 16 new hand-authored cases before running them. The model identified 10 of 10 supported rules and proposed a wrong generalization on four of six unsupported reports. Examples include confusing sorted uniqueness with preserving first occurrence, and one-sided trimming with two-sided trimming. The agent path took 38.5 seconds across the holdout versus 0.079 seconds offline. These prompts test interpretation within a small catalog. They give no estimate of bug-finding gains on GitHub. Keep review mandatory.

## Reproduce

Run from the repository root. The first step needs only the local project environment. [Recorded observations](measured.json) omit returned values and raw reports. The scorer checks plan, pin and backend consistency and emits [aggregate results](results.json). These checks cannot authenticate a maliciously replaced set of artifacts.

~~~sh
uv run --locked python benchmarks/breadth/score.py
uv run --locked pytest tests/test_breadth.py
~~~

For a fresh Docker rerun use a clean workspace, authenticated GitHub CLI and available Git objects. The restore script refuses changed issue content. A changed or deleted report may prevent restoration. Existing local cache entries can be reused by the runner. Compare newly generated measurements before updating recorded evidence.

~~~sh
uv run --locked python benchmarks/breadth/restore.py
uv run --locked python benchmarks/breadth/run.py
~~~

For the local synthetic comparisons create a separate environment. Substitute `.reprova/breadth/bench-env/bin/python` on Unix. The comparison harness expects pytest assertion failures on intentionally broken fixtures. Use the resulting JSON for totals. The model trial requires an installed local model. Running these scripts replaces the corresponding experiment results in the checkout.

~~~sh
uv venv --python 3.12 .reprova/breadth/bench-env
uv pip install --python .reprova/breadth/bench-env/Scripts/python.exe pytest==9.2.0 hypothesis==6.179.0
uv run --locked python benchmarks/breadth/comparison.py .reprova/breadth/bench-env/Scripts/python.exe
uv run --locked python benchmarks/breadth/comparison.py .reprova/breadth/bench-env/Scripts/python.exe --deep
uv run --locked python benchmarks/breadth/agent_trial.py qwen3:1.7b --holdout
~~~
