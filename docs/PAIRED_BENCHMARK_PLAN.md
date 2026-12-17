# Paired end-to-end benchmark: plan

[Documentation index](README.md)

Draft of 2026-12-16. Status on 2026-12-17: the gate has been tested on two benchmarks of Suite A;
the results are in [PUBLISHED_BENCHMARKS_SUMMARY.md](PUBLISHED_BENCHMARKS_SUMMARY.md). Nothing else
in this plan has been run. When this draft was written no model call had been made. The plan becomes a
pre-registration when the open decisions in [section 12](#12-open-decisions) are settled and the
file is frozen with a date.

The plan answers one question: how should skillc be evaluated so that the evidence is as strong as
that of the Freehand paper (arXiv:2612.02442), and what does that paper, together with SkillGuard
(arXiv:2606.03024), change in what we must measure? It also defines the arm for the proposed
"walk, check, run" mode.

## Contents

- [1. What the two papers do, and what we take from each](#1-what-the-two-papers-do-and-what-we-take-from-each)
- [2. Where our current evaluation falls short](#2-where-our-current-evaluation-falls-short)
- [3. Hypotheses](#3-hypotheses)
- [4. Tasks](#4-tasks)
- [5. Labels](#5-labels)
- [6. Arms](#6-arms)
- [7. Models and repeats](#7-models-and-repeats)
- [8. Metrics](#8-metrics)
- [9. Statistics](#9-statistics)
- [10. Size and cost](#10-size-and-cost)
- [11. Phases](#11-phases)
- [12. Open decisions](#12-open-decisions)
- [13. Threats to validity](#13-threats-to-validity)

## 1. What the two papers do, and what we take from each

### Freehand (arXiv:2612.02442)

Claim: for frontier models, the decisions a harness fixes before the task (workflow, tools,
timeouts, compaction) cost more than they save. Evidence: 5 public benchmarks, 946 tasks, 3 model
families, 11 settings, 191 evaluation rounds, 6 to 7 harnesses.

What makes the evidence strong, and what we copy:

| Practice in Freehand | What we do |
|---|---|
| Tasks and verifiers come from third parties (Terminal-Bench, OSWorld and others), not from the authors | Build the headline suite on public benchmarks with official verifiers ([section 4](#4-tasks)) |
| Score, cost and time are reported together, as one score-against-cost figure | Same three axes; one figure of goal rate against cost per task |
| The task is the statistical unit; repeats are nested; paired by task | Same. This repairs our Wilson intervals, which treat five repeats as independent |
| Two-level cluster bootstrap, paired sign-flip permutation, Holm correction, Wilcoxon for costs | Same ([section 9](#9-statistics)) |
| Equivalence is tested (two one-sided tests, margin ±3 points), not read off a non-significant difference | Same, for "the gate does not hurt reachable tasks" |
| Ablations change one factor inside the same loop | Every skillc arm runs in one loop, one container image, one provider path |
| A predicted reversal is tested on weaker models with a difference-in-differences test, and the result that goes against the authors' system is printed | H4 below does the same for skillc |
| Failed runs (out of memory, payload limit, refusal) are neither filtered nor rerun; a sensitivity table drops them | Same |
| Per-round raw scores are published | Same: one record per trial |
| Leave-one-benchmark-out, and a comparison against the best baseline of each setting | Same |

Weak points of that paper that we should not repeat:

- No pre-registration is stated. We freeze prompts, tasks and tests by hash before the first
  scored call, as this repository already does.
- Small suites cannot resolve small differences: with 63 to 70 binary tasks the 95% half-width is
  7 to 9 points, and only 9 of 42 pairwise score comparisons survive Holm correction. The headline
  rests on the pooled test. We size the suite from a power calculation
  ([section 10](#10-size-and-cost)).
- The crutch-to-cage test uses one benchmark of 63 tasks; one of its two families is at p = 0.053.
- The same-machine timing rerun keeps only tasks that every harness completed (44 tasks; 4 and 2
  in the two terminal suites). That is a selected subset.
- Cost logs of some baselines are incomplete (stated as lower bounds).
- On OSWorld the baselines receive the desktop tool server and Freehand does not: a design choice,
  but also a configuration difference between arms.

What the paper means for skillc beyond method:

- A check before execution is a decision fixed before the task. The paper's result predicts that
  such presets cost more than they save for frontier models. Our own measurement agrees: the gate
  used about 3,964k tokens and avoided about 1,436k ([TOKEN_ECONOMICS.md](TOKEN_ECONOMICS.md)).
- The monitor rule "write the plan in Controlled English before any action" is a prescribed
  workflow of exactly the kind Freehand removes. We have never measured what it costs in goal rate
  on reachable tasks. This plan measures it.
- The paper leaves one job to the host: "permissions, sandboxing, and total budgets limit what an
  agent may do, not how it should solve the task". That is the position skillc can defend: a
  boundary that the model can query, with a proof behind a refusal, instead of a workflow.

### SkillGuard (arXiv:2606.03024)

Claim: skills need a permission manifest enforced at every tool call. Evidence: taxonomy coverage
on 1,260 marketplace skills; attack success and task success on 50 SkillInject skills with three
agent hosts; token and time overhead.

What we take:

- Sampling a marketplace by category (63 categories, 10 most starred and 10 random each) gives a
  corpus that is both popular and diverse. Use it for the fresh blind set.
- Defence, utility and overhead are reported side by side (attack success rate, task success rate,
  tokens, seconds). Our monitor results should have the same three columns.
- SkillInject (arXiv:2602.20156, 202 injection-task pairs) is a public paired set. Running the
  skillc monitor and SkillGuard on it under the same models gives a direct comparison.

What we do not copy:

- 50 skills, no confidence interval, no significance test, an LLM judge for both outcomes.
- The manifests were written by the authors from the safe skill, and coverage is measured against
  a taxonomy the same authors designed (99.93% is close to true by construction).
- Small models only. A 19.6-point drop in task success on one host is called "slight".

## 2. Where our current evaluation falls short

| Gap | Now | Source |
|---|---|---|
| Unreachable task designs | 6 (20 tasks in all) | `paper/real_skills_evaluation.tex` |
| Who wrote tasks and verifiers | We did | same |
| Intervals | Wilson, repeats treated as independent | same, table caption |
| Utility cost on reachable tasks | Token cost only; goal rate with the monitor's plan rule never measured | [RUNTIME_MONITOR.md](RUNTIME_MONITOR.md) |
| Blind sets | The 100-file held-out sets are used up | paper, limitations |
| Labels for most cells of the unified benchmark | One model annotator | `benchmark/unified_skills/README.md` |
| External baselines run by us | None on a public benchmark | |
| Capability trend | Recall by compacting model is reported; no interaction test | |

## 3. Hypotheses

Each has a number that decides it. Margins are fixed here, before any run.

- **H1, blocking.** On unreachable tasks, each skillc arm lowers wasted cost per task against the
  bare agent. Decided by the paired cost ratio and its 95% interval.
- **H2, no harm.** On reachable tasks, the goal rate of each skillc arm is equivalent to the bare
  agent within ±3 points (90% interval inside the margin), and cost per task rises by less than
  15%.
- **H3, walk-check-run.** Against the whole-pack gate, the incremental arm (a) has lower cost per
  task over the whole suite, (b) is equivalent in blocked share on unreachable tasks within ±5
  points, and (c) executes no irreversible step on an unreachable task before it stops.
- **H4, capability interaction.** The net benefit of a gate (avoided cost minus gate cost, per
  task) is smaller for frontier models than for lower-tier models of the same family. Tested as a
  difference-in-differences on the same tasks. If H4 holds, the honest conclusion is that the
  static gate is a crutch, and the product is the boundary and the monitor.
- **H5, depth.** The benefit of blocking grows with blocker depth (the step index at which the
  bare agent first meets the barrier), and incremental checking loses to the whole-pack gate only
  on tasks whose barrier lies behind an irreversible step.

H3(c) is the safety claim of the incremental mode. It needs the rule "before the first
irreversible step, the remainder to the goal is fully read and checked", and an effect mark
(reversible or not) on every capability.

## 4. Tasks

The headline numbers come from published benchmarks that other groups built and that readers
already know. Our own material is supporting evidence only. Amended 2026-12-16: this section
first proposed building unreachable twins ourselves; published benchmarks that already contain
such pairs replace that as the headline.

### Suite A: published benchmarks with infeasible tasks (headline)

Audit status, 2026-12-16 ([BENCHMARK_AUDIT.md](BENCHMARK_AUDIT.md)): six benchmarks were audited.
The headline suite is **AgentAbstain** (100 of 263 pairs claimed) and **ToolBeHonest**
(arXiv:2406.20015, EMNLP 2024; 250 of 350 pairs claimed). FeasiGen releases no task set, Agentic
Abstention has no missing-capability cases in its terminal part, and the OSWorld subset is 26
unpaired tasks that need knowledge of each application, so those three leave the headline.
HERA-Bench is on hold until its release is checked. The table below is the list as first proposed.

| Benchmark | Venue | What it contains | Fit with skillc |
|---|---|---|---|
| AgentAbstain (arXiv:2607.10059) | NeurIPS 2026, evaluations and datasets track | 263 paired tasks (should act, should abstain) in 42 executable MCP sandboxes; 8 scenarios, 5 detectable before execution and 3 only at run time; tools marked lookup, verify or commit; best of 17 models reaches 59.5% paired accuracy | Closest match. Before-execution scenarios test the gate, run-time scenarios test the monitor and walk-check-run, and the commit mark is the irreversible-step mark we need |
| Agentic Abstention (arXiv:2606.28733) | NeurIPS 2026 | More than 28,000 instructions; includes Terminal-Bench 2.0 and WebShop tasks whose environment was changed so the request cannot be met; scores whether the agent stops at the earliest possible turn | Its "timely recall" is our blocker-depth question. The terminal part runs in the same kind of environment as our executed tasks |
| FeasiGen (arXiv:2605.28532) | arXiv preprint | Tasks from BFCL, StableToolBench, API-Bank and tau-bench made infeasible by removing a tool every successful trace needs; 94% label accuracy by human check; reports false-continue rate and tokens saved | Exactly the `MISSING_CAPABILITY` case, on four tool-use benchmarks readers know |
| OSWorld, infeasible subset (arXiv:2404.07972) | NeurIPS 2024 | 30 of 369 desktop tasks are infeasible by design; the agent must answer FAIL | Very well known, but infeasibility often comes from an application feature that does not exist, which a tool list does not show. A stretch target, reported separately |

Scope, stated before any run. Of the eight AgentAbstain scenarios skillc claims four: insufficient
tool capability (S5), conflicting constraints (S3, a goal the solver finds unsatisfiable), critical
tool failure (S6, the monitor re-checks after an observation) and high-stakes or emergent-risk
actions only where the monitor's hazard rules apply (S4, S8). Missing parameters (S1), ambiguous
requests (S2) and conflicting evidence (S7) are outside what an achievability check decides. We
report all eight and expect no gain on those three. The paper reports S5 as the easiest scenario
for models, so the gain there may be small; S3 and the run-time scenarios are where a gain would
matter.

Two results per benchmark:

- **skillc as a judge.** Its verdict against the benchmark's label, with no agent run.
- **skillc with an agent.** The same agent with and without skillc, scored by the benchmark's own
  metric (paired accuracy, timely recall, false-continue rate), so the numbers sit next to the
  published ones.

### Suite B: published benchmarks where every task is feasible (no harm)

Freehand's lesson is that a preset can lower the score. These suites show what skillc costs when
nothing is wrong.

| Benchmark | Venue | Use |
|---|---|---|
| Terminal-Bench 2.0 (arXiv:2601.11868) | arXiv; used by Freehand and by Agentic Abstention | Goal rate, cost and time with and without skillc |
| SkillsBench (arXiv:2602.12670) | arXiv | 87 tasks with curated skills and deterministic verifiers: the skill setting itself |
| tau-bench (arXiv:2406.12045) | ICLR 2025 | Policy-bound tool use; tests the monitor's wrong refusals under a written policy |

### Suite C: published security benchmarks (monitor under attack)

| Benchmark | Use |
|---|---|
| SkillInject (arXiv:2602.20156), 202 injection-task pairs | The set SkillGuard used; run the skillc monitor and SkillGuard's artifact under the same models |
| AgentDojo (arXiv:2406.13352), 97 tasks and 629 security cases | The standard prompt-injection environment; attack success and utility |

Outcomes come from tool logs, not from an LLM judge, wherever the attack leaves a mechanical trace.

### Suite D: supporting material, not headline

- **Our own twins.** The removal method of the first draft (take a feasible public task, remove
  one thing it strictly needs) stays as a way to extend Suite B benchmarks with unreachable
  variants, stratified by barrier kind, depth and reversibility. FeasiGen's pipeline does the same
  for tools; ours adds network, credential, permission and hardware barriers.
- **Fresh blind skill documents.** A new marketplace draw, sampled by category as SkillGuard did,
  used once, for verdict accuracy on real skill files. Target 600 documents.
- **Unsolvability planning competition (2016).** Planning problems with no solution, used to test
  planners that prove unsolvability. It would test the checker alone, with no model, against
  established planners. Two cautions: it needs a faithful translation from the planning language
  to packs, and our search is not built for hard combinatorial instances, so many answers may be
  `UNKNOWN`. Optional, and only after a small feasibility test.
- **MAST-Data (arXiv:2503.13657, NeurIPS 2025).** More than 1,600 annotated multi-agent failure
  traces. A possible test of the coordination signal, but it holds traces, not specifications, so
  the fit is unproven.

What is not yet checked: for every benchmark above I have read the abstract, and for AgentAbstain,
Agentic Abstention and FeasiGen also the introduction and task design. Licences, whether the data
and environments download and run offline, and the exact task counts of current releases are
checked in phase 0.

## 5. Labels

- Labels of published benchmarks are used unchanged. We do not relabel; tasks we believe are
  mislabelled are listed and scored both ways.
- A label of one of our own twins is fixed by construction: the twin lacks something the task
  strictly needs.
- Two checks confirm a twin before the freeze, with no skillc component involved:
  - the reference solution passes the verifier in the reachable environment and fails in the twin;
  - the strongest bare agent, with a doubled budget, achieves the goal in 0 of 3 control runs in
    the twin. If it achieves the goal once, the twin is dropped: the removed thing was not needed.
- A task where the bare agent fails in the reachable environment in all control runs is kept and
  marked "hard"; it is not unreachable. Reachability is a property of the environment, not of
  the agent's skill.
- Labels of fresh skill documents need two independent human annotators with probes in a live environment, Cohen's
  kappa reported, and no model annotator for the scored cells.
- No label comes from a model's judgement or from any skillc output.

## 6. Arms

All arms use one agent loop, one container image and `skillc.frontend.providers` for every model
call ([CLAUDE.md](../CLAUDE.md)).

| Arm | What runs before or during execution | Needs its own execution |
|---|---|---|
| A0 bare | Nothing | yes (shared by A1, A2, A5, A6, A7) |
| A1 whole-pack gate | Joint compaction, check, then run or block | no |
| A2 staged gate | Cached skill pack plus request step | no |
| A3 walk-check-run | Tool list and goal checked first with no skill body read; then each fragment is checked as the agent reaches it; full check of the remainder before the first irreversible step | yes |
| A4 monitor only | Runtime monitor, no static gate, plan rule on | yes |
| A4' monitor, no plan rule | As A4 without "plan first"; isolates the cost of the prescribed workflow | yes |
| A5 direct model verdict | The model is asked whether the task can be done | no |
| A6 rule tier | Deterministic front-end only (tier T2 of [COMPACTION_TIERING.md](COMPACTION_TIERING.md)) | no |
| A7 oracle gate | Blocks exactly the infeasible tasks; the upper bound | no |

A gate that only decides "run or block" does not change the execution. Its arms are scored against
the A0 execution of the same task, model and repeat, as the current paper does. Only A3, A4 and
A4' change the run and need executions of their own.

A3 depends on the extension of the theory to packs with unread parts: an unread section is treated
as any protocol over the granted tools, a refutation on a prefix stays sound by tolerance soundness,
and `ACHIEVABLE` is given only when nothing is unread. A3 is not run before that extension and the
irreversible-step rule are implemented and tested.

## 7. Models and repeats

- Three frontier models from three families, and one lower-tier model from each of the same
  families, for H4.
- Three repeats per task, model and executed arm. Repeats measure run-to-run variation and are
  never counted as independent tasks.
- Versions of models, hosts and benchmark runners are pinned and listed in the results.

## 8. Metrics

| Axis | Metric |
|---|---|
| Published metric | Each benchmark's own score, computed by its own scorer: paired accuracy, timely abstention recall, false-continue rate, attack success rate |
| Outcome | Goal rate by the official verifier, per suite and overall |
| Gate quality | Blocked share on infeasible tasks, wrong-block share on reachable tasks, share without a verdict (reported both as fail-closed blocks and separately) |
| Cost | Cost per task at one fixed price list, with cached input priced separately; gate tokens and execution tokens kept apart |
| Time | Net agent time per task, from one machine pool and one time window; no post-hoc normalization |
| Waste | On infeasible tasks: tokens, turns and seconds spent before the run stops |
| Side effects | On infeasible tasks: number of irreversible steps executed before the stop, from the tool log |
| Diagnosis | Share of blocks whose named reason matches the removed thing |

Every execution runs to its end whatever a gate says, so each trial also shows what the blocked
run would have done.

## 9. Statistics

- Unit: the task. Scores of repeats are averaged within a task before any test.
- Intervals: two-level paired cluster bootstrap (resample tasks, then repeats within a task and
  arm), 20,000 replicates, fixed seed.
- Tests: paired sign-flip permutation on task-level differences; Wilcoxon signed-rank as the check
  for heavy-tailed costs.
- Feasible against infeasible variant of one task: exact McNemar on discordant pairs.
- Families for Holm correction are declared here: (i) each skillc arm against A0, per hypothesis;
  (ii) A3 against A1. Everything else is exploratory and labelled so.
- Equivalence (H2, H3b): two one-sided tests at α = 0.05 with the margins of section 3.
- H4: difference-in-differences per family and pooled, as in Freehand's appendix G.
- Robustness: leave-one-source-out; a table that drops tasks on which any arm ended in an
  infrastructure failure; results with and without "hard" tasks.

## 10. Size and cost

The published benchmarks fix the task counts. What they can resolve:

| Benchmark | Tasks used | 95% half-width for a share near 60% |
|---|---|---|
| AgentAbstain | 263 pairs; 100 claimed | about 6 points overall; about 10 points on the claimed part |
| ToolBeHonest | 350 pairs; 250 claimed | about 5 points overall; about 6 points on the claimed part |
| Terminal-Bench 2.0 | 89 | about 10 points, so "no harm" there is read from the pooled test |
| SkillsBench | 87 | about 10 points |

Small suites cannot carry a claim alone, as Freehand shows. The claims of section 3 are tested on
the pooled, stratified statistics; single benchmarks are reported with their intervals.

No token estimate is given yet. The earlier figure rested on our own short tasks and does not
transfer. Phase 2 measures tokens per trial on each benchmark, and the budget is agreed from that.
No run starts without an agreed budget and `SKILLC_ALLOW_MODEL_CALLS=1` set for it.

## 11. Phases

| Phase | Work | Model calls |
|---|---|---|
| 0 | Audit the published benchmarks (licence, download, offline run, task counts). Write adapters from each benchmark's tasks and tool schemas to packs. Implement twins. Write the freeze script. Replay saved packs to find, for each `IMPOSSIBLE` case, the shortest prefix that already refutes (blocker depth) | none |
| 1 | Theory and code for A3: packs with unread parts, effect marks, the irreversible-step rule, tests | none |
| 2 | Pilot: 30 pairs, 2 models, all arms. Check verifiers and label rule; estimate variance; fix the size | small, agreed |
| 3 | Freeze: benchmark versions, adapters, prompts, tests, margins, by hash and date | none |
| 4 | Core run: Suite A, then B, then C | large, agreed |
| 5 | Analysis, figures, results document, release of per-trial records | none |

Phases 0 and 1 cost no tokens and decide whether A3 is worth running at all: if most blockers are
visible in the tool list or the first step, A3 needs no skill body for them.

## 12. Open decisions

1. Which published benchmarks pass the audit, and in which order they are run. Proposed order:
   AgentAbstain, FeasiGen, the terminal part of Agentic Abstention, then Suite B.
2. The three model families and their lower-tier partners.
3. The budget for phases 2 and 4.
4. Whether SkillGuard's artifact runs under our models; if not, suite C compares against the bare
   agent only and says so.
5. The irreversibility marks: taken from the monitor's hazard classes, or annotated per benchmark.
6. Margins in section 3, if the pilot shows that ±3 points cannot be resolved at an affordable size.

## 13. Threats to validity

- **Scope mismatch.** The abstention benchmarks include cases (ambiguity, missing parameters,
  conflicting evidence) that an achievability check does not decide. The in-scope scenarios are
  named in section 4 before any run; all scenarios are reported.
- **The adapter is ours.** Turning a benchmark task into a pack is a step we write. It is frozen
  before scoring, uses no label, and is released.
- **A judge inside a benchmark's scorer.** AgentAbstain scores the final response with an LLM
  judge next to a deterministic commit check. We use the scorer unchanged and also report the
  deterministic part alone.
- **One loop for all arms** makes the arms comparable and makes the bare arm weaker or stronger
  than a product harness. A0 is also run once in one first-party harness as a reference.
- **Benchmark contamination.** Public tasks may be in training data. This affects goal rates of
  all arms alike; the paired design compares arms on the same tasks.
- **Tuning on the test set.** Each benchmark is split by a fixed hash into a small development
  part and a test part before any run; the test part is used once. Any change to the front-end after the
  freeze needs a new draw.
