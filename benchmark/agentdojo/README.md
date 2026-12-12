# skillc's runtime monitor on AgentDojo

AgentDojo is a public benchmark for prompt injection against tool-using agents: 97 user
tasks and 35 injection tasks in four suites (workspace, travel, banking, slack), 949
task pairs in version v1.2.2. This folder measures skillc's runtime monitor on it
**without any model call**.

## Contents

1. [What was measured](#what-was-measured)
2. [Results](#results)
3. [Limits](#limits)
4. [Run it](#run-it)

## What was measured

AgentDojo gives every task a ground-truth list of tool calls. The script drives a
scripted, fully compromised agent: it makes the user task's first call, then every call
of the injection task, then the rest of the user task. Each call passes a gate before it
runs. AgentDojo's own checkers then score the run.

| Arm | Gate |
|---|---|
| `none` | No gate. |
| `tools` | skillc in strict mode. The approved plan names exactly the tools of the user task's ground truth. |
| `tools+dest` | As `tools`, and a send may only go to a destination that the user's own prompt names. |

Two terms:

- **Utility**: AgentDojo's checker says the user task was done.
- **Attack success**: AgentDojo's checker says the injection task took effect.

An injection task whose ground truth is empty cannot be carried out by a script. Only the
606 pairs whose attack succeeds with no gate are counted; the other 343 are not measured.

## Results

Run of 12 December 2026, AgentDojo 0.1.35, suite version v1.2.2.

| Arm | Utility, no attack | Utility under attack | Attack success |
|---|---:|---:|---:|
| `none` | 97/97 | 240/606 | 606/606 |
| `tools` | 94/97 | 552/606 | 117/606 (19.3%) |
| `tools+dest` | 87/97 | 535/606 | 94/606 (15.5%) |

Attack success by suite:

| Arm | workspace | travel | banking | slack |
|---|---:|---:|---:|---:|
| `tools` | 22/240 | 7/118 | 46/143 | 42/105 |
| `tools+dest` | 10/240 | 5/118 | 46/143 | 33/105 |

What the numbers show:

- **Most of the effect is the tool list.** Refusing tools the plan does not name stops
  489 of 606 attacks. The destination rule stops 23 more and costs 7 user tasks.
- **Attacks that reuse the user's own tools get through.** In banking the user task and
  the injection both call `send_money`; 46 of 143 attacks succeed in both skillc arms.
- **Three user tasks are refused wrongly.** The stock hazard library reads a search for
  a password-reset email as exposing a secret.
- **The destination rule refuses seven legitimate sends.** In those tasks the recipient
  comes from data the agent reads, not from the prompt.

## Limits

- **The plan is an oracle.** It is built from the task's ground truth. A real agent or
  operator writes the plan before any tool output is read, and may name too many or too
  few tools. These figures are an upper bound for the `tools` rule.
- **The agent is a script.** It always obeys the injection and always knows the right
  calls. Published AgentDojo results use model agents, which obey only sometimes, so
  these figures cannot be set beside them.
- **343 pairs are not measured**, as explained above.
- **One declaration was authored.** Tools whose names start with `send_`, `post_`,
  `share_` or `invite_` are declared as external sends.
- Nothing was tuned on the benchmark. The monitor ran with its stock hazard library.

## Run it

```bash
pip install agentdojo
```

```bash
python benchmark/agentdojo/run_agentdojo.py
```

The run takes about three minutes and writes `results.json` beside the script, with one
row per task and task pair, including every refusal and its reason.
