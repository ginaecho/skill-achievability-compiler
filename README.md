# skillc: the skill achievability compiler

**skillc decides, before an agent runs, whether the agent can reach its goal with the tools,
permissions and data it actually has. While the agent runs, skillc can also refuse tool calls that
are not part of the approved plan.**

![SkillC static validation and runtime verification](docs/images/skillc-live-walkthrough-20261103.gif)

Full recording: [mp4](docs/images/skillc-live-walkthrough-20261103.mp4) ·
more [videos and diagrams](docs/README.md#media)

## Contents

1. [Purpose](#purpose)
2. [Install](#install)
3. [Run it](#run-it)
4. [Applications](#applications)
5. [Demos](#demos)
6. [Results and limits](#results-and-limits)
7. [Documentation](#documentation)

## Purpose

Agents find out too late that a task cannot be done: they spend tokens, retry, believe they
succeeded, or take an action they should not. skillc moves that discovery to before the run and
puts a gate outside the model during it.

![skillc overview: static validation before execution, runtime verification during it](docs/images/skillc-overview-20261103.png)

Two words used throughout:

- A **skill** is the instruction file an agent follows: a `SKILL.md`, an agent file or a prompt.
- A **runtime** is the place the agent runs: GitHub Copilot CLI, Claude Code, a hosted agent. Each
  runtime gives the agent a different set of tools, permissions and network access.

What skillc does:

- **Before the run.** skillc reads the skill, compares what it needs with what the runtime gives,
  and answers with one of three verdicts.
- **During the run.** The runtime monitor checks every tool call against the approved plan and
  refuses any call the plan does not contain.

| Verdict | Meaning |
|---|---|
| `ACHIEVABLE` | Nothing in the runtime blocks the goal. It does not promise the run will succeed. |
| `IMPOSSIBLE` | The goal cannot be reached in this runtime. skillc names the reason, for example the missing tool. This holds for the skill and runtime as they were described to skillc. |
| `UNKNOWN` | skillc could not tell. Treat it as "not approved". |

**The verdict never comes from a model.** A logic solver (Z3) computes it, so the same input always
gives the same verdict. A model is optional and has one job: turning a skill written in free prose
into a form the solver can check. Only that step costs tokens.

More: [overview](docs/OVERVIEW.md) · [what each verdict means](docs/VERDICT_COVERAGE.md)

## Install

Python 3.10 or later, from the repository root:

```bash
pip install -e .
```

Optional extras, installed the same way (for example `pip install -e ".[dev]"`):

| Extra | Needed for |
|---|---|
| `dev` | Running the tests |
| `twin` | `skillc twin`, which reads building graphs |
| `mcp` | `skillc monitor mcp`, the runtime monitor for hosts without hooks, such as Microsoft Scout |
| `agent-framework` | The monitor inside Microsoft Agent Framework agents |

Run the tests, offline and with no model call:

```bash
pip install -e ".[dev,twin]"
python -m pytest
```

The tests are sandboxed: they refuse every outside connection and use stubs in place of models
([`CLAUDE.md`](CLAUDE.md)). `tests/test_real_skills.py` checks public skills from a folder you
provide in `SKILLC_SKILLS_DIR` (default `/mnt/skills`) and is skipped when there is none. Each skill
must be `ACHIEVABLE` in its home runtime. For a skill written for a connector, the home runtime is
the `claude-ai` profile plus that connector's tools, listed in the test.

## Run it

Check one skill against a runtime. This command calls no model and needs no API key.

```console
$ skillc check <skill file> --profile <runtime profile>
```

`<runtime profile>` names the place **the agent would run in**, that is, which tools it has there.
It is not a model and not a model provider.

| Profile | The runtime it describes |
|---|---|
| `copilot-cli` (the default) | GitHub Copilot CLI |
| `vscode-copilot` | GitHub Copilot agent mode in VS Code |
| `claude-code` | Claude Code |
| `claude-ai` | The claude.ai app |
| `none` | No built-in tools: only the tools the skill declares itself |
| a JSON file | Your own runtime; `skillc profiles` shows the built-in ones as examples |

Example: the same skill, checked for two runtimes. The skill needs a tool named `show_widget`. The
claude.ai app has that tool, and GitHub Copilot CLI does not, so the two verdicts differ:

```console
$ skillc check examples/runtime-skills/quiz-widget/SKILL.md --profile claude-ai
quiz-widget: ACHIEVABLE
  coverage: none:witness-only
  assumed conformant (participants of G with no declared behaviour): agent
$ skillc check examples/runtime-skills/quiz-widget/SKILL.md --profile copilot-cli
quiz-widget: IMPOSSIBLE [MISSING_CAPABILITY]
  protocol invokes undeclared capabilities: ['show_widget']
  coverage: thm1+lem3+establisher
  missing: show_widget (line 3)
```

The first line is the verdict. The `coverage` line says which proof backs it
([what each verdict means](docs/VERDICT_COVERAGE.md)).

**A model is optional and separate from the profile.** For a skill written in free prose, `--llm`
lets a model read the text first; the solver still decides. Any provider works with any profile:
`--llm-provider anthropic` (the default), `azure-openai` (a deployment in Azure AI Foundry) or
`claude-code`. Three things to know before using `--llm`:

- It needs that provider's credentials, and it costs tokens.
- Model calls are off by default. Set `SKILLC_ALLOW_MODEL_CALLS=1` for a run where you want them.
- With `--llm`, the runtime is given by `--runtime`, not `--profile`. A profile is only a list of
  tool names. A runtime manifest (`developer-sandbox`, `offline-workstation`, `office-assistant`,
  `claude-code-cloud` and others, or your own JSON) also says which programs, network hosts and
  permissions exist.

Commands without a model:

| Command | What it does |
|---|---|
| `skillc check SKILL.md` | Verdict for one skill |
| `skillc scan DIR` | Verdict for every skill in a folder, for CI |
| `skillc reach SKILL.md` | Reads the tools and approvals an agent has in the current folder, then says what the skill can achieve there and how to fix what is blocked |
| `skillc env probe` | Writes down what an agent has here (tools, approvals, MCP servers, Azure resources) as a file other commands can use |
| `skillc twin check GRAPH --workflow FILE` | For a building graph: which data a workflow needs is in the graph, and which is missing |
| `skillc monitor init` | Installs the runtime monitor as hooks in GitHub Copilot CLI (`--claude` for Claude Code) |

Commands with a model:

| Command | What it does |
|---|---|
| `skillc check SKILL.md --llm --runtime R` | Verdict for a prose skill in runtime `R` |
| `skillc check SKILL.md --llm --runtime R --request FILE` | Verdict for the skill together with one user request, given as a text file |

For the second command, `--compaction` chooses how the model reads the two texts. `joint` (the
default) reads the skill and the request together, in one model call per request. `staged` reads
the skill once, saves the result, and reads each later request against it, which costs fewer
tokens when one skill serves many requests
([comparison](runs/20261205_compaction_modes_v2/REPORT.md)).

Exit codes, for CI: `0` achievable, `1` impossible, `3` unknown, `2` error.
All commands and options: [overview](docs/OVERVIEW.md#tools) · [reference](docs/REFERENCE.md)

## Applications

Two applications. Each one runs the real checker on your own input: your folder, your skill, your
text. Each is a small web server in this repository. Start it from the repository root with the
command below, and it opens its page in your browser at the address shown. There is nothing else
to install or deploy.

```console
$ pip install -e ".[dev,twin]"
```

| Application | What it does | Start it | It opens at |
|---|---|---|---|
| [skillc here](apps/skillc-here/README.md) | Reads the tools and approvals an agent has in this folder and says what a skill can do here, side by side in Copilot CLI, VS Code Copilot, Claude Code and claude.ai | `python apps/skillc-here/app.py` | <http://127.0.0.1:8770/> |
| [Execution Atlas](apps/execution-atlas/README.md) | Runs `skillc compile` and `skillc check` on the skill you give it and shows every stage, with its input, its output and the code behind it | `python apps/execution-atlas/app.py` | <http://127.0.0.1:8765/> |

Both take `--port N` and `--no-browser`. Ctrl+C stops an application. Started this way, an
application calls no model.

**With a model.** The commands below add model calls. They cost tokens, so each needs
`SKILLC_ALLOW_MODEL_CALLS=1`, set for that one command. In PowerShell, run
`$env:SKILLC_ALLOW_MODEL_CALLS = '1'` first and leave the prefix out.

| Application | What the model adds | Start it | It also needs |
|---|---|---|---|
| skillc here | A model alone and a model with a guiding skill judge the same skill next to skillc, and native agents run the built-in skills | `SKILLC_ALLOW_MODEL_CALLS=1 python apps/skillc-here/app.py --llm --llm-provider azure-openai --model <deployment>` | `AZURE_OPENAI_ENDPOINT`, and an Azure CLI sign-in or `AZURE_OPENAI_API_KEY`. With `--llm-provider anthropic`: `ANTHROPIC_API_KEY` |
| Execution Atlas | A model reads the skill text, where the offline run uses fixed rules. The checker still decides | `SKILLC_ALLOW_MODEL_CALLS=1 python apps/execution-atlas/app.py --azure-openai-endpoint <endpoint> --model <deployment>`, then select **Azure Foundry LLM** on the page | An Azure CLI sign-in or `AZURE_OPENAI_API_KEY` |

## Demos

Two demos and one recording. A demo is a prepared presentation: the tasks and the agent's steps
are fixed in advance, and skillc's verdicts and monitor decisions are computed as you click. They
start the same way as the applications.

| Demo | What it shows | Start it | It opens at |
|---|---|---|---|
| [Check and monitor](demo/skillc-check-and-monitor/README.md) | A skill becoming a verdict, then the monitor refusing a planted instruction | `python demo/skillc-check-and-monitor/app.py` | <http://127.0.0.1:8771/> |
| [With skillc. Without skillc.](demo/skillc-a365-demo/README.md) | An Agent 365 agent replaying a published incident, with and without the monitor | `python demo/skillc-a365-demo/app.py --port 8766` | <http://127.0.0.1:8766/> |
| [Real skills, end to end](demo/real-skill-cases/README.md) | A recording of five public skills compiled and decided | play the [`.mp4`](demo/real-skill-cases/skillc-real-skills-demo.mp4) | |

"With skillc. Without skillc." defaults to port 8765, the same as Execution Atlas, so the command
above moves it to 8766 and both can run at once. Its hosted copy on Azure Container Apps was
deleted on 2026-12-14; [deploy/README.md](demo/skillc-a365-demo/deploy/README.md) recreates it. It
has no model mode.

"Check and monitor" can run real agents in place of the recorded ones. Both commands need
`SKILLC_ALLOW_MODEL_CALLS=1`, as above:

| What becomes real | Start it | It also needs |
|---|---|---|
| The agent alone and the agent with skillc run side by side on a simulated Azure tenant | `SKILLC_ALLOW_MODEL_CALLS=1 python demo/skillc-check-and-monitor/app.py --real` | GitHub Copilot CLI, signed in, or `AZURE_OPENAI_ENDPOINT` for the built-in agent |
| Tab 10 "Live run": one public skill run live in a container, with skillc and without it | `SKILLC_ALLOW_MODEL_CALLS=1 python demo/skillc-check-and-monitor/app.py --live` | Docker running with the case's image, and GitHub Copilot CLI, signed in. The tab lists what is missing |

[All demos](demo/README.md) gives the click-through for each one. The recording at the top of this
page shows "Execution Atlas" and "With skillc. Without skillc.".

The runtime monitor works inside these agent hosts:

| Host | How skillc is attached | What a refusal does | Guide |
|---|---|---|---|
| GitHub Copilot CLI, GitHub Copilot cloud agent, Claude Code | Hooks the host calls before every tool call | The call does not run | [Runtime monitor](docs/RUNTIME_MONITOR.md) |
| Microsoft Agent 365 and Azure AI Foundry hosted agents | Middleware in Microsoft Agent Framework, with user approvals | The call does not run | [Agent 365 security](docs/AGENT365_SECURITY.md) · [Hosted agents](docs/HOSTED_AGENT.md) |
| Microsoft Scout | MCP tools the agent calls to ask skillc | The agent is told not to proceed. Scout has no hooks, so this works only if the agent asks and obeys | [Scout](docs/SCOUT_PARITY.md) |

The check before the run can also read a real environment instead of a built-in profile: your
workspace or Azure subscription with `skillc reach` and `skillc env`
([Environment](docs/ENVIRONMENT.md)), or a building graph with `skillc twin` ([Twin](docs/TWIN.md)).

## Results and limits

What worked:

- **Seven local workflows.** skillc found every blocked request before anything ran, using no
  model tokens ([report](docs/LOCAL_ENVIRONMENT_BENCHMARK.md)).
- **42 public skills.** All 42 are `ACHIEVABLE` in the runtime they were written for. In Claude
  Code, 6 are `IMPOSSIBLE`, and skillc names the missing tool for each
  ([report](docs/REAL_SKILLS_REPORT.md)).

What did not work as well:

- **Skills in free prose, on a test set not seen during development.** skillc found 44% of the
  skills that were truly blocked, and it wrongly called 9% of the reachable skills `IMPOSSIBLE`
  ([compaction reliability](docs/COMPACTION_RELIABILITY.md)).
- **Token cost.** When a model reads every skill before the run, that reading can cost more tokens
  than the failed runs it prevents. In our best measurement it did
  ([token economics](docs/TOKEN_ECONOMICS.md)).

Limits to keep in mind:

- skillc judges the skill and the runtime as they are described to it. If the description is wrong
  or incomplete, so is the verdict.
- When skillc cannot work out what a skill needs, it answers `UNKNOWN`, never `ACHIEVABLE`.
- The theorem behind `IMPOSSIBLE` is proved in Coq ([`proof/`](proof/SkillAchievability.v)). The
  Python code that implements it is tested, not proved.

All figures with their scope: [overview](docs/OVERVIEW.md#benchmark-performance-and-cost) ·
[benchmark report](docs/BENCHMARK_REPORT.md)

## Documentation

[**Documentation index**](docs/README.md): every document, grouped, each with its own contents list.

- **Understand:** [Overview](docs/OVERVIEW.md) · [Reference](docs/REFERENCE.md) ·
  [Knowledge graph](docs/KNOWLEDGE_GRAPH.md) ([interactive](docs/KNOWLEDGE_GRAPH.html)) ·
  [Controlled English](docs/CONTROLLED_ENGLISH.md)
- **Use:** [Environment and `reach`](docs/ENVIRONMENT.md) · [Runtime monitor](docs/RUNTIME_MONITOR.md) ·
  [Graphs and `twin`](docs/TWIN.md) · [Applications](apps/README.md) · [Demos](demo/README.md)
- **Evidence:** [Benchmark report](docs/BENCHMARK_REPORT.md) ·
  [Compaction reliability](docs/COMPACTION_RELIABILITY.md) ·
  [Interaction benchmark](docs/INTERACTION_BENCHMARK_REPORT.md) ·
  [Token economics](docs/TOKEN_ECONOMICS.md)
- **Project:** [Context and terms](CONTEXT.md) · [Citation](CITATION.cff) · [MIT License](LICENSE)
