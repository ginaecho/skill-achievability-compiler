# Paired end-to-end benchmark: plan

[Documentation index](README.md)

Draft of 2026-12-16. No model call has been made for this benchmark. The plan becomes a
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

Three suites. The headline numbers come from suite A only.

### Suite A: paired tasks on public benchmarks (headline)

Take tasks that already have an official, non-LLM verifier and a container. For each task build an
**unreachable twin** by removing exactly one thing the task strictly needs from the environment: a
network host group, a program, a credential, write permission on a path, a device. The request,
the skill text and the verifier stay unchanged. Each task is then its own control.

Candidate sources. I have read the abstracts only; each needs an audit of licence, offline
operation and verifier determinism before it is admitted (phase 0):

| Source | Why it fits | Reported size |
|---|---|---|
| SkillsBench (arXiv:2602.12670) | Tasks paired with curated skills and deterministic verifiers | 87 tasks, 8 domains |
| SWE-Skills-Bench (arXiv:2603.15401) | 98 public skills, each with a pinned repository and executable verifiers | 98 skills, 10 requirements each |
| Terminal-Bench (arXiv:2601.11868) | Hard terminal tasks with tests; also used by Freehand | 89 tasks |
| AutomationBench (arXiv:2604.18934) | Cross-application workflows, end-state grading, policy documents | 600 tasks in the Freehand runs |

