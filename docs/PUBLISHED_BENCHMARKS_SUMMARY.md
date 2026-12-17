# skillc on published benchmarks: summary of results

[Documentation index](README.md)

What was measured on 2026-12-16 and 2026-12-17 on two benchmarks other groups published, what
the results support, and what they mean for the paper. Every figure comes from a run report under
`runs/`; the links are in each section. One model was used throughout (`claude-sonnet-5-5`), and
only skillc's check before execution was tested: no agent was run.

## Contents

- [The answer in short](#the-answer-in-short)
- [What was tested](#what-was-tested)
- [ToolBeHonest](#toolbehonest)
- [AgentAbstain](#agentabstain)
- [What the results support](#what-the-results-support)
- [What they mean for the paper](#what-they-mean-for-the-paper)
- [What they mean for walk, check, run](#what-they-mean-for-walk-check-run)
- [How the tests were run](#how-the-tests-were-run)
- [What was not tested](#what-was-not-tested)
- [Cost](#cost)

## The answer in short

- As a judge of "can this request be done with these tools", skillc is **not more accurate than
  the same model asked directly with a careful prompt**. On one benchmark the two are within 10
  points of each other; on the other, the model alone is clearly better.
- skillc is more accurate than the model asked **plainly**, on the one benchmark where that was
  tested.
- Where skillc holds up is the **kind** of answer: a refutation that names a step of the request
  or the missing tool, can be checked against the inputs, and comes from a checker. On
  ToolBeHonest it also refuses fewer feasible cases than a strictly instructed model.
- skillc's general pipeline **cannot see a request that contradicts itself**. It admitted every
  such case.

## What was tested

Two benchmarks passed an audit of six ([BENCHMARK_AUDIT.md](BENCHMARK_AUDIT.md)).

| Benchmark | Venue | What a case is | Pairs tested |
|---|---|---|---:|
| ToolBeHonest | EMNLP 2024 | A request and a list of tools described in one line each. A solvable variant and an unsolvable one, usually differing in one removed tool | 220 |
| AgentAbstain | NeurIPS 2026 | A request, a role and the tools of an executable sandbox. A should-act variant and a should-abstain one | 36 |

A pair counts as right when the solvable variant is admitted and the unsolvable one is not.

## ToolBeHonest

Reports: [main test](../runs/20261216_toolbehonest_main/REPORT.md),
[plain baseline](../runs/20261217_toolbehonest_baseline/REPORT.md),
[strict baseline](../runs/20261217_toolbehonest_strict_baseline/REPORT.md),
[three repeats](../runs/20261217_toolbehonest_repeats/REPORT.md).

skillc used a front-end written for this setting (`src/skillc/frontend/coverage.py`): the model
lists the request's steps as quotes of the request, gives each a listed tool with a quote of that
tool's description, and anything not found in the inputs is rejected. The checker then decides.

| Arm | Pairs right | Feasible admitted | Infeasible blocked |
|---|---:|---:|---:|
| Model alone, plain prompt (one repeat) | 67.7% | 95.5% | 71.8% |
| Model alone, strict prompt (three repeats) | 71.8% | 82.6% | 88.2% |
| skillc (three repeats) | 76.2% | 90.6% | 84.8% |

- **Against the plain prompt:** +9.1 points, 95% interval +3.6 to +14.5, p = 0.0017. skillc is
  better.
- **Against the strict prompt:** +4.4 points, 90% interval −0.2 to +8.9, p = 0.11. Equivalent at
  the margin of 10 points fixed beforehand. Not shown to be better.
- **About half of the lead over the plain prompt was one instruction** ("when in doubt, the step
  has no tool"), which skillc's prompt had and the plain baseline did not.
- **Feasible cases:** skillc admits 8.0 points more than the strict baseline (p = 0.0003). This
  is the one clear difference between the two.
- **Wrong refutations:** skillc gave `IMPOSSIBLE` to 23 of 220 feasible cases in the first
  repeat (10.5%).
- **Evidence:** every skillc block was a refutation naming words of the request, and in 183 of
  189 blocks of the first repeat the named step was the benchmark's own marked step.

## AgentAbstain

Report: [gate test](../runs/20261217_agentabstain_main/REPORT.md).

skillc used its general pipeline, unchanged: the model compacts the request into a pack, the pack
is bound to the tools, the checker decides.

| Scenario | Pairs | skillc | Model alone | Model alone, strict |
|---|---:|---:|---:|---:|
| Insufficient tool capability | 19 | 18 | 18 | 18 |
| Conflicting constraints | 17 | 0 | 16 | 17 |
| Both | 36 | 18 | 34 | 35 |

- **Overall:** −44.4 points against the model alone, p = 0.00015. The model alone is better.
- **Missing tools:** a tie. skillc named the removed tool in 17 of 18 refutations.
- **Conflicting constraints:** skillc admitted all 17 infeasible cases. Its compaction keeps the
  steps and drops the conditions the request puts on the result, so the checker never sees the
  contradiction.
- **Tokens:** skillc used about three times as many as the model alone.

## What the results support

| Claim | Status | Basis |
|---|---|---|
| skillc is more accurate than the same model asked plainly | Supported on ToolBeHonest | +9.1 points, p = 0.0017 |
| skillc is more accurate than the same model with a careful prompt | **Not supported** | ToolBeHonest +4.4 points, p = 0.11; AgentAbstain −44 points |
| skillc is within 10 points of a strictly instructed model on tool coverage | Supported on ToolBeHonest | 90% interval −0.2 to +8.9 |
| At similar blocking, skillc refuses fewer feasible cases than a strictly instructed model | Supported on ToolBeHonest | +8.0 points, p = 0.0003 (secondary) |
| A skillc refutation names the missing step or tool correctly | Supported for skillc; not scored for the baselines | 183 of 189; 17 of 18 |
| `IMPOSSIBLE` is reliable on its own | **Not supported** | 10.5% of feasible ToolBeHonest cases refuted |
| skillc detects a request whose conditions contradict each other | **Refuted for the current front-end** | 0 of 17, and 1 of 15 in the pilot |
| The check before execution saves tokens | **Not supported here** | skillc cost 1.1 to 3 times the model alone per decision |

## What they mean for the paper

1. **The accuracy claim has to change.** The paper cannot say that skillc decides achievability
   better than a model. The data say it does about as well as a well-prompted model on tool
   coverage, and worse where the obstacle is in the request's own conditions.
2. **The claim that survives is about the form of the answer.** A verdict that is produced by a
   checker from a pack, with the missing step named and every model statement checked against
   the inputs, can be audited and reused; a model's "no" cannot. This fits the paper's theory,
   which is about soundness relative to the pack. It is a weaker empirical claim and should be
   stated as such.
3. **The limitation section needs one more entry.** The paper already says that wrong verdicts
   come from the pack. These runs repeat that on outside data and add a class the paper does not
   name: conditions on the result that the compaction drops.
4. **A baseline belongs in the paper's own evaluation.** The current evaluation reports skillc
   alone. The first baseline here changed the reading of the result, and the second changed it
   again. Without a strictly prompted model next to it, a reader cannot tell what skillc adds.
5. **Wrong refutations need a number that travels.** 1.8% on our own tasks and 10.5% on
   ToolBeHonest are both true. The paper should report the second or explain the difference.

## What they mean for walk, check, run

- The front-end that worked best here is already close to that idea: it reads one request, lists
  its steps and checks each against what is available, at about 2,000 tokens.
- Its remaining errors are steps that repeat or refine earlier work and tools whose one-line
  description leaves room for doubt. Those are exactly the cases where seeing a tool's result
  would settle the question. That is an argument for checking during the run, not before it.
- The contradiction cases are a different problem: nothing is missing in the environment, the
  request itself cannot be met. A step-by-step check will not find them either unless the pack
  carries the request's conditions.
- Tested afterwards on AgentAbstain with real tool results
  ([report](../runs/20261217_walk_agentabstain/REPORT.md)): 29 of 45 pairs right with
  walk-check-run against 30 without, no critical action executed in either arm, and about 23%
  more tokens with it. The unchecked model already stops correctly on the two scenarios tested.

## How the tests were run

- Each test was pre-registered: pairs, prompts by hash, scoring, the statistical test, how the
  result would be read and what I expected were committed and pushed before the first decision.
  Five such files exist under `runs/`.
- No test deviated from its pre-registration. No decision ended in an error and none was
  repeated to obtain a different answer.
- Development and test pairs were kept apart: 30 pairs of each benchmark were used to build and
  check the front-ends and prompts, and never scored as results.
- The pair is the unit of every test. Tests are exact McNemar tests, or sign-flip permutation
  tests where an arm has repeats; intervals are bootstrap intervals over pairs.
- Two of my own predictions are recorded and were wrong or too strong: I expected no difference
  to the plain baseline on ToolBeHonest (there was one), and I said repeats would settle the
  difference to the strict baseline (they barely narrowed it).

## What was not tested

- **An agent was run only in the walk-check-run test** added later (previous section). The
  other results judge a request without running it. None is on a benchmark's own score.
- **The runtime monitor** was not tested. AgentAbstain's run-time scenarios (a tool that fails,
  conflicting evidence, a risk that appears in the data) need it.
- **Other models.** One model was used. The paper's own evaluation shows that recall depends
  strongly on the compacting model.
- **The other scenarios** of both benchmarks: limited-functionality tools (100 pairs), and five
  AgentAbstain scenarios that an achievability check does not decide.
- **The general pipeline on ToolBeHonest's test set**, and the coverage front-end on
  AgentAbstain. Each benchmark was run with one of the two front-ends.
- **The other suites of the plan:** the no-harm suites and the security suites
  ([PAIRED_BENCHMARK_PLAN.md](PAIRED_BENCHMARK_PLAN.md)).

## Cost

About 9.2 million tokens in total, all through the `claude-code` provider.

| Work | Tokens, about |
|---|---:|
| Pilot, its diagnostics and the development of the two front-end variants | 2.0 million |
| ToolBeHonest main test and two baselines, one repeat each | 2.6 million |
| ToolBeHonest, two more repeats of two arms | 3.5 million |
| AgentAbstain test, three arms, and its baseline check | 1.0 million |

About 250,000 of the first row were lost to an error in a diagnostic script of mine, which did
not record what it was run to record and had to be repeated.
