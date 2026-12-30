# Reprova results

Start with `results/1.0.0/README.md` in the local release checkout. The generated files here can contain local paths or repository evidence. Git tracks this guide only. A fresh clone will have the [release notes](../docs/Release-1.0.md), [compatibility policy](../docs/Compatibility.md) and [benchmark sources](../benchmarks/README.md).

## Local records

| Path inside this directory | Contents |
| --- | --- |
| `1.0.0/tests/` | Collection, individual pytest reports and a deduplicated case index |
| `1.0.0/checks/` | Installed package, workflow, compatibility and integrity checks |
| `1.0.0/benchmarks/` | Comparisons, replays, multi-language plan and results, mutation exercise |
| `1.0.0/evidence/` | Archived evidence for the local sample cases |
| `1.0.0/source/` | Source file digests, tree IDs and patches against the base commit and beta |
| `0.1.0b1/` | Beta validation, comparisons, startup measurements and patch |
| `0.1.0a2/` and `0.1.0a2-rehearsal/` | Alpha test matrix and clean installation rehearsal |
| `0.1.0a1/` | Original alpha build variants and installation metadata |
| `benchmarks/` | Historical study index and snapshots grouped by study |
| `archive/` | Earlier development builds and experiments with their original names |

Distributions for the recent versions live in `dist/<version>/`. The CLI keeps active journals in its configured home. The checkout also uses `.reprova/` for local working data. Keep those directories separate from the read-only test reports. The benchmark programs and their reference inputs stay together under `benchmarks/` at the repository root so the scripts and tests can still use their original paths.

## Recording a new run

Use a new directory for each build. From a prepared checkout with the Python extras, Docker runners and test dependencies installed, collect the exact tests and generate a JUnit file. Set `REPROVA_TEST_DOCKER`, `REPROVA_TEST_LANGUAGES`, `REPROVA_TEST_DEPENDENCIES` and `REPROVA_TEST_MCP` to `1` to include optional integration tests.

```sh
python -m pytest --collect-only -q > collected.log
python -m pytest -q --junitxml=run.xml
python -I scripts/check_results.py collected.log run.xml > cases.json
```

Use UTF-8 for redirected output. Pass additional JUnit files or verbose pytest logs after `run.xml` to reconcile separate runs. Include only records from the same tested code. The checker counts each collected node once. It rejects unrecognized nodes and returns a failure if a node is missing, has only skips or failed in any supplied run. Check each process exit status separately. A complete case index cannot rule out a process error after the last test.

Preserve the wheel, source archive and Docker image identities for replay. A release report verifies only its recorded inputs. See the [publishing guide](../docs/Publishing.md) for hosted qualification.
