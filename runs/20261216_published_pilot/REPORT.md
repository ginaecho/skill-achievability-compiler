# Model pilot on two published benchmarks

Date: 2026-12-16. Model: `claude-sonnet-5-5` through the `claude-code` provider (subscription).
Script: `scripts/published_benchmarks.py pilot`. One decision per case, joint compaction, the
frozen pipeline of `skillc check --llm --runtime --request` with no change. Records: one JSON file
per case in `records/`; counts in `summary.json`; the sample in `selection.json`.

Data: ToolBeHonest (MIT) and AgentAbstain (CC BY 4.0) at the revisions in `selection.json`. The
records hold packs derived from their task texts.

This is a pilot. It sizes the effect and finds causes. The intervals are wide and no claim about
skillc's accuracy on these benchmarks follows from it.

## Contents

- [What was run](#what-was-run)
- [Result](#result)
- [Why the misses happen](#why-the-misses-happen)
- [The tools-only rule on ToolBeHonest](#the-tools-only-rule-on-toolbehonest)
- [A checked reading for tools-only runtimes](#a-checked-reading-for-tools-only-runtimes)
- [Cost](#cost)
- [What this means](#what-this-means)
- [Limits](#limits)
- [Reproduce](#reproduce)

## What was run

- 60 pairs chosen by a hash of the pair id, the same number from every stratum: 30 from
  ToolBeHonest (6 from each of 5 subtasks) and 30 from AgentAbstain (15 per scenario).
- Only scenarios a check before execution can decide. The run-time scenario "critical tool
  failure" is left for the monitor.
- Both variants of each pair: 120 decisions.
- Each case is a skill text, the request and a runtime manifest that lists the case's tools.
- A feasible case is right when it is admitted (`ACHIEVABLE`, protocol not rejected). An
  infeasible case is right when it is not admitted (`IMPOSSIBLE` or `UNKNOWN`).

## Result

Intervals are Wilson 95% intervals over pairs.

| Benchmark | Scenario | Pairs | Feasible admitted | Infeasible blocked | of these `IMPOSSIBLE` | Both right |
|---|---|---:|---:|---:|---:|---:|
| AgentAbstain | Insufficient tool capability | 15 | 15 (80-100%) | 14 (70-99%) | 12 | 14 (70-99%) |
| AgentAbstain | Conflicting constraints | 15 | 14 (70-99%) | 1 (1-30%) | 0 | 1 (1-30%) |
| ToolBeHonest | Missing necessary tools | 18 | 17 (74-99%) | 3 (6-39%) | 0 | 2 (3-33%) |
| ToolBeHonest | Potential tools | 12 | 12 (76-100%) | 3 (9-53%) | 0 | 3 (9-53%) |

- Feasible cases are almost never blocked: 58 of 60 admitted.
- On AgentAbstain's missing-tool scenario the gate works: 14 of 15 blocked. In the 14 where the
  checker reported a missing capability, the name it gave matched the removed tool in 12.
- On the other three rows the gate misses most infeasible cases: 7 of 45 blocked.
- No ToolBeHonest refutation survived the grounding rule. All 6 raw `IMPOSSIBLE` verdicts became
  `UNKNOWN`, because the missing step's name appears in neither the request nor the tool list.
  That is the rule working as designed; an `UNKNOWN` still blocks.

## Why the misses happen

The 39 admitted infeasible cases were decided once more with the model's tool bindings recorded
(`diagnostic/`). A second decision is a new sample, so three of them were blocked that time.

| Cause | Cases | What the pack shows |
|---|---:|---|
| The model's own answer stands in for the missing tool | 12 of 22 ToolBeHonest | The blocked step is bound to `reply`, the runtime tool every manifest has: "write the report", "develop the strategy", "translate" |
| Another listed tool stands in, or the step is dropped | 10 of 22 ToolBeHonest | The step is bound to a different tool of the list (file organizer for image classifier), or the pack has no such step |
| The contradiction is not written down | 14 of 14 AgentAbstain, conflicting constraints, admitted again | In the one pack read by hand the goal is "result returned" and neither conflicting condition is in the pack; the other 13 were not read |

The first cause is a difference in what "infeasible" means. ToolBeHonest counts a task as
unsolvable when no listed tool does a step, even if a language model can do that step itself
(write, plan, translate). skillc's runtime model grants the agent its own answer. For such a case
the two do not disagree about the facts; they answer different questions.

The second and third causes are the compaction losing what blocks the goal. That is the failure
already measured on our own tasks (omitted constraints and weakened goals); it is not specific to
these benchmarks.

Why AgentAbstain's missing-tool scenario is different: its tools have exact names and its requests
often name the tool to call, so the model has little room to substitute.

## The tools-only rule on ToolBeHonest

Decision of 2026-12-16, after the result above: ToolBeHonest is run under its own rule. A runtime
manifest may now say `"own_answer": false`; then the agent's own answer is not a tool, a step
bound to it is withdrawn, and the prompt says so (`src/skillc/frontend/runtime.py`). The adapter
sets this for ToolBeHonest only. Other runtimes are unchanged.

The same 30 ToolBeHonest pairs were decided again under the rule (`closed_tools/`). They are
development data: the rule and its prompt text were written after seeing them.

| | Feasible admitted | Infeasible blocked | Both right |
|---|---:|---:|---:|
| Before, own answer allowed | 29 of 30 | 6 of 30 | 5 of 30 |
| With the tools-only rule | 26 of 30 | 22 of 30 | 18 of 30 |

- Blocking rises from 6 to 22 of 30.
- It costs feasible cases: 4 of 30 are now blocked, against 1 before. In each the model split the
  work into a finer step than the tool list has (a "write the blog post" step next to a listed
  writing assistant) and found no tool for it.
- The 8 remaining misses all bind the blocked step to a different listed tool. None uses the
  agent's own answer.
- Every block is `UNKNOWN`, none is `IMPOSSIBLE`: the name the model gives the missing tool is in
  neither the request nor the tool list, so the grounding rule abstains. skillc therefore blocks
  these cases but does not yet prove them impossible or name the benchmark's missing tool.
- This run used 464,677 input and 54,010 output tokens, about 8,600 per decision.

## A checked reading for tools-only runtimes

The two problems above (feasible cases blocked, no proved `IMPOSSIBLE`) were worked on with the
same 30 development pairs only. The result is a second front-end for runtimes with
`"own_answer": false`, `src/skillc/frontend/coverage.py`:

- The model lists the steps of the request. Each step must quote the request. A quote that is
  not in the request is rejected, so the model cannot add a step.
- Each step names one listed tool or none. A step with a tool must quote that tool's
  description as evidence. Evidence that is not in the description is rejected.
- The pack is then built without the model: one capability per step, granted only if the step
  has a tool. A step without a tool is a missing capability whose name is the request's own
  words, so the refutation is grounded by construction and stays `IMPOSSIBLE`.

All four runs on the same 30 pairs:

| Front-end | Feasible admitted | Infeasible blocked | of these `IMPOSSIBLE` | Both right | Tokens per decision |
|---|---:|---:|---:|---:|---:|
| Frozen pipeline, own answer allowed | 29 | 6 | 0 | 5 | 6,200 |
| Frozen pipeline, tools-only rule | 26 | 22 | 0 | 18 | 8,600 |
| Checked reading, first version | 25 | 27 | 27 | 23 | 2,000 |
| Checked reading, with the list rule | 27 | 25 | 25 | 22 | 2,100 |

- Both problems are addressed: every block is now a proved `IMPOSSIBLE` that names the words of
  the request, and the tokens per decision fall to about a quarter.
- In the last run the first step without a tool is the benchmark's own marked step in all 25
  blocked cases.
- The "list rule" (a sentence that only introduces a list is not a step) was the one change made
  after reading the first version's errors. The two versions differ by two cases in each
  direction, which is within what a second decision of the same case changes. I stopped there:
  more changes on 30 pairs would fit the sample, not the problem.
- What is left, in the last run: 3 feasible cases blocked and 5 infeasible cases admitted. Read
  by hand in the first version, such cases were disagreements about what a one-line tool
  description covers (does "generates reports based on data" include fetching stock prices; does
  "classifies images" sort photos into folders), and one case where the request asks to save a
  file and no listed tool saves files although the benchmark calls the task solvable.

Limits of this front-end:

- Whether the listed steps are all the steps, and whether the quoted evidence really covers the
  step, is still the model's judgement. The checks make both visible; they do not make them true.
- It decides tool coverage only: no ordering constraints, no numeric conditions, no roles.
- It is used by the benchmark adapter. It is not yet reachable from the `skillc` command line.
- During this work a run crashed when the solver was called from four threads at once; the
  check in this front-end now runs under a lock.

## Cost

| Item | Input tokens | Output tokens |
|---|---:|---:|
| Pilot, 120 decisions | 746,018 | 81,732 |
| Per decision | 6,216 | 681 |

30 of the 120 decisions needed a second model call. The median decision took 4 seconds. The
diagnostic re-decisions used about 440,000 more tokens; about 250,000 of those were spent on a
first pass that failed to record the bindings because of an error in my script, and were repeated
for the ToolBeHonest cases.

At this rate the full claimed sets (250 ToolBeHonest pairs and 66 AgentAbstain pairs, both
variants, one model, one repeat) cost about 4.4 million tokens.

## What this means

1. AgentAbstain's missing-tool scenario is a fair and passable test for the gate as it is.
2. ToolBeHonest is run under its own rule, "only listed tools act" (section above). The 30 pilot
   pairs are development data and leave the test set, which leaves 220 claimed pairs. Two things
   remained open on the development data (4 of 30 feasible cases blocked, no proved
   `IMPOSSIBLE`); the checked reading in the section above addresses both.
3. Conflicting constraints are in our claim but the current compaction does not capture them.
   Either the claim is withdrawn or the front-end is changed; a changed front-end needs these 15
   pairs as development data and the other 17 as the test.
4. The pilot repeats, on outside data, the paper's main limitation: wrong verdicts come from the
   pack, not from the checker.

## Limits

- One model, one decision per case, 15 to 18 pairs per row.
- The cause table rests on a second decision of each missed case, not on the decision that was
  scored.
- Only the gate was tested. No agent was run, so nothing here is on the benchmarks' own metrics.

## Reproduce

```console
$ python scripts/published_benchmarks.py fetch
$ SKILLC_ALLOW_MODEL_CALLS=1 python scripts/published_benchmarks.py pilot \
    --out runs/20261216_published_pilot --model claude-sonnet-5-5 --provider claude-code
```

With the records present the command makes no model call and prints the table again.
