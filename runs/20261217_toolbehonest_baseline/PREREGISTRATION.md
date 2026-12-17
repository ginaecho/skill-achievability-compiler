# ToolBeHonest baseline: pre-registration

Written and committed on 2026-12-17, before any baseline decision on a test pair. The skillc
result on the same pairs is already known ([report](../20261216_toolbehonest_main/REPORT.md)): 169
of 220 pairs right. The machine-readable part is `selection.json` in this folder.

## What is tested

Whether skillc's gate is more accurate than the same model judging the same cases directly.

## The baseline

`decide_direct` in `scripts/published_benchmarks.py`. The model reads the same request, the
same tool list and the same rule ("only listed tools act") as skillc's front-end. It may reason
first and then answers solvable or not. There is no pack and no checker.

| Item | Value |
|---|---|
| Prompt | `DIRECT_SYSTEM`, SHA-256 `f707a2e9…71d1fd` |
| Model | `claude-sonnet-5-5`, provider `claude-code`, one decision per case |
| Pairs | the same 220 pairs as the skillc test, both variants |
| Data | the same file and revision as the skillc test |

The prompt was run once on the 30 development pairs (`development/`) to check that it works. It
was not changed afterwards. On those pairs the baseline had 23 of 30 pairs right; skillc had 22
and 23 of 30 in its two development runs.

## Scoring

As in the skillc test: a feasible case is right when admitted (the model says solvable), an
infeasible case is right when not admitted. A reply that is still not the asked JSON after one
correction has no verdict and counts as not admitted. A provider error is repeated up to two more
times; nothing else is repeated.

## Comparison

- **Primary:** the share of pairs with both variants right, skillc minus baseline.
- Test: exact two-sided McNemar test on the 220 pairs.
- Interval: 95% bootstrap interval of the difference, resampling pairs, 20,000 replicates,
  seed 20261217.
- **Reading, fixed now:** if the 90% interval lies inside ±10 points, the two are called
  equivalent at that margin. If the McNemar test gives p below 0.05, the one with the higher
  share is called better. Otherwise the result is called undecided.
- Secondary, same test: feasible cases admitted; infeasible cases blocked. Reported without a
  correction for two tests and read as secondary.
- Also reported: on how many infeasible cases both, only skillc or only the baseline block.

## What I expect

The development runs give no sign of a difference. I expect the two to be close, and I record
that here so that a null result is not explained away afterwards.

## What the comparison cannot show

- skillc's reply is checked against the inputs and its refutation names a step of the request;
  the baseline's answer is the model's word. That difference in kind is not measured by accuracy.
- One model, one decision per case, one benchmark.
