# Incomplete fixes after successful CI

We selected two merged pull requests in PyPA's packaging library with an earlier revision that passed the recorded PR workflows and a later revision that addressed an additional behavior. Both versions are actual upstream code. Neither patch contains a local mutation.

| PR | Earlier revision | What the earlier revision still missed | Follow-up revision | Recorded Test jobs |
| --- | --- | --- | --- | --- |
| [#1555](https://github.com/pypa/packaging/pull/1555) | [62929f5](https://github.com/pypa/packaging/commit/62929f50269e6cc3bcb2d5de3dcab4c7fcf7e215) | A standalone `abi3t` marker still allowed the GIL-only `abi3` tag. | [ae1487b](https://github.com/pypa/packaging/commit/ae1487b6ef0b24cf468f78444c84dbe08d9875c1) | [55 passed, attempt 1](https://github.com/pypa/packaging/actions/runs/44410420731) |
| [#1504](https://github.com/pypa/packaging/pull/1504) | [44e3a65](https://github.com/pypa/packaging/commit/44e3a65b0757bbe19ea8fe2d4b0440e7fa2fad9e) | Shallow copying a version range lost a field stored in a subclass slot. | [5007656](https://github.com/pypa/packaging/commit/500765619f4dec70449550b4a381e9493b4120e8) | [55 passed, attempt 2](https://github.com/pypa/packaging/actions/runs/42742158579) |

For both earlier commits the five recorded PR workflows finished successfully, including Test, CodeQL, Linting, Documentation and Performance Benchmarks. The [1555 workflow record](1555-ci.json) and [1504 workflow record](1504-ci.json) include the commit, URLs, attempt numbers and Test job names. GitHub reports PR workflows against a head SHA and workflows can execute a merge ref. A successful job does not mean every possible test ran. Historical checks were read from GitHub, not reconstructed locally. Failed or unavailable workflow histories were excluded. The second example is a rerun, not evidence of first-attempt success.

Reprova ran three fresh Docker trials on the common original and three on each candidate per comparison. We used the same adapter and examples for both revisions within a pair. The primary symptom and one control passed on both earlier revisions. In both cases a separately specified companion exposed the gap. All three checks passed on both follow-ups. See [1555 results](1555-cases.json) and [1504 results](1504-cases.json).

This is a retrospective demonstration on a selected sample. We saw the later fixes and tests when writing the examples. The two earlier revisions were intermediate work, not releases shipped with a known defect. These cases measure the verifier, not autonomous discovery, general accuracy or the rate of mistakes missed by CI. Neither is a new external user test.

## Repeat

From a reviewed checkout with Git, Docker, uv and an authenticated GitHub CLI for CI history, run the following. Each stage can also run separately. The scripts leave upstream files and execution journals in the ignored `.reprova/field` and `.reprova` directories.

~~~sh
uv run --locked reprova setup
uv run --locked python benchmarks/natural.py --fetch --ci --execute
uv run --locked python benchmarks/trial_speed.py
~~~

GitHub can expire or rerun historical records. The script stops when the API can no longer substantiate the five green workflows and successful test jobs. Running just `--execute` needs only the local Git objects and runner. [Benchmark implementation](../natural.py)

## Time for repeated trials

[Four measurements](speed.json) alternated the schedule in the order 1, 3, 3, 1 on the earlier #1504 commit. The 23-file snapshot included the adapter and 497,543 bytes in total. Both schedules ran all six containers per comparison with the same checks, revisions, patch and recorded rows. Timing starts after preparing the input snapshot. It includes review planning, container execution and report storage.

| Simultaneous trials | Run times | Mean |
| --- | --- | --- |
| 1 | 20.390 s, 22.985 s | 21.69 s |
| 3 | 13.688 s, 16.984 s | 15.34 s |

The measured mean elapsed time fell by about 29% on one Windows Docker host. This small, warm comparison does not predict results on larger projects. Parallelism increases peak CPU and memory demand. The default remains one. Use `REPROVA_JOBS=3` on a machine with sufficient resources.
