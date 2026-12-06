# skillc: the skill achievability compiler

**skillc decides, before an agent runs, whether its goal can be reached with the tools, permissions
and data it actually has. While the agent runs, it can also stop actions that leave the approved plan.**

![SkillC static validation and runtime verification](docs/images/skillc-live-walkthrough-20261103.gif)

Full recording: [mp4](docs/images/skillc-live-walkthrough-20261103.mp4) ·
more [videos and diagrams](docs/README.md#media)

## Contents

1. [Purpose](#purpose)
2. [Install](#install)
3. [Run it](#run-it)
4. [Applications](#applications)
5. [Results and limits](#results-and-limits)
6. [Documentation](#documentation)

## Purpose

Agents find out too late that a task cannot be done: they spend tokens, retry, believe they
succeeded, or take an action they should not. skillc moves that discovery to before the run and
puts a gate outside the model during it.

![skillc overview: static validation before execution, runtime verification during it](docs/images/skillc-overview-20261103.png)

- **Before the run.** skillc reads a `SKILL.md`, an agent file or a prompt, binds it to a runtime
  and answers `ACHIEVABLE`, `IMPOSSIBLE` (with the reason and the missing tool) or `UNKNOWN`.
- **During the run.** The runtime monitor checks every tool call against the approved plan and
  refuses the ones that leave it.
- **No model in the checker.** The decision comes from a z3-based checker, so the same input always
  gives the same verdict. `IMPOSSIBLE` is a proof relative to what was declared; `ACHIEVABLE` means
  nothing blocks the goal, not that the run will succeed.

More: [overview](docs/OVERVIEW.md) · [what each verdict means](docs/VERDICT_COVERAGE.md)

## Install

Python 3.10 or later, from the repository root:

```bash
pip install -e .
```

Optional extras: `".[twin]"` for graphs, `".[agent-framework]"` for Microsoft Agent Framework,
`".[mcp]"` for Microsoft Scout, `".[dev]"` for tests.

## Run it

Check one skill against a runtime. This command calls no model and needs no API key.

`--profile` names the runtime **the agent would run in**, that is, which tools it has there. It does
not choose a model or a vendor. Built-in profiles: `copilot-cli` (the default), `vscode-copilot`,
`claude-code`, `claude-ai` and `none`; `skillc profiles` lists them, and a JSON file describes your own.

The same skill, checked for two runtimes. It needs the tool `show_widget`, which the claude.ai app
has and GitHub Copilot CLI does not:

```console
$ skillc check examples/runtime-skills/quiz-widget/SKILL.md --profile claude-ai
quiz-widget: ACHIEVABLE
$ skillc check examples/runtime-skills/quiz-widget/SKILL.md
quiz-widget: IMPOSSIBLE [MISSING_CAPABILITY]
  missing: show_widget (line 3)
```

**A model is optional and separate from the profile.** For a skill written in free prose, `--llm`
lets a model read the text first; the checker still decides. Any supported provider serves any
profile: `--llm-provider azure-openai` (a deployment in Azure AI Foundry), `anthropic` (the default)
or `claude-code`. The [Check and monitor](demo/skillc-check-and-monitor/README.md) demo can also use
a GitHub Copilot CLI subscription as its model.

| Command | What it does |
|---|---|
| `skillc check SKILL.md` | Verdict for one skill, agent file or prompt |
| `skillc scan DIR` | The same for every skill in a folder, for CI |
| `skillc check SKILL.md --llm --runtime R --request FILE` | Verdict for a skill with a user request. `--compaction joint` (default) reads both in one model call; `--compaction staged` reads the skill once and each request against it ([comparison](runs/20261205_compaction_modes_v2/REPORT.md)) |
| `skillc reach SKILL.md` | What the skill can achieve in this folder, and the fix for what is blocked |
| `skillc env probe` | Read the tools, approvals and MCP servers an agent has here |
| `skillc twin check GRAPH --workflow FILE` | Which workflow evidence a graph holds and which is missing |
| `skillc monitor init` | Install the runtime monitor as Copilot hooks (`--claude` for Claude Code) |

Exit codes for CI: `0` achievable, `1` impossible, `3` unknown, `2` error.
All commands and options: [overview](docs/OVERVIEW.md#tools) · [reference](docs/REFERENCE.md)

## Applications

Five demo apps run in the browser, offline, with no model call. Start with the first one.

| App | What it shows | Run |
|---|---|---|
| [skillc here](demo/skillc-here/README.md) | What a skill can do in this folder, side by side in Copilot CLI, VS Code Copilot, Claude Code and claude.ai | `python demo/skillc-here/app.py` |
| [Check and monitor](demo/skillc-check-and-monitor/README.md) | A skill becoming a verdict, then the monitor refusing a planted instruction | `python demo/skillc-check-and-monitor/app.py` |
| [With skillc. Without skillc.](demo/skillc-a365-demo/README.md) | An Agent 365 agent replaying a published incident, with and without the monitor | `python demo/skillc-a365-demo/app.py` |
| [Execution Atlas](demo/skillc-architecture-app/README.md) | One skill moving through the compiler, stage by stage | `python demo/skillc-architecture-app/app.py` |
| [Real skills, end to end](demo/real-skill-cases/README.md) | A recording of five public skills compiled and decided | play the [`.mp4`](demo/real-skill-cases/skillc-real-skills-demo.mp4) |

The recording at the top shows Execution Atlas and With skillc. Without skillc.;
[all demos](demo/README.md) has the click-through for each app.

skillc also runs inside these hosts:

| Host | How | Guide |
|---|---|---|
| GitHub Copilot CLI and cloud agent, Claude Code | Hooks: a refused call does not run | [Runtime monitor](docs/RUNTIME_MONITOR.md) |
| Microsoft Agent 365 and Foundry hosted agents | Agent Framework middleware with approvals | [Agent 365 security](docs/AGENT365_SECURITY.md) · [Hosted agents](docs/HOSTED_AGENT.md) |
| Microsoft Scout | MCP tools (the agent must cooperate) | [Scout](docs/SCOUT_PARITY.md) |
| Your workspace, Azure subscription or tenant graph | `reach`, `env`, `twin` | [Environment](docs/ENVIRONMENT.md) · [Twin](docs/TWIN.md) |

## Results and limits

- On seven local workflows, skillc found every blocked request before execution with no model
  tokens ([report](docs/LOCAL_ENVIRONMENT_BENCHMARK.md)).
- On 42 public skills, all are `ACHIEVABLE` in their home runtime and 6 are `IMPOSSIBLE` in Claude
  Code, each naming the missing tool ([report](docs/REAL_SKILLS_REPORT.md)).
- On a blind set of natural-language skills it found 44% of the blocked ones, with 9% false
  refutations. In the best cost measurement, the gate spent more tokens than it saved
  ([token economics](docs/TOKEN_ECONOMICS.md)).
- skillc judges what was declared, and free-form text gets `UNKNOWN`, which never counts as
  permission. The refutation theorem is proved in Coq ([`proof/`](proof/SkillAchievability.v));
  the Python implementation is not.

All figures with their scope: [overview](docs/OVERVIEW.md#benchmark-performance-and-cost) ·
[benchmark report](docs/BENCHMARK_REPORT.md)

## Documentation

[**Documentation index**](docs/README.md): every document, grouped, each with its own contents list.

- **Understand:** [Overview](docs/OVERVIEW.md) · [Reference](docs/REFERENCE.md) ·
  [Knowledge graph](docs/KNOWLEDGE_GRAPH.md) ([interactive](docs/KNOWLEDGE_GRAPH.html)) ·
  [Controlled English](docs/CONTROLLED_ENGLISH.md)
- **Use:** [Environment and `reach`](docs/ENVIRONMENT.md) · [Runtime monitor](docs/RUNTIME_MONITOR.md) ·
  [Graphs and `twin`](docs/TWIN.md) · [Demos](demo/README.md)
- **Evidence:** [Benchmark report](docs/BENCHMARK_REPORT.md) ·
  [Compaction reliability](docs/COMPACTION_RELIABILITY.md) ·
  [Interaction benchmark](docs/INTERACTION_BENCHMARK_REPORT.md) ·
  [Token economics](docs/TOKEN_ECONOMICS.md)
- **Project:** [Context and terms](CONTEXT.md) · [Citation](CITATION.cff) · [MIT License](LICENSE)
