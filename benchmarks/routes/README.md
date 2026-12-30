# Does finding callers improve changed-line coverage?

**Yes, on these two samples.** The original public API profiles reached a changed candidate line in 35 of 130 PRs. Adding automatically discovered calls brought that to 55 of 130 (26.9% to 42.3%). On a separate set of 26 older PRs from the same 13 projects the count rose from 6 to 10 (23.1% to 38.5%). Most changes still received no candidate hit.

## Outcomes

| Measure | Replay, profile | Replay, combined | Held out, profile | Held out, combined |
| --- | ---: | ---: | ---: | ---: |
| PRs attempted with valid pairs | 130 | 130 | 26 | 26 |
| PRs reaching a candidate edit | 35 | 55 | 6 | 10 |
| PRs reaching either revision's edits | 35 | 56 | 6 | 10 |
| Distinct edited candidate lines, summed per PR | 244 | 319 | 22 | 29 |
| Valid paired calls | 1,239 | 1,536 | 244 | 286 |
| Invalid paired calls excluded from reach | 0 | 568 | 0 | 87 |
| PRs with repeated differences and same-call hits | 1 | 2 | 0 | 0 |

All 130 original profile observations matched the earlier study, including line evidence. The [earlier feedback pass](../breadth/README.md) reached 35 PRs and 252 candidate lines. This experiment isolates entry point discovery without that pass. Additional lines were reached in 27 replay PRs and five held-out PRs. Calls with an inferred path longer than one symbol reached a candidate edit on 20 replay PRs and two held-out PRs. A speculative chain describes the static reasoning. Per-call line hits are the execution evidence. They cannot prove that every inferred edge ran.

### Which projects improved?

| Project | Replay, of 10 | Held out, of 2 |
| --- | ---: | ---: |
| Python-Markdown/markdown | 3 → 6 | 0 → 0 |
| andialbrecht/sqlparse | 3 → 3 | 2 → 2 |
| hukkin/tomli | 1 → 1 | 0 → 0 |
| mahmoud/boltons | 3 → 6 | 0 → 1 |
| more-itertools/more-itertools | 0 → 4 | 0 → 1 |
| pallets/click | 3 → 4 | 1 → 2 |
| pallets/markupsafe | 5 → 6 | 1 → 1 |
| pypa/packaging | 0 → 0 | 0 → 0 |
| python-attrs/attrs | 7 → 7 | 0 → 0 |
| python-hyper/h11 | 2 → 2 | 2 → 2 |
| python-semver/python-semver | 3 → 7 | 0 → 0 |
| theskumar/python-dotenv | 1 → 4 | 0 → 1 |
| tqdm/tqdm | 4 → 5 | 0 → 0 |

The four new held-out hits were [boltons #467](https://github.com/mahmoud/boltons/pull/467), [more-itertools #1359](https://github.com/more-itertools/more-itertools/pull/1359), [Click #3884](https://github.com/pallets/click/pull/3884) and [python-dotenv #437](https://github.com/theskumar/python-dotenv/pull/437). None showed a repeatable typed output difference.

In the replay [Click #3924](https://github.com/pallets/click/pull/3924) retained its previous signal. Four calls to `SpooledStringIO.write` from base test examples reached line 402 of the candidate's `boltons/ioutils.py` and changed output on [boltons #513](https://github.com/mahmoud/boltons/pull/513). Reverse-order repetitions matched. These are behavior differences. This study did not label those PRs defective or rerun their upstream CI.

### Known incomplete fixes

We separately compared the two earlier, CI-green revisions and the follow-up fixes in the [historical packaging cases](../natural/README.md). The screen received a library profile and the Git revisions. It had no case file, custom oracle, or historical adapter. The reviewed labels were recorded separately.

| PR | Earlier reviewed outcome | Follow-up reviewed outcome | Automatic screen on both |
| --- | --- | --- | --- |
| [#1555](https://github.com/pypa/packaging/pull/1555) | Changes required | Verified for scope | Inconclusive, seven discovered calls reached an edit |
| [#1504](https://github.com/pypa/packaging/pull/1504) | Changes required | Verified for scope | No coverage |

The automatic screen distinguished **zero of two** incomplete revisions from their fixes. These previously known cases are a small diagnostic, not an independent correctness evaluation. See [historical observations](historical.json). Detecting these defects still requires a specification of the missing behavior.

### What still fails

The planner proposed calls on 93 replay PRs and 16 held-out PRs. Only 52 and 11 respectively had at least one usable new pair. Many guessed arguments require richer domain objects or specific state. The screen excludes invalid results from both reach and confirmed changes. A high count of speculative failures can leave an otherwise quiet screen inconclusive. The next priority is using appropriate object construction and setup from base fixtures, with explicit bounds and no execution of test source. These Python projects and small held-out samples cannot establish effectiveness across unfamiliar codebases.

On the held-out sample, 16 of 19 calls drawn from earlier tests gave comparable outputs, against 26 of 110 calls suggested by signatures. The difference is descriptive. The two sources can target different kinds of APIs.

## Method and reproduction

The [protocol](protocol.md) sets the comparison. The original cohort was known during development. The two additional PRs per project were selected using the same eligibility rules after excluding previous heads and PR numbers. Discovery used base source, earlier tests, and base hunk positions. The results compare a fixed project-specific profile alone and with up to 12 additional probes in the same isolated run. The baseline precedes the extra calls. A difference triggers a fresh reverse-order repeat. No AI or optional coverage feedback ran during the paired study.

- Replay [plans](plans.json), [redacted observations](measured.json) and [scores](results.json).
- Held-out [pins](holdout/pins.json), [plans](holdout/plans.json), [observations](holdout/measured.json) and [scores](holdout/results.json).

Recompute the scores offline from the repository root.

~~~sh
uv run --locked python benchmarks/routes/score.py
uv run --locked pytest tests/test_routes.py
~~~

For a full Docker replay use a clean workspace, authenticated GitHub CLI, Git and the same available public SHAs and unedited reports. The runner checks the locked inputs and caches completed comparisons under `.reprova/breadth/routes`. It writes new observation files in the checkout. Use a separate checkout to preserve the original evidence. The historical script additionally needs the Git objects described in the historical study.

~~~sh
uv run --locked python benchmarks/breadth/restore.py
uv run --locked python benchmarks/breadth/restore.py --holdout
uv run --locked python benchmarks/breadth/routes_run.py
uv run --locked python benchmarks/breadth/routes_run.py --holdout
uv run --locked python benchmarks/routes/score.py
uv run --locked python benchmarks/routes/historical.py
~~~
