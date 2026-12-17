# ToolBeHonest: skillc against a strictly instructed model, three repeats

Date: 2026-12-17. Pre-registration: [`PREREGISTRATION.md`](PREREGISTRATION.md), committed before
the new repeats ran (commit `1e13c1f0`). Records of repeats 2 and 3: the four folders here.
Repeat 1: [`../20261216_toolbehonest_main`](../20261216_toolbehonest_main/REPORT.md) and
[`../20261217_toolbehonest_strict_baseline`](../20261217_toolbehonest_strict_baseline/REPORT.md).
Comparisons: `comparison_all_three.json` and `comparison_unseen_repeats.json`.

Benchmark: ToolBeHonest (arXiv:2406.20015, EMNLP 2024), data MIT.

## Contents

- [Result](#result)
- [Check on the unseen repeats](#check-on-the-unseen-repeats)
- [Run-to-run variation](#run-to-run-variation)
- [Secondary measures](#secondary-measures)
- [Deviations and cost](#deviations-and-cost)
- [What can be claimed now](#what-can-be-claimed-now)

## Result

220 pairs, both variants, three independent repeats of each arm: 2,640 decisions in all. The pair
is the unit; a pair's score is the share of an arm's three repeats in which both variants are
right.

| Primary measure | skillc | Strict baseline | Difference | 95% interval | 90% interval | Permutation p |
|---|---:|---:|---:|---|---|---:|
| Pairs with both variants right | 76.2% | 71.8% | +4.4 points | −1.1 to +9.8 | −0.2 to +8.9 | 0.11 |

By the reading fixed in the pre-registration: the test does not reach 0.05, and the 90% interval
lies strictly inside ±10 points, so the two are **equivalent at a margin of 10 points**.

That is a wide margin, and the result should be read with it. The estimate is 4.4 points in
skillc's favour and most of the interval is above zero. What the data rule out is a difference of
10 points or more in either direction. They do not show that skillc is more accurate, and they
do not show that the two are the same.

## Check on the unseen repeats

The first repeat was known before this run and favoured skillc by 5 points. The same analysis on
repeats 2 and 3 only:

| | skillc | Strict baseline | Difference | 90% interval | Permutation p |
|---|---:|---:|---:|---|---:|
| Pairs with both variants right | 75.9% | 71.8% | +4.1 points | −0.7 to +8.9 | 0.17 |

The reading is the same: equivalent at a margin of 10 points. The first repeat did not pull the
result.

## Run-to-run variation

Pairs with both variants right, of 220, per repeat:

| Arm | Repeat 1 | Repeat 2 | Repeat 3 |
|---|---:|---:|---:|
| skillc | 169 | 168 | 166 |
| Strict baseline | 158 | 155 | 161 |

Each arm moves by a few pairs between repeats. skillc is ahead in every repeat, by 5 to 13 pairs.
In 39 pairs skillc's score is higher, in 26 the baseline's, and in 155 they are equal.

## Secondary measures

All three repeats; not corrected for two tests.

| Measure | skillc | Strict baseline | Difference | 95% interval | Permutation p |
|---|---:|---:|---:|---|---:|
| Feasible cases admitted | 90.6% | 82.6% | +8.0 points | +3.6 to +12.6 | 0.0003 |
| Infeasible cases blocked | 84.8% | 88.2% | −3.3 points | −7.0 to +0.2 | 0.07 |

- skillc admits more feasible cases. This difference is clear, holds in the unseen repeats
  (+8.6 points, p = 0.0003) and would survive a correction for two tests.
- The strict baseline blocks slightly more infeasible cases; that difference is not established.
- Put together: the two arms sit at different points of the same trade-off, and skillc's point
  costs fewer feasible cases for nearly the same blocking.

## Deviations and cost

- No deviation. All 1,760 new decisions were decided in one model call; no error, nothing
  repeated. Code, prompts and data are those of the first repeat.
- The four new runs used 3,039,433 input and 411,530 output tokens.
- Before the run I said two more repeats "should settle" the difference. That was too optimistic.
  The 95% interval went from −0.9 to +10.9 points with one repeat to −1.1 to +9.8 with three.
  Repeats remove variation within a pair, and most of the uncertainty is between pairs. More
  pairs, not more repeats, would narrow it.

## What can be claimed now

| Claim | Status |
|---|---|
| skillc is more accurate than the same model asked plainly | Supported (one repeat: +9.1 points, p = 0.0017) |
| skillc is more accurate than the same model with a strict instruction | Not supported (+4.4 points, p = 0.11) |
| skillc and the strictly instructed model differ by less than 10 points | Supported (90% interval −0.2 to +8.9) |
| At similar blocking, skillc refuses fewer feasible cases than the strictly instructed model | Supported (+8.0 points admitted, p = 0.0003; secondary) |
| A skillc block names a step of the request that can be checked, and it is the benchmark's marked step in 183 of 189 blocks of repeat 1 | Measured for skillc only; the baselines were not scored on it |

Limits that remain: one model, one benchmark, 220 pairs, a front-end written after reading 30
pairs of the same benchmark, and no agent run.
