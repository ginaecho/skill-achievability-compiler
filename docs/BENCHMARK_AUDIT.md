# Audit of published benchmarks for skillc (phase 0)

[Documentation index](README.md)

Phase 0 of [PAIRED_BENCHMARK_PLAN.md](PAIRED_BENCHMARK_PLAN.md). Done on 2026-12-16 by reading
each benchmark's repository and data. Nothing was executed and no model was called. Three
benchmarks are audited here; the others in the plan are not yet audited.

## Contents

- [Result](#result)
- [AgentAbstain](#agentabstain)
- [FeasiGen](#feasigen)
- [Agentic Abstention](#agentic-abstention)
- [What this changes in the plan](#what-this-changes-in-the-plan)
- [Not yet audited](#not-yet-audited)

## Result

| Benchmark | Data released | Licence | Runs offline | Cases skillc can decide | Verdict |
|---|---|---|---|---|---|
| AgentAbstain | yes, 263 pairs | code MIT, data CC BY 4.0 | yes, pure Python sandboxes | 100 pairs (3 of 8 scenarios) | Use as headline |
| FeasiGen | no, code only | MIT | not applicable | all, in principle | Do not use as a benchmark; reuse the method |
| Agentic Abstention | partly | Apache 2.0 | terminal part needs Harbor and Terminal-Bench; web part needs WebShop assets and a search index | none in the terminal part; 251 web tasks of doubtful fit | Do not use as headline; reuse its timeliness metric |

One of the three is usable as planned. The headline suite is therefore smaller than the plan
assumed, and more candidates must be audited before the list is fixed.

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

## What this changes in the plan

- AgentAbstain stays as the headline, with the 100 in-scope pairs named before any run and all
  263 reported.
- FeasiGen and Agentic Abstention leave the headline suite.
- The headline needs at least one more published benchmark whose infeasible cases come from
  missing tools, permissions or resources. Candidates named in the papers read so far:
  - ToolBeHonest, a hand-annotated set of unsolvable tool-use tasks (cited by FeasiGen);
  - HERA-Bench, matched feasible and infeasible tasks in executable tool environments (cited by
    Agentic Abstention as later work);
  - the infeasible subset of OSWorld.
- Our own twins, built with the tool-removal method on public feasible benchmarks, become more
  important than the plan assumed, because published sets of this kind are few and small.

## Not yet audited

- The three candidates above.
- Terminal-Bench 2.0, SkillsBench and tau-bench (the no-harm suites).
- SkillInject and AgentDojo (the security suites).
- The per-scenario scores of AgentAbstain, needed to know the headroom.
- Whether AgentAbstain's runtime runs under this repository's provider layer, so that every model
  call passes the URL guard.
