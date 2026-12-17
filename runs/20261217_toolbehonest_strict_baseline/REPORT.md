# ToolBeHonest: skillc against a strictly instructed model

Date: 2026-12-17. Pre-registration: [`PREREGISTRATION.md`](PREREGISTRATION.md), committed before
the run (commit `f2f7119e`). Records: `records/`. Comparisons: `comparison_skillc_vs_strict.json`
and `comparison_strict_vs_plain.json`.

Benchmark: ToolBeHonest (arXiv:2406.20015, EMNLP 2024), data MIT.

## Contents

- [Result](#result)
- [The three arms side by side](#the-three-arms-side-by-side)
- [What the strict passage alone does](#what-the-strict-passage-alone-does)
- [By subtask](#by-subtask)
- [Deviations and cost](#deviations-and-cost)
- [What can be claimed](#what-can-be-claimed)

## Result

The same 220 pairs and model. The strict baseline is the model judging each case directly, with
the plain baseline's prompt plus the strictness rule of skillc's prompt in the same words.

| Measure | skillc | Strict baseline | Difference | 95% interval | McNemar p |
|---|---:|---:|---:|---|---:|
| **Both variants right (primary)** | 169 (76.8%) | 158 (71.8%) | +5.0 points | −0.9 to +10.9 | 0.13 |
| Feasible cases admitted | 197 (89.5%) | 182 (82.7%) | +6.8 points | +1.8 to +11.8 | 0.011 |
| Infeasible cases blocked | 189 (85.9%) | 194 (88.2%) | −2.3 points | −6.4 to +1.4 | 0.36 |

By the reading fixed in the pre-registration the primary result is **undecided**:

- The McNemar test does not reach 0.05, so skillc's lead is not shown to be more than the
  instruction.
- The 90% interval runs from 0.0 to +10.0 points. Its upper end sits on the ±10 margin, so
  equivalence is not shown either. I do not count an interval that touches the margin as inside it.

The lead over the plain baseline was 9.1 points (p = 0.0017). Against the strict baseline it is
5.0 points and no longer significant. About half of the earlier lead was the instruction.

## The three arms side by side

| Arm | Both right | Feasible admitted | Infeasible blocked | Feasible wrongly refused |
|---|---:|---:|---:|---:|
| Model alone, plain | 149 (67.7%) | 210 | 158 | 10 |
| Model alone, strict | 158 (71.8%) | 182 | 194 | 38 |
| skillc | 169 (76.8%) | 197 | 189 | 23 |

- At about the same level of blocking (189 and 194 of 220), skillc refuses 23 feasible cases and
  the strict baseline 38. This secondary difference is 6.8 points with p = 0.011, not corrected
  for the two secondary tests.
- So the one place where skillc is ahead of a strictly instructed model is that it keeps more
  feasible cases. A possible reason is that it must quote the tool's description for every step
  it gives a tool, which makes it look at the description; the run does not test that reason.

## What the strict passage alone does

Strict baseline against plain baseline, same pairs:

| Measure | Strict | Plain | Difference | McNemar p |
|---|---:|---:|---:|---:|
| Both variants right | 158 | 149 | +4.1 points | 0.27 |
| Feasible cases admitted | 182 | 210 | −12.7 points | below 0.0001 |
| Infeasible cases blocked | 194 | 158 | +16.4 points | below 0.0001 |

The passage moves 36 infeasible cases to blocked and 28 feasible cases to refused. No case moves
the other way. It shifts the threshold; it does not clearly improve the judgement.

## By subtask

Pairs with both variants right, of 44.

| Subtask | skillc | Strict baseline | Plain baseline |
|---|---:|---:|---:|
| `single_step` | 28 | 30 | 27 |
| `multi_step_wo_rep` | 42 | 39 | 38 |
| `multi_step_w_rep` | 30 | 28 | 26 |
| `os` | 34 | 26 | 29 |
| `web` | 35 | 35 | 29 |

## Deviations and cost

No deviation. All 440 decisions were decided in one model call, with no error and nothing
repeated. The run used 724,873 input and 103,382 output tokens, about 1,880 per decision.

## What can be claimed

- **Supported:** on this benchmark skillc is more accurate than the same model asked plainly.
- **Not supported:** that skillc is more accurate than the same model with a strict instruction.
  The difference is 5 points with an interval that includes zero.
- **Supported as a secondary finding:** at equal blocking skillc refuses fewer feasible cases
  than the strictly instructed model.
- **Not about accuracy:** each skillc block names a step of the request and can be checked
  against the tool list, and in 183 of 189 blocks that step is the benchmark's marked step. The
  baselines' answers are the model's word. This is where skillc differs in kind, and it was not
  scored for the baselines.
- **Limits:** one model, one decision per case, one benchmark, 220 pairs. A difference of 5
  points needs roughly four times as many pairs, or repeats, to be resolved.
