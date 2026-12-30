# Reprova CLI 0.1.0a2 · Local preview

The second alpha was built locally and remains unpublished. The [beta](Beta1.md) and [1.0](Release-1.0.md) include these corrections. The public 0.1.0a1 package does not contain them.

## What changed

- **PR verification.** Adding `--head` to `verify --pr` checks that GitHub still reports the requested head. Reprova loads the target commit’s tracked `reprova.json` even if the local case differs. With no tracked case, it stays advisory. Use `--case` or a sealed run explicitly for a local contract. The report identifies the target case. Replaying a scoped comparison from the pinned commits retains the scope. Optional author tests are separate and are not rerun.
- **JavaScript and TypeScript.** 0.1.0a1 could confuse undefined or NaN with null and could round a large integer input. Generated tests now write a separate observation for each call. Reprova rejects contractual integers outside the safe range of −9007199254740991 through 9007199254740991, negative zero and non-finite numbers. Integral floats and integers share the JavaScript Number domain. Outputs must survive a JSON round trip with their types and values intact. Unsupported runtime values block comparison. Use a supplied test for values outside this domain. The worker and tested code still share a process, so use trusted sources and disposable runners.
- **Python.** In 0.1.0a1, the supplied key order could differ from the order executed. When a Python call contains keys that sorting would move, choose `"input_order": "preserve"` or `"input_order": "canonical"` on the affected check. This applies recursively to positional dictionaries and keyword arguments. Ambiguous cases stop with exit 2. Existing calls already in sorted order need no change. Explicit Python float expectations distinguish the sign of zero, consistent with recorded symptoms. See the [case example](CLI.md#input-order-and-numeric-values).
- **CLI errors.** A command with `--json` now returns machine-readable errors even when the parser rejects a path or argument. Exit 2 means invalid input. Exit 3 indicates a blocked or inconclusive comparison.

## Upgrading

The new optional check field uses Pydantic 2.12 or later. Unused order settings are omitted to preserve the identity of older check inventories. Most older Python cases produce the same generated tests. The native worker and the Python float assertion helper changed. Keep the exact original version, snapshots, patches and runner images for historical replay. Never replace a stored seal to force a match.

For a decision made with 0.1.0a1 that involved a local case and PR pin, non-JSON JS values, large IDs, or order-sensitive Python calls, review the input and repeat verification with the corrected package. Compare the actual check IDs and confirm that the selected case covers the intended behavior.

## Local checks

The regression cases live in [test_alpha2.py](../tests/test_alpha2.py). The full matrix uses the Docker, language, dependency and MCP switches described in the project tests. The release workflow now runs the [deterministic comparisons and replay checks](../benchmarks/release.py) against the built wheel before upload. This is an alpha with a scoped verification guarantee only. Automatic code discovery remains advisory.
