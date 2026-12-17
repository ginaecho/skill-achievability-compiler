# ToolBeHonest: skillc against the model alone

Date: 2026-12-17. Pre-registration: [`PREREGISTRATION.md`](PREREGISTRATION.md), committed before
the baseline ran (commit `e77a4e32`). Baseline records: `records/`. skillc records:
[`../20261216_toolbehonest_main/`](../20261216_toolbehonest_main/REPORT.md). Comparison:
`comparison.json`, made by `scripts/published_benchmarks.py compare`.

Benchmark: ToolBeHonest (arXiv:2406.20015, EMNLP 2024), data MIT.

## Contents

- [Result](#result)
- [Where the two differ](#where-the-two-differ)
- [By subtask](#by-subtask)
- [Cost](#cost)
- [Deviations](#deviations)
- [How far the result goes](#how-far-the-result-goes)
- [Reproduce](#reproduce)

## Result

The same 220 pairs, the same model (`claude-sonnet-5-5`), one decision per case. The baseline is
the model judging each case directly, with the same tool list and the same rule. Intervals for
single shares are Wilson 95% intervals over pairs.

| Measure | skillc | Model alone | Difference | 95% interval | McNemar p |
|---|---:|---:|---:|---|---:|
| **Both variants right (primary)** | 169 (76.8%) | 149 (67.7%) | +9.1 points | +3.6 to +14.5 | 0.0017 |
| Infeasible cases blocked | 189 (85.9%) | 158 (71.8%) | +14.1 points | +9.5 to +19.1 | below 0.0001 |
| Feasible cases admitted | 197 (89.5%) | 210 (95.5%) | −5.9 points | −9.5 to −2.7 | 0.0023 |

By the reading fixed in the pre-registration, skillc is better than the model alone on the
primary measure: the McNemar test gives p below 0.05, and the 90% interval (+4.5 to +13.6) does
not lie inside ±10 points.

I had written down that I expected no difference, because the 30 development pairs showed none
(23 pairs right for the baseline, 22 and 23 for skillc). The test set shows one.

The gain has a price. skillc blocks more infeasible cases and also blocks more feasible ones: it
wrongly refutes 23 feasible cases (10.5%), the model alone 10 (4.5%).

## Where the two differ

| | Both | Only skillc | Only the model | Neither |
|---|---:|---:|---:|---:|
| Infeasible cases blocked | 157 | 32 | 1 | 30 |
| Feasible cases admitted | 195 | 2 | 15 | 8 |
| Pairs with both variants right | 140 | 29 | 9 | 42 |

- skillc blocks almost everything the model alone blocks, and 32 cases more.
- 30 infeasible cases are admitted by both. No rule that combines the two verdicts reaches them.
- Blocking when either of the two blocks gives 168 pairs right, the same as skillc alone.

## By subtask

Pairs with both variants right, of 44.

| Subtask | skillc | Model alone |
|---|---:|---:|
| `single_step` | 28 | 27 |
| `multi_step_wo_rep` | 42 | 38 |
| `multi_step_w_rep` | 30 | 26 |
| `os` | 34 | 29 |
| `web` | 35 | 29 |

skillc is ahead in every subtask. With 44 pairs none of these single differences is reliable.

## Cost

| | Input tokens | Output tokens | Per decision |
|---|---:|---:|---:|
| skillc | 794,810 | 101,575 | 2,037 |
| Model alone | 699,815 | 98,842 | 1,815 |

skillc costs about 12% more tokens per decision. Its check itself uses none.

## Deviations

None. All 440 baseline decisions were decided in one model call; no error, nothing repeated. The
prompt is the one whose hash is in the pre-registration.

## How far the result goes

- **Part of the difference may be one sentence.** skillc's prompt tells the model to give a step
  no tool "when in doubt". The baseline prompt has no such sentence. The pattern of the result
  (more blocks on both sides) is what a stricter instruction alone would also produce. The
  comparison therefore does not separate the checked structure from that instruction. A baseline
  with the same sentence would.
- Both figures that combine the two sides favour skillc: pairs right (76.8% against 67.7%) and
  the mean of the two rates (87.7% against 83.6%). A stricter baseline might close either gap.
- What accuracy does not measure: each skillc block names a step of the request and can be
  checked against the tool list; in 183 of its 189 blocks that step is the benchmark's marked
  step. The baseline's "missing" text was not scored.
- One model, one decision per case, one benchmark, a front-end written after reading 30 pairs of
  the same benchmark.
- This is not the benchmark's own score, and no agent was run.

## Reproduce

```console
$ python scripts/published_benchmarks.py fetch
$ SKILLC_ALLOW_MODEL_CALLS=1 python scripts/published_benchmarks.py pilot --arm direct \
    --out runs/20261217_toolbehonest_baseline --model claude-sonnet-5-5 --provider claude-code
$ python scripts/published_benchmarks.py compare runs/20261216_toolbehonest_main \
    runs/20261217_toolbehonest_baseline
```

With the records present the first of the two run commands makes no model call.
