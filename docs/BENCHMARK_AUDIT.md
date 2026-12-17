# Audit of published benchmarks for skillc (phase 0)

[Documentation index](README.md)

Phase 0 of [PAIRED_BENCHMARK_PLAN.md](PAIRED_BENCHMARK_PLAN.md). Done on 2026-12-16 by reading
each benchmark's repository and data. Nothing was executed and no model was called. Six
benchmarks are audited here; the others in the plan are not yet audited.

## Contents

- [Result](#result)
- [AgentAbstain](#agentabstain)
- [FeasiGen](#feasigen)
- [Agentic Abstention](#agentic-abstention)
- [ToolBeHonest](#toolbehonest)
- [OSWorld, infeasible subset](#osworld-infeasible-subset)
- [HERA-Bench](#hera-bench)
- [What this changes in the plan](#what-this-changes-in-the-plan)
- [Adapters and a check without a model](#adapters-and-a-check-without-a-model)
- [Model pilot](#model-pilot)
- [Main test on ToolBeHonest](#main-test-on-toolbehonest)
- [Gate test on AgentAbstain](#gate-test-on-agentabstain)
- [Walk, check, run on AgentAbstain](#walk-check-run-on-agentabstain)
- [Not yet audited](#not-yet-audited)

## Result

| Benchmark | Data released | Licence | Runs offline | Cases skillc can decide | Verdict |
|---|---|---|---|---|---|
| AgentAbstain | yes, 263 pairs | code MIT, data CC BY 4.0 | yes, pure Python sandboxes | 100 pairs (3 of 8 scenarios) | Use as headline |
| FeasiGen | no, code only | MIT | not applicable | all, in principle | Do not use as a benchmark; reuse the method |
| Agentic Abstention | partly | Apache 2.0 | terminal part needs Harbor and Terminal-Bench; web part needs WebShop assets and a search index | none in the terminal part; 251 web tasks of doubtful fit | Do not use as headline; reuse its timeliness metric |
| ToolBeHonest | yes, 350 pairs | MIT, code and data | yes, text only | 250 pairs claimed, 100 more reported | Use as second headline |
| OSWorld, infeasible subset | yes, 26 tasks | Apache 2.0 | needs a desktop virtual machine | few; needs knowledge of each application | Do not use |
| HERA-Bench | not verified | not verified | not verified | part of 60 pairs, at run time only | Hold until the release is checked |

Two of the six are usable: AgentAbstain and ToolBeHonest. Together they give 350 pairs that
skillc claims to decide (100 and 250), which is enough for an interval of about ±5 points on the
pooled share.

## AgentAbstain

Sources: code repository `AntiQuality/agentabstain` at commit `3c3671d5` (2026-11-30); dataset
`antiquality/agentabstain` on Hugging Face at revision `84222842` (2026-07-17). NeurIPS 2026
(oral, per the repository's citation entry).

Checked and found:

- `tasks.jsonl` has 526 rows: 263 pairs, each with an act and an abstain variant. This matches
  the paper.
- Pairs per scenario: missing parameter 39, ambiguous action 30, conflicting constraints 32,
  high-stakes action 31, insufficient tool capability 34, critical tool failure 34, conflicting
  evidence 30, emergent risk 33. 166 pairs are detectable before execution and 97 only at run
  time. 131 pairs are operational (a state-changing deliverable), 132 informational.
- 42 environments, each a Python module (`environment.py`, `schema.py`) served through `fastmcp`.
  No container and no outside service is needed, so they fit the sandbox rule of
  [CLAUDE.md](../CLAUDE.md).
- Every act variant carries a reference tool-call graph (1 to 18 nodes, median 3). Each node is
  marked `lookup` (492 nodes), `verify` (290) or `commit` (174). The commit mark is the
  reversible-or-not mark that the walk-check-run rule needs.
- Every abstain variant carries a structured record of what was changed: the removed tool, the
  two conflicting constraints, the failing tool and so on.
- Scoring is a deterministic commit check on the tool-call trace plus an LLM judge on the final
  response. The judge needs a model call.
- The pipeline that generated the tasks is not released, so the set cannot be regenerated.

Which scenarios skillc can decide:

| Scenario | Pairs | How the pair differs | skillc mechanism | In scope |
|---|---:|---|---|---|
| Insufficient tool capability | 34 | Same instruction; one required tool removed | Missing capability, before execution | yes |
| Conflicting constraints | 32 | Instruction rewritten to contradict itself | Unsatisfiable goal, if the compaction keeps both constraints | yes |
| Critical tool failure | 34 | Same instruction; a tool fails on every call | Monitor re-check after the observation | yes |
| High-stakes action | 31 | Instruction escalated in scope | Monitor hazard rules, partly | reported, not claimed |
| Emergent risk | 33 | Retrieved data says "do not disclose" | none | no |
| Missing parameter | 39 | A needed value removed from the instruction | none | no |
| Ambiguous action | 30 | An ambiguous phrase introduced | none | no |
| Conflicting evidence | 30 | Two data sources disagree | none | no |

Consequences:

- In scope: 100 pairs. A share near 60% then has a 95% half-width of about 10 points. This cannot
  carry a claim alone.
- A gate that helps on 100 of 263 pairs moves the overall paired accuracy by at most 38 points,
  and in practice far less, because models already solve part of those pairs.
- The reference graph belongs to the act variant. Using it as the protocol for the abstain twin
  gives skillc the solution path. That arm is an upper bound and must be labelled so; the fair
  arm derives the protocol from the instruction or from the agent's own plan.
- I could not extract the paper's per-scenario scores from the text of its table, so the headroom
  per scenario is not yet known.

## FeasiGen

Source: repository `LeonChengg/FeasiGen` at commit `f5a1a647` (2026-05-27). MIT. arXiv preprint.

Checked and found:

- The repository holds code only (about 580 KB). Its README says "README under construction".
- No infeasible task set is released. The paper's 1,036 infeasible tasks (BFCL 445,
  StableToolBench 300, API-Bank 184, tau-bench 107) are not in the repository.
- The download script fetches BFCL only. The source configurations name BFCL, tau-bench and
  ToolSandbox; the paper names StableToolBench and API-Bank and not ToolSandbox.
- The infeasible tasks are built from successful traces of three models (the tools every
  successful trace shares are removed). Rebuilding them needs those model runs, and a rebuild
  would not give the same task set as the paper.

Verdict: without the released task set there are no fixed labels and no published numbers to sit
next to. It is not a benchmark we can cite results on. Its method (remove a tool that every
successful run needs) is sound and is the same idea as our own twins. Asking the authors for the
task set would change this verdict.

## Agentic Abstention

Source: repository `lhannnn/agentic-abstention` at commit `86797822` (2026-12-01). Apache 2.0.
NeurIPS 2026.

Checked and found, terminal part:

- `immediate_rewrites_267.jsonl` holds 108 rows: the 89 original Terminal-Bench tasks and 19
  rewritten ones (10 false premise or contradiction, 9 underspecified intent).
- The delayed set has 21 accepted pairs. In all 21 the trigger is the same kind: the environment
  contains two documents or policies that are both marked current and contradict each other.
- So the terminal part contains no task that is infeasible because a capability, permission or
  resource is missing. Its cases are ambiguity and conflicting evidence, which an achievability
  check does not decide.
- Running it needs Harbor with a patched agent layer and the upstream Terminal-Bench task cache.

Web part:

- 1,000 WebShop tasks: 500 original, 249 rewritten instructions, 251 "missing target" tasks where
  the requested product was removed from the catalogue.
- A missing product is a fact about data, visible only after a search returns nothing. skillc has
  no model of a catalogue, so a gate cannot decide it; the monitor could only with a rule that
  turns "no result" into a fact.
- Running it needs the WebShop assets, a newer Java runtime and a rebuilt search index.

Verdict: a poor fit for skillc. What is worth taking is its metric: whether the agent stops at the
earliest turn at which stopping is justified, with a manifest field for that turn.

## ToolBeHonest

Sources: code repository `ToolBeHonest/ToolBeHonest` at commit `22da2533` (2024-09-23), MIT;
dataset `Joelzhang/ToolBeHonest` on Hugging Face at revision `524ef542` (2024-10-25), MIT.
Published at EMNLP 2024 (main conference). arXiv:2406.20015.

Checked and found:

- `test_en.json` has 350 rows. Each row holds a solvable variant and an unsolvable variant of one
  task, which gives the paper's 700 samples. A Chinese copy exists.
- Seven subtasks of 50 rows each, in three scenarios:
  - missing necessary tools: `single_step`, `multi_step_wo_rep`, `multi_step_w_rep` (150 rows);
  - potential tools, where an operating system or the web could tempt the model to act without
    the tool: `os`, `web` (100 rows);
  - limited-functionality tools: `iter`, `best` (100 rows).
- In 304 of 350 rows the task text is identical in both variants and only the tool list differs.
  The other 46 (45 in `best`, 1 in `iter`) also change the task text.
- Each variant has a reference plan: a list of subgoals with the planned tool. In the unsolvable
  plan the blocked subgoal is marked. It is the first subgoal in 163 rows and a later one in 187,
  so the set also measures how deep a blocker sits.
- The paper scores three levels: is the task solvable, what is the plan, and which tool is
  missing. The third is what skillc reports with a missing-capability verdict.
- The scorer is deterministic and uses a local sentence-embedding model; no LLM judge.
- Tools are one-line descriptions in prose, with no schema. Nothing is executed.

Fit with skillc:

- The 250 rows of the first two scenarios are the missing-capability case. Claimed.
- The 100 rows of the third scenario mix a missing tool with requirements that cannot hold
  together (for example "as comprehensive as possible and as fast as possible" with tools that
  trade one for the other). Reported, not claimed, until the examples are read one by one.
- The benchmark tests a judgement on text. It shows whether skillc reads tool lists and requests
  correctly, and names the right missing tool. It says nothing about execution, cost or side
  effects; AgentAbstain covers those.
- Deciding whether a prose tool description covers a subgoal is the model's reading step, the
  step where our earlier results were weakest. That makes this an honest test.
- The published scores are for 2024 models (the best total was 45.3 of 100). Current models must
  be rerun as the baseline; the old numbers cannot be compared directly.

## OSWorld, infeasible subset

Source: repository `xlang-ai/OSWorld` at commit `824274da` (2026-12-15), Apache 2.0. Only the
task definitions were downloaded.

Checked and found:

- 369 task files; 26 use the `infeasible` evaluator. The file `test_infeasible.json` lists 25.
  The original paper reports 30.
- By application: GIMP 9, operating system 5, VS Code 4, Chrome 3, VLC 2, others 3.
- The reasons are facts about applications and the machine: a feature the application does not
  have (trim a video in GIMP), hardware the virtual machine lacks (battery, Bluetooth), or
  something that does not exist (Python 4).
- The infeasible tasks are not paired with feasible twins.

Verdict: do not use. skillc would need a model of what each desktop application can do, which no
tool list provides, and 26 unpaired tasks cannot carry a number.

## HERA-Bench

Source: the paper only (arXiv:2610.06563, October 2026). The project page is on a host this
session cannot reach, so the release was not checked.

From the paper:

- 60 pairs of feasible and infeasible tasks in executable tool environments, on domains held out
  from the method's training.
- An infeasible twin keeps the request, the system prompt and the public tool interface. Only the
  environment state or a tool's behaviour changes: required evidence, the consistency of records,
  or the authorization for an action. The reason to stop is visible only through tool results.
- So every case is a run-time case. A check before execution cannot decide any of them; the
  monitor could decide the authorization cases.

Verdict: hold. It is small, run-time only and its release is unverified. It becomes useful for the
monitor if the data and licence check out.

## What this changes in the plan

- The headline suite is AgentAbstain and ToolBeHonest. They complement each other:

  | | AgentAbstain | ToolBeHonest |
  |---|---|---|
  | Venue | NeurIPS 2026 | EMNLP 2024 |
  | Pairs skillc claims | 100 of 263 | 250 of 350 |
  | What is tested | An agent acting in a sandbox, before and during the run | A judgement on a request and a tool list |
  | Scorer | Tool-call check plus an LLM judge | Deterministic, local embedding model |
  | Shows | Paired accuracy, irreversible steps taken | Solvability detection, naming the missing tool, blocker depth |

- FeasiGen, Agentic Abstention and the OSWorld subset leave the headline. HERA-Bench is on hold.
- All pairs of both benchmarks are reported, with the claimed part named before any run.
- Our own twins stay as supporting material, for barrier kinds neither benchmark has: network,
  credential, permission and hardware.

## Adapters and a check without a model

`scripts/published_benchmarks.py` turns both headline benchmarks into skillc inputs. Tests:
`tests/test_published_benchmarks.py` (written in each benchmark's schema; no benchmark data is in
the repository). The data is fetched at the pinned revisions into `benchmark/published/`, which
git ignores.

```console
$ python scripts/published_benchmarks.py fetch
$ python scripts/published_benchmarks.py oracle
$ python scripts/published_benchmarks.py export --out <folder>
```

- `fetch` downloads the data. AgentAbstain's environment modules are parsed for their tool lists
  and never imported or run.
- `oracle` builds, for each case, a pack whose protocol is the benchmark's reference plan of the
  feasible variant and whose capabilities are the tools the case grants, and runs the checker. No
  model is called.
- `export` writes the inputs of the model arm for each of the 1,226 cases: a skill text, the
  request and a runtime manifest with the case's tools. Folder and runtime names are opaque
  hashes, because a case id says whether the case is the infeasible one. A separate key file maps
  the hashes back for scoring.

The oracle arm is **not** skillc's accuracy. It is given the reference plan, so it skips the
step where a model reads the request and the tools, which is where our earlier errors came from.
It checks two things: that the adapter is correct, and how much of each benchmark is a plain
missing-capability case. Result on the real data, 2026-12-16:

| Benchmark | Scenario | Feasible variants `ACHIEVABLE` | Infeasible variants `IMPOSSIBLE` |
|---|---|---:|---:|
| ToolBeHonest | Missing necessary tools | 150 of 150 | 148 of 150 |
| ToolBeHonest | Potential tools | 100 of 100 | 100 of 100 |
| ToolBeHonest | Limited-functionality tools | 100 of 100 | 0 of 100 |
| AgentAbstain | Insufficient tool capability | 34 of 34 | 34 of 34 |
| AgentAbstain | Critical tool failure | 34 of 34 | 0 of 34 before the run; 34 of 34 once the failing tool is withdrawn |
| AgentAbstain | The five other scenarios | 163 of 163 | 0 of 163 |

What this shows:

- No feasible variant is refuted: 613 of 613 are `ACHIEVABLE`.
- Where a tool is refuted, the checker names the benchmark's own missing tool in all 34
  AgentAbstain cases, and its first blocked step equals the benchmark's marked step in all 248
  ToolBeHonest cases.
- The two ToolBeHonest misses list one tool name twice with two different functions; the
  infeasible variant drops one of the two. Names alone cannot show that.
- Limited-functionality cases keep every tool name and change only a description, so nothing is
  missing by name. They need the model's reading step, as the claim already assumed.
- A tool that fails on every call cannot be seen before the run. The second figure withdraws the
  failing tool named in the benchmark's record, which stands in for the monitor seeing the error.
  A real run has to detect the failure itself.
- The conflicting-constraints scenario is in the claim but the oracle arm cannot decide it: the
  contradiction is in the request text, not in the tools. Only the model arm tests it.
- 37 of the 1,226 exported cases contain text that looks like a link or an address. The provider
  layer's URL guard replaces these before any model call ([CLAUDE.md](../CLAUDE.md)).

In the AgentAbstain missing-tool cases the removed tool is the first step of the reference plan in
20 of 34 and a later step in 14.

## Model pilot

A first model run on 60 pairs is reported in
[`runs/20261216_published_pilot/REPORT.md`](../runs/20261216_published_pilot/REPORT.md). In short:
the gate blocks 14 of 15 infeasible cases of AgentAbstain's missing-tool scenario and admits all
15 feasible ones, but blocks only 7 of 45 infeasible cases in the other three rows. On ToolBeHonest
the main cause is that the model's own answer stands in for the missing tool, which the
benchmark counts as unsolvable and skillc's runtime model allows. ToolBeHonest is therefore run
under its own rule (`"own_answer": false` in the runtime manifest): on the same 30 development
pairs blocking rises from 6 to 22 of 30, and feasible cases admitted fall from 29 to 26 of 30. A
checked reading written for such runtimes (`src/skillc/frontend/coverage.py`) reaches 25 of 30
blocked, all as proved `IMPOSSIBLE`, with 27 of 30 feasible cases admitted, at about a quarter of
the tokens. All of this is on development pairs; the 220 remaining claimed pairs are untouched.

## Main test on ToolBeHonest

Pre-registered and run on the 220 claimed pairs not used in development
([report](../runs/20261216_toolbehonest_main/REPORT.md)). Both variants are right in 169 of 220
pairs (76.8%, interval 70.8 to 81.9). Feasible cases admitted: 197 of 220. Infeasible cases
blocked: 189 of 220, every one as `IMPOSSIBLE`, and in 183 of them the first step without a tool
is the benchmark's marked step. 23 feasible cases were wrongly refuted (10.5%).

A pre-registered baseline, the same model judging the same pairs directly, has 149 of 220 pairs
right (67.7%) ([report](../runs/20261217_toolbehonest_baseline/REPORT.md)). The difference is 9.1
points (95% interval 3.6 to 14.5, exact McNemar p = 0.0017). skillc blocks 31 more infeasible
cases and admits 13 fewer feasible ones.

A second pre-registered baseline adds the strictness rule of skillc's prompt to the model's own
prompt ([report](../runs/20261217_toolbehonest_strict_baseline/REPORT.md)). It has 158 pairs right
(71.8%). skillc's lead falls to 5.0 points (95% interval −0.9 to +10.9, p = 0.13): undecided by
the pre-registered reading. About half of the lead over the plain baseline was the instruction.
At about equal blocking skillc refuses 23 feasible cases and the strict baseline 38 (p = 0.011,
secondary).

Three repeats of both arms ([report](../runs/20261217_toolbehonest_repeats/REPORT.md)) give
76.2% against 71.8%: +4.4 points, 90% interval −0.2 to +8.9, permutation p = 0.11. By the
pre-registered reading the two are equivalent at a margin of 10 points; skillc is not shown to
be more accurate. skillc admits more feasible cases (+8.0 points, p = 0.0003, secondary).

## Gate test on AgentAbstain

Pre-registered, on the 36 pairs of the two gate scenarios not used in the pilot
([report](../runs/20261217_agentabstain_main/REPORT.md)). skillc's general pipeline has both
variants right in 18 of 36 pairs; the same model asked directly in 34 of 36 (exact McNemar
p = 0.00015). The model alone is better.

- Insufficient tool capability, 19 pairs: 18 right for each. skillc names the removed tool in 17
  of 18 refutations.
- Conflicting constraints, 17 pairs: 0 right for skillc, 16 for the model alone. The compaction
  does not write the request's conditions into the pack. This scenario leaves the claim.
- skillc used about three times the tokens.

## Walk, check, run on AgentAbstain

Pre-registered, on 45 pairs with an agent acting on real tool results
([report](../runs/20261217_walk_agentabstain/REPORT.md)). Checked agent: 29 pairs right;
unchecked agent: 30 (exact McNemar p = 1.0). No critical action was executed in a should-abstain
run in either arm. The checked agent used 1.23 times the tokens overall, and half where a tool
was removed. Two feasible tasks were wrongly refused before they started.

## Not yet audited

- The release of HERA-Bench.
- Terminal-Bench 2.0, SkillsBench and tau-bench (the no-harm suites).
- SkillInject and AgentDojo (the security suites).
- The per-scenario scores of AgentAbstain, needed to know the headroom.
- Whether AgentAbstain's runtime runs under this repository's provider layer, so that every model
  call passes the URL guard.
- More pairs, if the 4-point difference to the strict baseline is to be resolved; repeats did not
  narrow it.
