# Public PR pilot results

Reprova reproduced the original symptom in **10/10** cases. **9** heads passed the approved scope. **1** required changes.

These are scoped measurements on pinned revisions. Neither an open PR nor a closed PR establishes correctness. The [protocol](README.md) describes selection, checks, exclusions and limitations. [Machine-readable evidence](results.json)

## Real pull requests

| PR | At capture | Check | Primary before → head | Result |
| --- | --- | --- | --- | --- |
| [more-itertools/more-itertools #1408](https://github.com/more-itertools/more-itertools/pull/1408) | open | overshoot by one then rewind one | `[2]` → `[]` | VERIFIED_FOR_SCOPE |
| [more-itertools/more-itertools #1397](https://github.com/more-itertools/more-itertools/pull/1397) | closed | large to small | `[1e+16, 0.0]` → `[1e+16, 1.0]` | VERIFIED_FOR_SCOPE |
| [more-itertools/more-itertools #1389](https://github.com/more-itertools/more-itertools/pull/1389) | closed | string middle | `"iterator_repr"` → `"bc"` | VERIFIED_FOR_SCOPE |
| [more-itertools/more-itertools #1413](https://github.com/more-itertools/more-itertools/pull/1413) | closed | weighted sample of one | `"IndexError"` → `[]` | VERIFIED_FOR_SCOPE |
| [more-itertools/more-itertools #1368](https://github.com/more-itertools/more-itertools/pull/1368) | closed | empty pair window | `[null]` → `[]` | VERIFIED_FOR_SCOPE |
| [jmespath/jmespath.py #411](https://github.com/jmespath/jmespath.py/pull/411) | open | true in numeric array | `true` → `false` | VERIFIED_FOR_SCOPE |
| [jmespath/jmespath.py #393](https://github.com/jmespath/jmespath.py/pull/393) | open | quoted identifier after dot | `2` → `6` | CHANGES_REQUIRED |
| [python-humanize/humanize #567](https://github.com/python-humanize/humanize/pull/567) | closed | negative one | `"-1th"` → `"-1st"` | VERIFIED_FOR_SCOPE |
| [python-humanize/humanize #579](https://github.com/python-humanize/humanize/pull/579) | open | large voltage | `"1.00 x 10⁵⁰V"` → `"1.00 x 10⁵⁰ V"` | VERIFIED_FOR_SCOPE |
| [pypa/packaging #1643](https://github.com/pypa/packaging/pull/1643) | open | empty text | `[""]` → `[]` | VERIFIED_FOR_SCOPE |

## Does a second agent catch more shortcuts?

9 synthetic partial fixes passed the original example and control. Each method selects from six approved checks. The last row removes the two-check budget. Times cover local model requests, including load and contention. They exclude shared test execution and are not end-to-end speed measurements.

| Selection method | Detected | Model calls | Tokens in + out | Model seconds |
| --- | ---: | ---: | ---: | ---: |
| First two after shuffle | 5/9 | 0 | 0 | 0.0 |
| One investigator | 6/9 | 9 | 2096 | 78.9 |
| One investigator with second pass | 6/9 | 18 | 4381 | 150.3 |
| Investigator and independent reviewer | 7/9 | 18 | 4210 | 154.4 |
| Reviewer alone | 5/9 | 9 | 2114 | 75.5 |
| All six approved checks | 9/9 | 0 | 0 | 0.0 |

Uniformly sampling two distinct checks would catch **5.33 of 9** in expectation, calculated over all 15 pairs for each bug.

## Which cases changed?

IDs below refer to the zero-based options in [cases.py](cases.py). A check mark means a selected example exposed the local edit.

| PR | Exposing IDs | One | Second pass | Two | Outcome vs one |
| --- | --- | --- | --- | --- | --- |
| #1408 | 0, 4 | 5, 2 ✗ | 5, 2 ✗ | 5, 0 ✓ | Gain |
| #1397 | 1 | 1, 5 ✓ | 1, 5 ✓ | 1, 2 ✓ | Tie |
| #1389 | 1, 2, 5 | 5, 2 ✓ | 5, 2 ✓ | 5, 3 ✓ | Tie |
| #1413 | 1, 4 | 2, 5 ✗ | 2, 5 ✗ | 2, 5 ✗ | Tie |
| #1368 | 1, 5 | 1, 2 ✓ | 1, 2 ✓ | 1, 2 ✓ | Tie |
| #411 | 2, 4 | 2, 4 ✓ | 2, 4 ✓ | 2, 4 ✓ | Tie |
| #393 | — | — | — | — | Upstream head failed a required check |
| #567 | 1, 4 | 4, 3 ✓ | 4, 3 ✓ | 4, 2 ✓ | Tie |
| #579 | 2, 3 | 0, 4 ✗ | 0, 4 ✗ | 0, 4 ✗ | Tie |
| #1643 | 0, 5 | 5, 1 ✓ | 5, 1 ✓ | 5, 3 ✓ | Tie |

## Sensitivity to option order

The same cases were scored twice. Only the order offered to the model changed.

| Method | First order | Second order |
| --- | ---: | ---: |
| First two after shuffle | 5/9 | 5/9 |
| One investigator | 6/9 | 6/9 |
| One investigator with second pass | 6/9 | 6/9 |
| Investigator and independent reviewer | 7/9 | 6/9 |
| Reviewer alone | 5/9 | 7/9 |
| All six approved checks | 9/9 | 9/9 |

Second-order gains over one investigator on PR IDs [1389]. Losses on [1413].

## What did the authors' tests already catch?

Each changed test function ran on the submitted production edit and the local weakened version. Counts include all parameters and describe a single trial. Three trials agreed. These are selected tests from each PR, not full CI.

| PR | Tests | Head failures | Partial fix failures |
| --- | ---: | ---: | ---: |
| #1408 | 2 | 0 | 1 |
| #1397 | 1 | 0 | 0 |
| #1389 | 1 | 0 | 1 |
| #1413 | 1 | 0 | 0 |
| #1368 | 1 | 0 | 0 |
| #411 | 2 | 0 | 1 |
| #567 | 28 | 0 | 4 |
| #579 | 72 | 0 | 1 |
| #1643 | 12 | 0 | 1 |

Both versions passed these tests on #1397, #1413, #1368.

Additional detections among those survivors only

| Method | First order | Second order |
| --- | ---: | ---: |
| First two after shuffle | 1/3 | 1/3 |
| One investigator | 2/3 | 3/3 |
| One investigator with second pass | 2/3 | 3/3 |
| Investigator and independent reviewer | 2/3 | 2/3 |
| Reviewer alone | 1/3 | 2/3 |
| All six approved checks | 3/3 | 3/3 |
