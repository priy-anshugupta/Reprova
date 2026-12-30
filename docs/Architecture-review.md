# Reprova architecture and trust review

Scope covers the Python advisory CLI, local requirements model, evidence scoring, Docker runner and package checks for the 130-PR study. This is an internal code review and functional test record. External security review, hosted workflow execution for this revision and human trials remain open.

## Decisions and controls

The fixture planner accepts up to six objects and eight setup operations on known public methods. It rejects unknown calls, cycles and teardown. Inside Docker these methods can still have side effects, so use a disposable machine and trusted image. The optional dependency image must already exist locally and match the full content ID typed by the operator. No project-controlled package installation was introduced. Tests cover source selection, unsupported fixture operations, isolation across calls and mismatched runner IDs. This review did not involve an outside assessor.

The entry point planner reads base Python syntax and Git line coordinates. A fixed adapter resolves public members and checks that the imported module comes from the selected source path. The same adapter and arguments run in both containers. Coverage feedback cannot change routing instructions, class constructors or module names. These checks limit unintended execution but cannot authenticate arbitrary Python code running in the same process. See the [discovery study](../benchmarks/routes/README.md).

| Boundary | Failure to prevent | Current control and check |
| --- | --- | --- |
| Original report → expected outputs | An unsupported assumption silently becomes a rejection | The requirements path accepts literal single-argument equality examples and rejects unsupported statements. A local model can propose a compatible enum entry. Verification requires an explicit rule and a local report. The CLI cannot execute a model response. |
| Model connection | A private report goes to a remote provider | Off by default. The requirements client uses loopback, ignores environment proxies, checks installed model metadata, limits response size, and fails closed on invalid selections. Tests exercise remote tags, invalid and oversized responses. Use a trusted local daemon. Metadata alone cannot guarantee its behavior. |
| Base API → independent inputs | A candidate or its tests choose the expected result | Discovery uses base files and report examples. Changed coordinates steer observational inputs. A tracked target case wins. Any separate author examples stay outside the decision. |
| Coverage → decision | An unrelated test lends its line hit to a failing example | Validate hits against the Git hunk for that revision. The repaired example and counterexample each need their own candidate hits. A stable explicit control and repeat in reverse order are required. Invalid requirement rows block the claim. |
| Candidate → machine | Unfamiliar code runs with host permissions | Advisory mode uses separate Docker containers with no network, a read-only mount and root filesystem, unprivileged UID, dropped capabilities, no new privileges, and time, process, CPU and memory limits. The image is resolved to its content ID. No trusted-local mode for automatic verification. |
| Parallel runs → evidence | Scheduling or test order changes a verdict | Separate containers and snapshots. Compare results in revision order. Recheck the original rows on expansion. A changed signal requires identical reverse-order evidence. The controlled benchmark checks equality of sequential and concurrent runs. |
| Repository → validation | A test workflow publishes the package | Test workflow checkout is pinned and disables persisted credentials. The publish template remains outside active workflows. This revision was tested locally. |

## Remaining risks before distribution

1. **High.** Python under test shares its process with instrumentation. Traces and observations are diagnostic evidence, unsuitable as a security boundary against hostile code. Use isolated disposable runners without secrets. Review runner images and build inputs before execution.
2. **High.** Many real changes received no line evidence. Route these to manual review. Add project-specific public API fixtures and labeled follow-up fixes before considering any automatic approval policy.
3. **High.** The agent overgeneralized on unsupported requirements. Keep the explicit approval step. Never accept a proposal solely because it agrees with two examples. The simple rule catalog excludes exceptions, multiple parameters and stateful behavior.
4. **Medium.** Two identical runs can miss intermittent failures. Changed-line hit counts include non-executable lines in the denominator and cannot establish causal relevance. Expanded probes can also trigger ordinary domain errors. These are inconclusive.
5. **Medium.** Evidence files contain hashes of values. Low-entropy hashes are not anonymization. The retained breadth artifacts come from public code. Keep private reports and local JSON output private.

## Checks performed

- `uv audit --locked` reported no known vulnerabilities or adverse project statuses across 56 packages. This is a point-in-time dependency check. It excludes the container operating system and the separate benchmark environment.
- The [requirements tests](../tests/test_requirements.py) cover contradictory and ambiguous inputs, advisory behavior, model boundaries, per-call evidence and a real Git/Docker comparison. The [breadth tests](../tests/test_breadth.py) recompute the recorded totals from retained evidence and check disjointness against earlier cohorts.
- [Benchmark methods and limitations](../benchmarks/breadth/README.md) and [independent testing protocol](Independent-test.md) define separate quality checks. Passing local tests cannot establish external adoption.
