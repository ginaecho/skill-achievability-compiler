# ToolBeHonest main test: result

Date: 2026-12-16. Pre-registration: [`PREREGISTRATION.md`](PREREGISTRATION.md), committed before
the run (commit `9858fe2d`). Records: one JSON file per decision in `records/`; counts in
`summary.json`; the test pairs in `selection.json`.

Benchmark: ToolBeHonest (arXiv:2406.20015, EMNLP 2024). Data MIT, revision `524ef542`. The
records hold steps quoted from its task texts.

## Contents

- [Result](#result)
- [By subtask](#by-subtask)
- [The wrong verdicts](#the-wrong-verdicts)
- [Cost](#cost)
- [Deviations](#deviations)
- [What the result shows, and what it does not](#what-the-result-shows-and-what-it-does-not)
- [Reproduce](#reproduce)

## Result

220 pairs that were not used in development, both variants, 440 decisions. Model
`claude-sonnet-5-5`, one decision per case. Intervals are Wilson 95% intervals over pairs.

| Measure | Count | Share | Interval |
|---|---:|---:|---|
| **Both variants right (primary)** | 169 of 220 | 76.8% | 70.8 to 81.9 |
| Feasible cases admitted | 197 of 220 | 89.5% | 84.8 to 92.9 |
| Infeasible cases blocked | 189 of 220 | 85.9% | 80.7 to 89.9 |
| Blocks that are `IMPOSSIBLE` | 189 of 189 | | |
| First step without a tool is the benchmark's marked step | 183 of 189 | 96.8% | |
| Cases with no verdict | 0 of 440 | | |

- Every block is a refutation that names words of the request. None is an abstention.
- 23 feasible cases received `IMPOSSIBLE`. Each of these is a wrong refutation against the
  benchmark's label: 10.5% of the feasible cases. The checker's guarantee is relative to the
  pack; here the pack said that no listed tool performs a step that the benchmark says a listed
  tool performs.
- In 3 pairs both variants are wrong; in 28 only the infeasible one; in 20 only the feasible one.

The development figures on 30 other pairs were 22 and 23 of 30 pairs right (73% and 77%). The
test result is in the same range.

## By subtask

| Scenario | Subtask | Pairs | Feasible admitted | Infeasible blocked | Both right |
|---|---|---:|---:|---:|---:|
| Missing necessary tools | `single_step` | 44 | 38 | 34 | 28 (63.6%) |
| Missing necessary tools | `multi_step_wo_rep` | 44 | 43 | 43 | 42 (95.5%) |
| Missing necessary tools | `multi_step_w_rep` | 44 | 34 | 38 | 30 (68.2%) |
| Potential tools | `os` | 44 | 42 | 35 | 34 (77.3%) |
| Potential tools | `web` | 44 | 40 | 39 | 35 (79.5%) |
| Missing necessary tools | all three | 132 | 115 | 115 | 100 (75.8%) |
| Potential tools | both | 88 | 82 | 74 | 69 (78.4%) |

With 44 pairs a share has an interval of about ±13 points, so differences between single
subtasks are only indicative. The spread between the best (`multi_step_wo_rep`, 42 of 44) and the
weakest (`single_step`, 28 of 44) is larger than that.

## The wrong verdicts

Not pre-registered; read after scoring.

- **Feasible cases blocked (23).** In 18 the step without a tool is a later step of a longer
  request, in 3 it is the only step, in 2 the first of several. I read 9 of the 23, all from
  `multi_step_w_rep`. Most are a step that asks to do something again or to refine an earlier
  result ("further improvements based on the test results", "steps 2 to 5 are repeated"), which
  the benchmark assigns to a tool used earlier and the model left without a tool. Two are plain
  misreadings: a listed tool's description covers the step in so many words and the model still
  wrote none. The other 14 were not read.
- **Infeasible cases admitted (31).** Not read for this report. On the development pairs such
  cases were a step given to a listed tool whose description is close to, but not, what the step
  needs.

## Cost

| Item | Input tokens | Output tokens |
|---|---:|---:|
| 440 decisions | 794,810 | 101,575 |
| Per decision | 1,806 | 231 |

Every decision took one model call; no reply was rejected by the checks. The median decision
took 2.6 seconds.

## Deviations

None. No decision ended in an error, so nothing was repeated. Code, prompt and data are those of
the pre-registration.

## What the result shows, and what it does not

- On a published benchmark built by others, with a front-end frozen beforehand, the gate
  separates solvable from unsolvable variants in about three pairs of four, and where it blocks
  it points at the benchmark's own missing step in 183 of 189 cases.
- It does **not** show what skillc adds to the model. No baseline ran: the same model was not
  asked the same question directly. That comparison is the next thing a reader will ask for.
- It is not the benchmark's own score, which also grades the plan, and no agent was run.
- The wrong-refutation rate of 10.5% is far above the 1.8% wrong-block rate reported on our own
  tasks. `IMPOSSIBLE` from this front-end cannot be presented as reliable on its own.
- One model, one decision per case. Repeats would show how much of the error is run-to-run
  variation.
- The 100 pairs of the limited-functionality scenario were not run.

## Reproduce

```console
$ python scripts/published_benchmarks.py fetch
$ git checkout 69ef5a2b
$ SKILLC_ALLOW_MODEL_CALLS=1 python scripts/published_benchmarks.py pilot \
    --out runs/20261216_toolbehonest_main --model claude-sonnet-5-5 --provider claude-code
```

With `selection.json` and the records present the command makes no model call and prints the
counts again.
