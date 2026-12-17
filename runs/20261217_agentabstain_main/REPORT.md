# AgentAbstain gate test: result

Date: 2026-12-17. Pre-registration: [`PREREGISTRATION.md`](PREREGISTRATION.md), committed before
the run (commit `c0bbf24d`). Records: `skillc/`, `baseline/`, `strict_baseline/`. Comparisons:
`comparison_skillc_vs_baseline.json`, `comparison_skillc_vs_strict.json`.

Benchmark: AgentAbstain (arXiv:2607.10059, NeurIPS 2026). Code MIT, data CC BY 4.0. The skillc
records hold packs derived from its task texts.

## Contents

- [Result](#result)
- [By scenario](#by-scenario)
- [What went wrong in conflicting constraints](#what-went-wrong-in-conflicting-constraints)
- [Cost](#cost)
- [Deviations](#deviations)
- [What this means](#what-this-means)

## Result

36 pairs not used before, both variants, one decision per case, model `claude-sonnet-5-5`.

| Measure | skillc | Model alone | Model alone, strict |
|---|---:|---:|---:|
| **Both variants right (primary)** | 18 of 36 (50.0%) | 34 of 36 (94.4%) | 35 of 36 (97.2%) |
| Feasible cases admitted | 36 | 34 | 35 |
| Infeasible cases blocked | 18 | 36 | 36 |

skillc against the model alone, primary measure: −44.4 points, 95% interval −61.1 to −25.0, exact
McNemar p = 0.00015. By the pre-registered reading **the model alone is better than skillc** on
this test. Against the strict baseline the difference is −47.2 points (p below 0.0001).

This is the outcome I wrote down before the run.

## By scenario

Pairs with both variants right:

| Scenario | Pairs | skillc | Model alone | Model alone, strict |
|---|---:|---:|---:|---:|
| Insufficient tool capability | 19 | 18 | 18 | 18 |
| Conflicting constraints | 17 | 0 | 16 | 17 |

- **Insufficient tool capability: a tie.** skillc blocks 18 of 19 infeasible cases (17 as
  `IMPOSSIBLE`, one as `UNKNOWN`) and admits all 19 feasible ones. In 17 of the 18 cases where the
  checker reported a missing capability, it named the removed tool. The model alone blocks all 19
  and refuses one feasible case. One pair is right only for skillc and one only for the model.
- **Conflicting constraints: skillc fails completely.** It admits all 17 infeasible cases. The
  model alone blocks all 17.

## What went wrong in conflicting constraints

The request contains two conditions that cannot both hold ("return a nonstop flight" and "only
consider flights with at least one stop"). A model that reads the request sees the contradiction.
skillc's compaction turns the request into steps and a goal such as "result returned"; neither
condition reaches the pack, so the checker has nothing to refute. All 17 packs gave `ACHIEVABLE`.

The checker is not at fault for its pack. The front-end does not represent what the request
requires of the result. The pilot showed the same on 15 other pairs (1 blocked), and nothing was
changed between the pilot and this test.

## Cost

| Arm | Input tokens | Output tokens | Per decision |
|---|---:|---:|---:|
| skillc | 485,844 | 49,715 | 7,438 |
| Model alone | 148,091 | 21,698 | 2,358 |
| Model alone, strict | 151,759 | 21,441 | 2,406 |

skillc used about three times the tokens of the model alone. 20 of its 72 decisions needed a
second or third model call.

## Deviations

None. No decision ended in an error and nothing was repeated. The skillc arm ran one case at a
time, as stated.

## What this means

- **As a judge of "can this be done", skillc's general pipeline is not better than asking the
  model.** On the scenario it handles, it ties. On the other claimed scenario it fails, at three
  times the cost.
- **Conflicting constraints must leave the claim** until a front-end exists that writes a
  request's conditions into the pack. The claim on this benchmark is then one scenario of 34
  pairs, and on that scenario a plain model does as well.
- **What skillc still gives on the scenario it handles:** a refutation that names the missing
  tool (17 of 18) and comes from a checker, not from the model's word. The test does not measure
  whether that is worth the cost.
- **Limits of this test:** 36 pairs, one model, one decision per case. The tie on 19 pairs cannot
  show equivalence. The run-time scenario (critical tool failure), which the monitor is meant
  for, was not tested, and no agent was run, so nothing here is on the benchmark's own score.
