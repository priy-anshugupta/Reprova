# CodeAtlas parser evaluation

[Open the local report](examples/atlas/index.html) · [Inspect all 21 decisions and replay IDs](examples/atlas/decisions.jsonl)

Reprova compared seven changes designed to satisfy explicit parser requirements, seven partial fixes and seven regressions. All 21 comparisons produced the expected review decision. All 14 rejections replayed with identical check results on fresh containers. The full set took about 401 seconds of comparison time and 363 seconds of replay on this machine. Parallel work and Docker startup affect these timings.

## Scope

The source came from [CodeAtlas commit 44b5800](https://github.com/priy-anshugupta/CodeAtlas/tree/44b5800b26aba6c2c61c5d5f5c0205f05cffbd00). These seven behaviors were observed on the original parser. The expected results were defined locally and have not been adjudicated by maintainers. They are not GitHub issues or merged PRs. The candidate patches are hand-built development fixtures. No model supplied the expected values.

Each group uses all eight functions from the original test_python_parser.py and three new checks. The primary and companion checks failed on the unmodified parser. The preservation check passed. Each reference change passed all eleven checks. The partial variants fixed the primary alone, and the regression variants broke a previously passing behavior. All eight original checks passed on all 21 variants.

| Behavior | Primary example | Companion example | Behavior to preserve |
| --- | --- | --- | --- |
| Environment reads | Assign a key | Delete a key | Reading a key records it |
| Attribute use | Assign a callback | Delete a callback | Reading a callback records it |
| Literal exports | Replace __all__ | Replace it with an annotated assignment | A single tuple still works |
| URL routes | View named include_summary | View named included_items | A normal view stays visible and include calls stay excluded |
| Nested definitions | Function inside two if blocks | Class inside try and if | Inner function stays local |
| Header calls | Call an if predicate | Enter a context manager | Calls in a function body stay out of module calls |
| Class fields | Two targets share a value | Three targets share a call | Annotated fields stay visible and __slots__ stays excluded |

The first draft of the nested-definition regression fixture also left the primary failing. Reprova reported both problems in run rv_8d45f4eb2b8940e5. That was an extra calibration attempt. I narrowed that intentionally faulty patch to isolate the regression and ran it against the same seal. The 21-row report covers the final variants. No failed production fix was removed from the results.

## What the numbers mean

The final comparisons used 126 fresh Docker executions, followed by 84 executions for repeat verification of the rejected patches. A combined source patch was checked separately with all 21 new examples and eight existing tests together. The proposed changes are limited to python_ast.py and python_facts.py. The proposed tests are a separate diff. The local CodeAtlas checkout stayed unchanged.

The small suite tests specific examples. It does not prove general Python semantics, such as dynamic export lists, augmented assignments or every possible control-flow structure. The intentionally faulty changes are known in advance. This exercise cannot establish an independent model success rate, replace independent reviewer labels or estimate accuracy on other projects.

## File retrieval

Each query used the same scenario title and approved Python production inventory. Test code, diffs and judgments were excluded. A hit means the changed file appeared somewhere in the delivered excerpts. It does not mean the right lines or solution were found.

| Retrieval mode | First run | After identifier handling |
| --- | --- | --- |
| Built-in lexical | 6 of 7 | 7 of 7 |
| CodeAtlas only | 4 of 7 | 4 of 7 |
| Hybrid | Not run | 7 of 7 |

[First measurements](examples/atlas/retrieval.json) · [Second measurements](examples/atlas/retrieval-final.json)

The initial lexical search split __all__ into a common English word. The revised tokenizer preserves identifiers with underscores or internal capitals. Hybrid search alternates bounded excerpts from each provider. It added no file hits over the updated built-in search on these cases. CodeAtlas remains optional. The queries used for improvement were also used for retesting, which limits generalization.

## Wider Python suite

I ran CodeAtlas's Python suite in disposable Linux containers with networking disabled at test time. The images used Python 3.12 and Git. The first run used MCP 1.30.0 and produced 18 failures. I ran those tests again on the original CodeAtlas revision and reproduced all 18. Seventeen failures involved SDK response shapes. Switching the CodeAtlas test environment to MCP 2.3.0 left one existing launcher failure, with 704 passes and 16 skips. This environment is separate from Reprova's optional MCP server.

The launcher was filtering out the directory containing the current Python interpreter when that directory also contained CodeAtlas. The separate launcher proposal restores that directory only in the CodeAtlas-enabled environment and keeps its shim first. The seven-case report excludes this additional integration fix.

The last full run used the formatted parser changes, 21 new test functions and the separate launcher proposal. **705 passed, 16 skipped and zero failed** in 150.75 seconds with three pytest workers. Skips covered optional parsers, NumPy, native prefiltering and frozen score inputs. The Python linter passed for all four changed files. Three passed formatting checks. The pre-existing formatting differences elsewhere in viewer/live.py were left untouched.

To repeat the broad check with the extracted proposal archive, run `uv run python benchmarks/codeatlas/codeatlas_full.py ../CodeAtlas PATH_TO_PROPOSALS --launcher PATH_TO_PROPOSALS/launcher.diff`. Docker setup installs dependencies over the network. This command does not change the original checkout.

## Reproduce locally

Use Python 3.12, Git, uv, Docker and a local copy of CodeAtlas containing the exact commit. Run from the Reprova root. Choose fresh output paths, and keep the same REPROVA_HOME while rebuilding the reports.

~~~sh
uv sync --locked
docker build -t reprova-runner:local runner
uv run python benchmarks/codeatlas/codeatlas_run.py ../CodeAtlas .reprova/parser-cases
uv run python benchmarks/codeatlas/atlas_report.py .reprova/parser-cases .reprova/parser-report --replay
uv run python benchmarks/codeatlas/codeatlas_bundle.py ../CodeAtlas .reprova/parser-combined
uv run --isolated --with "codeatlas-ctx @ git+https://github.com/priy-anshugupta/CodeAtlas@44b5800b26aba6c2c61c5d5f5c0205f05cffbd00" python benchmarks/codeatlas/atlas_retrieval.py ../CodeAtlas .reprova/parser-retrieval.json
~~~

The scripts read pinned blobs through Git. All candidate changes are applied only in disposable trees. The bundle script runs Ruff to format the proposed changes, checks that the Python AST is unchanged by formatting, then tests and replays the formatted patch. The formatter is part of the development dependencies.
