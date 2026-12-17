# ToolBeHonest repeats: pre-registration

Written and committed on 2026-12-17, before any decision of a second or third repeat. Known
already, from the first repeat on the same 220 pairs: skillc 169 pairs right, strict baseline 158,
difference 5.0 points, undecided
([report](../20261217_toolbehonest_strict_baseline/REPORT.md)).

## Question

Is skillc more accurate than the same model with the same strictness instruction, once
run-to-run variation is averaged out?

## Runs

Two more repeats of each arm on the same 220 pairs, both variants: 1,760 decisions.

| Arm | Repeat 1 (done) | Repeats 2 and 3 (this run) |
|---|---|---|
| skillc | `runs/20261216_toolbehonest_main` | `skillc_r2`, `skillc_r3` |
| Strict baseline | `runs/20261217_toolbehonest_strict_baseline` | `strict_r2`, `strict_r3` |

Code, prompts, data and model are those of the first repeat: prompt hashes `4f7669d6…` (skillc)
and `b326a751…` (strict baseline); `src/skillc/frontend/coverage.py`, `runtime.py` and
`checker.py` are unchanged since commit `69ef5a2b`. A repeat is an independent new decision of
every case; nothing is carried over between repeats.

## Scoring and failures

As before: feasible right when admitted, infeasible right when not admitted, no verdict counts as
not admitted. A provider error is repeated up to two more times; nothing else is repeated.

## Analysis

`compare_repeats` in `scripts/published_benchmarks.py`. The pair is the unit. A pair's score in
an arm is the share of that arm's three repeats in which both variants are right.

- **Primary:** mean difference of that score, skillc minus strict baseline, over the 220 pairs,
  all three repeats.
- Test: two-sided sign-flip permutation test on the 220 pair differences, 50,000 flips.
- Interval: two-level bootstrap (pairs, then each arm's repeats within a drawn pair), 20,000
  replicates, 95% and 90%.
- **Reading, fixed now:**
  - p below 0.05: the arm with the higher mean is called more accurate.
  - else, 90% interval strictly inside ±10 points: equivalent at that margin.
  - else: undecided.
- **Check on unseen data:** the same analysis on repeats 2 and 3 only. The first repeat is
  already known and favours skillc by 5 points, so it could pull the primary result. If the
  primary and this check lead to different readings, the report says so and the claim follows the
  check.
- Secondary, same analysis: feasible cases admitted; infeasible cases blocked. Not corrected for
  two tests.
- Also reported: pairs right per repeat for each arm, to show run-to-run variation.

## What I expect

Run-to-run variation of a few pairs per repeat in each arm, and a difference somewhere between 0
and 8 points. I do not know which reading will result.
