# Find incomplete fixes with reviewed requirements

A fix can pass the reported example by handling just that input. Reprova checks the same function on more inputs and reports the first concrete cases that the fix missed. The developer supplies the rule of correctness. The optional local agent helps translate an issue into that rule.

## Try it on a Python change

Use a checkout with a changed public Python function called `fee`, a target branch called `main`, and no tracked Reprova case. In this example, the old version returned the input unchanged. The candidate should clamp negative fees to zero. Put the following in `bug.md` outside the candidate code.

~~~~md
Clamp negative fees to zero. Keep other integer fees unchanged.

~~~python
assert fee(-1) == 0
assert fee(2) == 2
~~~
~~~~

Preview examples without a model. The second command shows the optional local alternative if the model is already installed.

~~~sh
reprova requirements --issue bug.md
reprova requirements --issue bug.md --model qwen3:1.7b
~~~

Inspect the proposed threshold, types and expected outputs. If the rule is too broad, refine the report or use a tracked case. To specify a rule yourself or preview more inputs, use the first command below. Run the second only if the outputs match your requirement. Keep the file unchanged.

~~~sh
reprova requirements --issue bug.md --rule clamp_min:0 --deep
reprova verify --base main --head HEAD --issue bug.md --rule clamp_min:0 --deep --guide --json
~~~

An implementation that returns zero only for `-1` passes both examples. Reprova also checks `-2`, expects zero and reports the candidate's `-2`. The JSON array `requirement.counterexamples` points to row IDs with inputs, expected and observed values, and per-call line hits. For an open public PR, substitute `--pr 123` for the base and head options. Approval requires a local report. Both commands support `--json`.

## Rule catalog

If the intended behavior depends on a special case, use `--rule examples` with a local `--issue`. Include at least three distinct literal inputs to one public function, covering a reported failure, a working control and a different edge case. This mode checks exactly those examples. Omit `--deep`. The requirements agent now asks for clarification when it sees conflicting thresholds, unchanged examples alone or unsupported wording such as consecutive-only deduplication.

Two additional rules are explicitly scoped to the PyPA packaging library. They run an in-memory scenario without an issue file. Use them only when the stated policy applies to the revisions being reviewed.

~~~sh
reprova verify --base main --head HEAD --rule abi_compatibility
reprova verify --base main --head HEAD --rule copy_preserves_state
~~~

`abi_compatibility` checks whether CPython 3.16 tags avoid the GIL-only ABI when free-threaded markers appear alone or after another entry, with a regular interpreter as control. `copy_preserves_state` checks plain ranges and subclasses with slots or dictionaries. It uses in-range membership as control. In both modes a positive outcome is restricted to the samples. Run `--library src/packaging` without a rule for observations alone.

| Rule | Exact meaning |
| --- | --- |
| `clamp_min:N`, `clamp_max:N` | Return the larger or smaller of integer input and N respectively |
| `above:N`, `below:N` | Return whether input is strictly greater or strictly less |
| `at_least:N`, `at_most:N` | Return whether input is greater than or equal, or less than or equal |
| `absolute` | Integer absolute value |
| `trim`, `lowercase` | Python string strip on both ends, or Python lower |
| `deduplicate` | Keep the first occurrence of each integer, in order |

Use at most 6,000 characters, one function, and 1–16 plain literal equality assertions. Include one failing example and a separate known good input. State N in prose as a signed integer of at most six digits or the word zero. Use ordinary positional calls. A function must resolve to one discovered base API. Approved rules cover integers up to a billion in magnitude, strings up to 300 characters, or lists of up to 50 integers subject to the literal size limit. Booleans and integers are distinct. The examples cannot contradict the rule or replace conflicting expectations on the same input.

The default adds nearby values and domain examples up to 32 total. `--deep` expands the approved set up to 40, including wider integer intervals, whitespace characters, capital letters and repeated list elements. It costs additional Docker time. An agent can only select a compatible rule or decline. It sees the original report only. It cannot issue commands, write code, inspect the candidate or approve the result. The existing `--shortlist --model` experiment is a separate two-probe selector. Neither model runs by default.

## Reading the result

- `INCOMPLETE_FIX` requires an explicit example that failed before and passes now, a distinct explicit example that passes on both, and a different approved input that fails now. Both the repaired call and counterexample must execute candidate changed lines. A fresh run in reverse order must match the evidence.
- `SAMPLED_REQUIREMENTS_MET` means all sampled requirement checks passed with candidate line evidence, including the repaired example. It cannot establish unsampled behavior. Other failures remain visible and can require review.
- `NEEDS_CONTROL`, `NOT_REPRODUCED`, `INSUFFICIENT_COVERAGE` and `INCONCLUSIVE` mean the evidence was insufficient. In particular, an unchanged bug cannot demonstrate the required failure-to-pass transition.
- This mode remains advisory. Exit 1 flags evidence for review. Exit 3 gives no automatic approval, including when all sampled requirements were met. Keep a reviewed tracked case for a merge gate.

## Coverage and performance

`--guide` works with or without a rule. After the first comparison, missing lines steer a second pass with up to eight new inputs. It looks at original function comparisons, library inputs and neighbors. It never derives an expected result from a candidate. The extra calls can reveal output changes but cannot establish a wrong output on their own. Inspect `feedback.initial` and `coverage` to see what the pass added. The option cannot be combined with shortlisting.

Use `REPROVA_JOBS=2` to run the two advisory revisions concurrently in separate Docker containers if the machine has enough memory. The default is sequential. A tracked case retains its existing execution policy.

The optional `--library` profiles are `src/click`, `more_itertools`, `src/packaging`, `boltons`, `tqdm`, `src/markupsafe`, `src/attr`, `h11`, `src/semver` and `src/tomli`. These run a fixed API sample on the matching project. Omit `--issue` and `--rule` for these profiles. The existing Markdown, sqlparse and dotenv routes remain automatic.

See [measurements and missed cases](../benchmarks/breadth/README.md) and the [trust review](Architecture-review.md).
