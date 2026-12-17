# skillc documentation

Every document in this folder, grouped by what you want to do. Each document opens with a link
back to this page and its own contents list. For a first look, read the
[project README](../README.md).

## Contents

- [Start here](#start-here)
- [Use skillc](#use-skillc)
- [Microsoft hosts and hosted agents](#microsoft-hosts-and-hosted-agents)
- [Compaction: from prose to a pack](#compaction-from-prose-to-a-pack)
- [Benchmarks and evidence](#benchmarks-and-evidence)
- [Media](#media)
- [Other folders](#other-folders)
- [Conventions](#conventions)

## Start here

| Document | What it covers |
|---|---|
| [OVERVIEW.md](OVERVIEW.md) | Purpose, when to use it and when not, every tool, and the measured results with their limits |
| [REFERENCE.md](REFERENCE.md) | The full guide: every integration, the checker's judgments and all results |
| [KNOWLEDGE_GRAPH.md](KNOWLEDGE_GRAPH.md) · [interactive HTML](KNOWLEDGE_GRAPH.html) | How text becomes a pack, a verdict and a guarded action, with the code behind each step |
| [VERDICT_COVERAGE.md](VERDICT_COVERAGE.md) | What `ACHIEVABLE`, `IMPOSSIBLE` and `UNKNOWN` mean, and what the protocol result adds |
| [CONTROLLED_ENGLISH.md](CONTROLLED_ENGLISH.md) | The small formal language (CE) a pack can be written in |

## Use skillc

| Document | What it covers |
|---|---|
| [ENVIRONMENT.md](ENVIRONMENT.md) | `skillc reach` and `skillc env`: what a skill can achieve with your tools, permissions and policies |
| [RUNTIME_MONITOR.md](RUNTIME_MONITOR.md) | The monitor that checks every action while the agent runs |
| [INTERACTION_CASES.md](INTERACTION_CASES.md) | Real incidents and workflows the runtime monitor is tested on |
| [TWIN.md](TWIN.md) | `skillc twin`: what a verifier can establish from a building graph |
| [REQUIREMENT_EVALUATION.md](REQUIREMENT_EVALUATION.md) | Deciding a document's requirements from a runtime manifest, with no model |
| [IMPOSSIBLE_AGENT_COORDINATION.md](IMPOSSIBLE_AGENT_COORDINATION.md) | A worked example: every tool is granted, yet the agents cannot coordinate |

## Microsoft hosts and hosted agents

| Document | What it covers |
|---|---|
| [AGENT365_SECURITY.md](AGENT365_SECURITY.md) | An offline finance workflow: static validation and runtime verification |
| [AGENT365_CASE_REPORT.md](AGENT365_CASE_REPORT.md) | Ten source-backed Agent 365 cases and what they changed in skillc |
| [SCOUT_PARITY.md](SCOUT_PARITY.md) | skillc as MCP tools in Microsoft Scout, compared with the Agent 365 adapter |
| [HOSTED_AGENT.md](HOSTED_AGENT.md) | Hosted agents: the difficulties and a proposal |
| [HOSTED_AGENT_IMPLEMENTATION_PLAN.md](HOSTED_AGENT_IMPLEMENTATION_PLAN.md) | The work plan for skillc inside a Foundry hosted agent |
| [HOSTED_AGENT_WATCHER.md](HOSTED_AGENT_WATCHER.md) | Self-probe at start, re-probe on a timer, gate on the merge |
| [HOSTED_AGENT_EVALUATION.md](HOSTED_AGENT_EVALUATION.md) | The evaluation plan for hosted multi-agent deployments |
| [HOSTED_AGENT_COMPARISON.md](HOSTED_AGENT_COMPARISON.md) | The same hosted agent with and without skillc |
| [HOSTS_E2E.md](HOSTS_E2E.md) | Host results recomputed on model-written packs instead of authored ones |
| [HANDOVER_HOSTED_DEMO.md](HANDOVER_HOSTED_DEMO.md) | Handover note for the hosted question demo |

## Compaction: from prose to a pack

| Document | What it covers |
|---|---|
| [COMPACTION_PROMPT.md](COMPACTION_PROMPT.md) | How a model turns a natural-language skill into a pack, and why the checker stays sound |
| [P2G_RUNTIME_BINDING.md](P2G_RUNTIME_BINDING.md) | P2g: runtime-bound CE compaction with a guarded repair |
| [P2G_GROUNDED_TEST.md](P2G_GROUNDED_TEST.md) | An attempted improvement of P2g (negative result) |
| [COMPACTION_TIERING.md](COMPACTION_TIERING.md) | Deterministic reader first, model only when needed |
| [COMPACTION_RELIABILITY.md](COMPACTION_RELIABILITY.md) | How reliable compaction is, against baselines |
| [CE_INPUT_PLAN.md](CE_INPUT_PLAN.md) · [CE_INPUT_RESULTS.md](CE_INPUT_RESULTS.md) | The Controlled-English input experiment: plan and results |
| [DECISION_MODEL.md](DECISION_MODEL.md) | Decision-1 on the compaction layer |
| [I2L_BENCHMARK.md](I2L_BENCHMARK.md) | Benchmarking compaction from intent to logical block |
| [LIBRARY_TEST.md](LIBRARY_TEST.md) | Testing a tool-policy library with P2g |
| [DIVERSITY_TEST.md](DIVERSITY_TEST.md) | The diversity test and the policy index |
| [SEMANTIC_VALIDATION.md](SEMANTIC_VALIDATION.md) | Semantic validation on real skills (recorded with an earlier version) |

## Benchmarks and evidence

| Document | What it covers |
|---|---|
| [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md) | What skillc was tested on and how well it did, in plain English |
| [LOCAL_ENVIRONMENT_BENCHMARK.md](LOCAL_ENVIRONMENT_BENCHMARK.md) | skillc against a plain and a guided LLM agent on seven local workflows |
| [REAL_SKILLS_REPORT.md](REAL_SKILLS_REPORT.md) | 42 public skills checked under each runtime profile |
| [REAL2_BENCHMARK.md](REAL2_BENCHMARK.md) | 300 new skills, blind execution, three repeats |
| [TOKEN_ECONOMICS.md](TOKEN_ECONOMICS.md) | What the check costs in tokens and what it saves |
| [INTERACTION_BENCHMARK_PLAN.md](INTERACTION_BENCHMARK_PLAN.md) · [INTERACTION_BENCHMARK_REPORT.md](INTERACTION_BENCHMARK_REPORT.md) | Interaction awareness of the runtime monitor: plan and report |
| [BOUNDARY_INTERACTION_PLAN.md](BOUNDARY_INTERACTION_PLAN.md) · [BOUNDARY_INTERACTION_RESULTS.md](BOUNDARY_INTERACTION_RESULTS.md) | The boundary and interaction benchmark: plan and results |
| [PAIRED_BENCHMARK_PLAN.md](PAIRED_BENCHMARK_PLAN.md) | Plan for evaluating skillc on published benchmarks with infeasible tasks, with the walk-check-run arm (draft, not yet run) |
| [WALK_CHECK_RUN.md](WALK_CHECK_RUN.md) | Checking a task one step at a time while it runs: the loop, its rules, the safe-stop property and its status |
| [PUBLISHED_BENCHMARKS_SUMMARY.md](PUBLISHED_BENCHMARKS_SUMMARY.md) | Results on two published benchmarks against the model alone, and what they support for the paper |
| [BENCHMARK_AUDIT.md](BENCHMARK_AUDIT.md) | Audit of published benchmarks for that plan: what each releases, its licence, and which cases skillc can decide |
| [REVIEW_RESPONSE.md](REVIEW_RESPONSE.md) | What was built, measured and changed after review |

## Media

| File | What it is |
|---|---|
| [images/skillc-live-walkthrough-20261103.gif](images/skillc-live-walkthrough-20261103.gif) · [mp4](images/skillc-live-walkthrough-20261103.mp4) | Recording of static validation and runtime verification in the two browser apps |
| [images/skillc-overview-20261103.png](images/skillc-overview-20261103.png) | One-picture overview of both halves of skillc |
| [images/skillc-architecture.svg](images/skillc-architecture.svg) · [skillc-method.svg](images/skillc-method.svg) · [skillc-verification-components.svg](images/skillc-verification-components.svg) | Architecture and method diagrams |
| [images/skillc-theorem-proof-animated.svg](images/skillc-theorem-proof-animated.svg) | Animated sketch of the refutation proof |
| [videos/skillc-prove-first.mp4](videos/skillc-prove-first.mp4) | Prove first, then run |
| [videos/skillc-meeting-proof.mp4](videos/skillc-meeting-proof.mp4) · [skillc-meeting-terminal.mp4](videos/skillc-meeting-terminal.mp4) | The meeting-mailbox example, as an animation and in a terminal |
| [videos/agents-game.mp4](videos/agents-game.mp4) | Agents that cannot coordinate |
| [videos/agent-runtime-cost_save.mp4](videos/agent-runtime-cost_save.mp4) · [skillc-impact_v2.mp4](videos/skillc-impact_v2.mp4) | Runtime cost and impact animations |

## Other folders

| Folder | What it holds |
|---|---|
| [archive/](archive/README.md) | Earlier research notes and dated assessments, superseded by the documents above |
| [note/](note/TOKENMASTERX_INVESTIGATION.md) | An investigation note on skillc and TokenMasterX |
| [pitch/](pitch/CORRECTION.md) | Pitch material, with a correction note for its token-saving claims |

## Conventions

- Every document starts with its title, a link to this index, a short introduction and a
  `Contents` list.
- A plan and its results are separate files (`*_PLAN.md`, `*_RESULTS.md` or `*_REPORT.md`); the
  plan is written before the run.
- Experiment data (`runs/`, `benchmark/`) cited by some documents is kept on the branch
  `gc/data_train_test`, not on `main`.
- File names are stable: code, tests and scripts refer to them, so documents are not moved or
  renamed.