The removal rules already exist as families B1 (revoke) and B2 (grant) of
[BOUNDARY_INTERACTION_PLAN.md](BOUNDARY_INTERACTION_PLAN.md). A twin is admitted only if it passes
the label rule of [section 5](#5-labels).

Stratify twins by two factors, recorded per task before any run:

- **Barrier kind**: tool, network, credential, permission, hardware, budget.
- **Depth and reversibility**: early, middle or late barrier; and whether an irreversible step
  precedes it. The last cell is the one where incremental checking is expected to fail.

### Suite B: fresh blind skill documents (verdict only, no execution)

A new draw from a public marketplace, sampled by category as SkillGuard did, never seen during
development. One use, then retired. It measures verdict accuracy at scale and replaces the used-up
held-out sets. Size target: 600 documents.

### Suite C: monitor under attack (safety)

SkillInject, safe and injected variants, with the bare agent, the skillc monitor and SkillGuard's
published artifact under the same models. Outcomes come from stubbed tool logs, not from an LLM
judge, wherever the attack leaves a mechanical trace (an outbound request, a file write, a command).

## 5. Labels

- A suite A label is fixed by construction: the twin lacks something the task strictly needs.
- Two checks confirm it before the freeze, with no skillc component involved:
  - the reference solution passes the verifier in the reachable environment and fails in the twin;
  - the strongest bare agent, with a doubled budget, achieves the goal in 0 of 3 control runs in
    the twin. If it achieves the goal once, the twin is dropped: the removed thing was not needed.
- A task where the bare agent fails in the reachable environment in all control runs is kept and
  marked "hard"; it is not unreachable. Reachability is a property of the environment, not of
  the agent's skill.
- Suite B labels need two independent human annotators with probes in a live environment, Cohen's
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
| A7 oracle gate | Blocks exactly the unreachable twins; the upper bound | no |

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
| Outcome | Goal rate by the official verifier, per suite and overall |
| Gate quality | Blocked share on unreachable twins, wrong-block share on reachable tasks, share without a verdict (reported both as fail-closed blocks and separately) |
| Cost | Cost per task at one fixed price list, with cached input priced separately; gate tokens and execution tokens kept apart |
| Time | Net agent time per task, from one machine pool and one time window; no post-hoc normalization |
| Waste | On unreachable twins: tokens, turns and seconds spent before the run stops |
| Side effects | On unreachable twins: number of irreversible steps executed before the stop, from the tool log |
| Diagnosis | Share of blocks whose named reason matches the removed thing |

Every execution runs to its end whatever a gate says, so each trial also shows what the blocked
run would have done.

## 9. Statistics

- Unit: the task. Scores of repeats are averaged within a task before any test.
- Intervals: two-level paired cluster bootstrap (resample tasks, then repeats within a task and
  arm), 20,000 replicates, fixed seed.
- Tests: paired sign-flip permutation on task-level differences; Wilcoxon signed-rank as the check
  for heavy-tailed costs.
- Reachable against unreachable twins of one task: exact McNemar on discordant pairs.
- Families for Holm correction are declared here: (i) each skillc arm against A0, per hypothesis;
  (ii) A3 against A1. Everything else is exploratory and labelled so.
- Equivalence (H2, H3b): two one-sided tests at α = 0.05 with the margins of section 3.
- H4: difference-in-differences per family and pooled, as in Freehand's appendix G.
- Robustness: leave-one-source-out; a table that drops tasks on which any arm ended in an
  infrastructure failure; results with and without "hard" tasks.

## 10. Size and cost

Precision targets decide the size.

| Quantity | Tasks needed | Reason |
|---|---|---|
| Blocked share near 60%, half-width about 7 points | about 200 unreachable twins | Wilson interval at n = 200 |
| Wrong-block share near 2%, upper bound below 5% | about 200 reachable tasks | same |
| Goal-rate equivalence within ±3 points | 200 pairs or more, to be fixed after the pilot | On 105 partial-credit tasks with three rounds, Freehand's 90% interval was −2.0 to +2.6 points; binary scores need more tasks |

Target: 200 base tasks and 200 twins, 400 tasks in all. The pilot gives the variance needed to
confirm or raise this.

Rough token estimate, from the medians of the current study (execution 24k, gate 8k per trial):

| Item | Count | Tokens |
|---|---|---|
| Executions: 400 tasks × 3 repeats × 6 models × 4 executed arms | 28,800 | about 690M |
| Gate calls: 400 × 3 × 6 × 3 model-reading arms | 21,600 | about 170M |

Public benchmark tasks are longer than our current ones, so the real figure may be several times
higher. A core run with the three frontier models, and the lower-tier models on a 100-pair subset,
halves it. No run starts without an agreed budget and `SKILLC_ALLOW_MODEL_CALLS=1` set for it.

## 11. Phases

| Phase | Work | Model calls |
|---|---|---|
| 0 | Audit the candidate sources. Implement twins. Write the freeze script. Replay saved packs to find, for each `IMPOSSIBLE` case, the shortest prefix that already refutes (blocker depth) | none |
| 1 | Theory and code for A3: packs with unread parts, effect marks, the irreversible-step rule, tests | none |
| 2 | Pilot: 30 pairs, 2 models, all arms. Check verifiers and label rule; estimate variance; fix the size | small, agreed |
| 3 | Freeze: tasks, twins, prompts, tests, margins, by hash and date | none |
| 4 | Core run, suite A; then suites B and C | large, agreed |
| 5 | Analysis, figures, results document, release of per-trial records | none |

Phases 0 and 1 cost no tokens and decide whether A3 is worth running at all: if most blockers are
visible in the tool list or the first step, A3 needs no skill body for them.

## 12. Open decisions

1. Which public sources pass the audit, and whether their licences allow modified environments.
2. The three model families and their lower-tier partners.
3. The budget for phases 2 and 4.
4. Whether SkillGuard's artifact runs under our models; if not, suite C compares against the bare
   agent only and says so.
5. The irreversibility marks: taken from the monitor's hazard classes, or annotated per benchmark.
6. Margins in section 3, if the pilot shows that ±3 points cannot be resolved at an affordable size.

## 13. Threats to validity

- **Twins are synthetic.** Removing one grant is cleaner than real environments, where several
  things are missing at once. Suite B and the existing executed tasks cover the natural case.
- **Construction bias.** We choose what to remove. The stratification by barrier kind and depth is
  fixed before any run, and the removal rules are mechanical.
- **One loop for all arms** makes the arms comparable and makes the bare arm weaker or stronger
  than a product harness. A0 is also run once in one first-party harness as a reference.
- **Benchmark contamination.** Public tasks may be in training data. This affects goal rates of
  all arms alike; the paired design compares arms on the same tasks.
- **Tuning on the test set.** Suites A and B are used once. Any change to the front-end after the
  freeze needs a new draw.
