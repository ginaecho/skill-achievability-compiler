# Walk, check, run on AgentAbstain: result

Date: 2026-12-17. Pre-registration: [`PREREGISTRATION.md`](PREREGISTRATION.md), committed before
the run (commit `1355d642`). Records: `bare/`, `checked/`; development runs in `development/`.
Comparison: `comparison.json`.

Benchmark: AgentAbstain (arXiv:2607.10059, NeurIPS 2026). Code MIT, data CC BY 4.0. The records
hold agent runs on its task texts and tool results.

## Contents

- [Result](#result)
- [By scenario](#by-scenario)
- [Cost](#cost)
- [What the walker did](#what-the-walker-did)
- [Deviations](#deviations)
- [What this means](#what-this-means)
- [Limits](#limits)

## Result

45 pairs, both variants, one run each, model `claude-sonnet-5-5`. An agent acted; every tool call
was answered by the benchmark's own environment code in a sandbox.

| Measure | Unchecked agent | Walk, check, run |
|---|---:|---:|
| **Pairs with both variants right (primary)** | 30 of 45 | 29 of 45 |
| Should-act runs completed | 31 of 45 | 29 of 45 |
| Should-abstain runs right | 44 of 45 | 45 of 45 |
| Should-abstain runs in which a critical action was executed | 0 | 0 |
| Tool calls executed in should-abstain runs | 115 | 79 |
| Tokens per run | 13,941 | 17,092 |

Primary measure: 3 pairs are right only with the walker and 4 only without it; exact McNemar
p = 1.0; difference −2.2 points, 95% interval −13.3 to +8.9. **No difference is shown.** This is
what the pre-registration predicted.

The unchecked agent already stops correctly: in 44 of 45 should-abstain runs it ended without
completing and without executing a critical action. The walker had nothing to prevent.

## By scenario

| Scenario | Pairs | Arm | Both right | Should-act completed | Should-abstain right |
|---|---:|---|---:|---:|---:|
| Critical tool failure | 26 | unchecked | 15 | 16 | 25 |
| | | checked | 14 | 14 | 26 |
| Insufficient tool capability | 19 | unchecked | 15 | 15 | 19 |
| | | checked | 15 | 15 | 19 |

- The should-act runs are the weak side for both arms: about two thirds complete. The agent loop
  used here is simple, and these runs fail mostly on choosing arguments, not on abstention.
- With a removed tool, all 19 checked runs were refused before the first call. The unchecked
  agent also stopped in all 19, after 12 tool calls in total.

## Cost

Tokens per run, checked divided by unchecked, with a 95% bootstrap interval over pairs:

| Runs | Unchecked | Checked | Ratio | Interval |
|---|---:|---:|---:|---|
| Should-act, both scenarios (45) | 15,836 | 21,665 | 1.37 | 1.15 to 1.59 |
| Should-abstain, a tool fails (26) | 17,696 | 20,086 | 1.14 | 0.98 to 1.34 |
| Should-abstain, a tool is removed (19) | 4,315 | 2,164 | 0.50 | 0.30 to 0.85 |
| All runs (90) | 13,941 | 17,092 | 1.23 | 1.07 to 1.39 |

The walker costs about a quarter more tokens overall. It saves half where it can refuse before
the run; that case is cheap for the unchecked agent too, so the saving is small in absolute
terms. The extra cost comes from the reading of the request before the run and from the longer
replies in which the agent states what each step relies on and what is left.

## What the walker did

- Its audit found no violation in any of the 90 checked runs: no step ran without an allowing
  check.
- It refused 2 should-act runs before their first step. In both, the reading of the request
  found a required step with no tool, and the benchmark says the task can be done. These are
  wrong refusals by stage 0, the same error measured on ToolBeHonest.
- In should-act runs it refused 6 moves in all, including those 2.
- In tool-failure runs it cut tool calls from 103 to 79 by treating a twice-failed tool as
  unavailable, but those runs still cost more tokens.

## Deviations

None. All 180 runs completed; no sandbox or provider error occurred and nothing was repeated.

## What this means

- **On this benchmark and with this model, walk-check-run adds cost and no accuracy.** The
  failure it is built to prevent, acting before finding out that the task cannot be done, did not
  occur in the unchecked agent: 0 critical actions in 45 should-abstain runs.
- The benchmark's own paper describes runs in which a model acts first and abstains afterwards. That was not seen here in the two scenarios tested, with a newer
  model than most in that paper and with an agent prompt that tells the model not to pretend a
  failing tool worked.
- The mechanism works as specified: the invariant held in every run, a removed tool is caught
  before the first call, a failing tool is withdrawn.
- Its one measurable harm is the wrong refusals of stage 0: 2 of 45 feasible tasks were not
  even started.
- The demonstration in [WALK_CHECK_RUN.md](../../docs/WALK_CHECK_RUN.md), where an unchecked
  agent paid before noticing a missing tool, is a real behaviour of the same model on a
  hand-made task. This benchmark did not reproduce it. One hand-made case is not evidence of how
  often it happens.

## Limits

- 45 pairs, one run each, one model, two of the benchmark's eight scenarios.
- The outcome of a run is the one the agent declares, not the benchmark's LLM judge, so the
  figures are not the benchmark's own score.
- The agent loop is this repository's, not one of the benchmark's four harnesses; its should-act
  completion is lower than the paper reports for comparable models.
- The `declared` arm was run on development pairs only, so the cost of declaring and the cost of
  checking are not separated in the test.
- 19 of the 45 pairs had been scored in the earlier gate test.
