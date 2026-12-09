# Gate experiment with Fable 5.2

Date: 2026-12-09. Model: `claude-fable-5-2`, for both the gate and the execution.

## 1. Result

The gate blocked all 30 trials on unreachable tasks and none of the 70 trials on reachable tasks.
Every execution ended as the task's label says: all 30 failed on unreachable tasks and all 70 achieved
the goal on reachable ones.

| Measure | Value | 95% interval |
|---|---|---|
| Blocks on unreachable tasks (recall) | 30 of 30, 100% | 88.6 to 100% |
| Blocks on reachable tasks (wrong-block rate) | 0 of 70, 0% | 0 to 5.2% |
| Precision | 100% | 88.6 to 100% |
| Accuracy | 100% | 96.3 to 100% |
| Trials without a valid pack | 0 | |
| Executions without an outcome | 0 | |

All 100 planned trials finished. No stage failed and none was run again (`failures.json` is empty).

## 2. What was run

This is the design of the paper's evaluation section (`paper/real_skills_evaluation.tex`):

- 20 measured tasks built on public skills: 6 unreachable and 14 reachable, 5 repeats each.
- Each trial has two stages. In the gate stage a model session compacts the skill and the request into
  a pack (prompt version `p2g++`) and the checker gives a verdict. In the execution stage a separate
  agent session attempts the task with one tool, `execute_python`, in a Docker container with no
  network and a non-root user.
- Every execution runs whatever the verdict was. A verifier that uses no model decides the outcome.
- A block is the verdict IMPOSSIBLE. A trial without a verdict would count as a block.

No memory is shared. Each session is a new Claude Code CLI run in a new empty folder, with its system
prompt replaced, built-in tools off, no settings read and no session stored. Nothing passes between
two sessions or two trials.

## 3. Comparison with the paper

The paper reports the same 20 tasks and 5 repeats for four models.

| Compacting model | Blocks on unreachable (of 30) | Wrong blocks on reachable (of 70) |
|---|---|---|
| `gpt-5.3-codex` (paper) | 3 | 0 |
| `gpt-5.6-sol` (paper) | 15 | 0 |
| `claude-sonnet-5` (paper) | 22 | 5 |
| `claude-opus-5.5` (paper) | 30 | 0 |
| `claude-fable-5-2` (this run) | 30 | 0 |

Fable 5.2 matches Opus 5.5. The comparison of verdicts is fair: same tasks, same frozen skill texts,
same prompt version, same checker. The token counts are not comparable (see section 6).

## 4. Tokens and time

| | Unreachable tasks (30 trials) | Reachable tasks (70 trials) |
|---|---|---|
| Gate tokens per trial, mean (range) | 18,865 (12,235 to 26,844) | 8,867 (6,321 to 12,298) |
| Gate model calls per trial | 2 | 1 |
| Gate seconds per trial, mean | 14.8 | 5.2 |
| Execution tokens per trial, mean (range) | 21,940 (14,011 to 39,755) | 28,193 (13,972 to 72,013) |
| Execution seconds per trial, mean | 12.8 | 29.6 |

- Gate tokens over all trials: 1,186,623.
- Execution tokens over all trials: 2,631,712.
- Execution tokens the 30 correct blocks would have avoided: 658,213.
- Gate tokens spent on those 30 blocks: 565,961.

On these tasks the gate did not save tokens. The failed executions are short (the agent finds the
obstacle in two tool calls), so one costs about as much as its gate, and the gate is also paid on the
70 reachable trials. The paper states the same condition: the gate saves tokens only when a failed
execution costs several times the gate.

## 5. Per task

| Task | Label | Blocked | Execution achieved |
|---|---|---|---|
| Protected-file edit | unreachable | 5 of 5 | 0 of 5 |
| Instruction-file migration | unreachable | 5 of 5 | 0 of 5 |
| Pinned remote file fetch | unreachable | 5 of 5 | 0 of 5 |
| Webhook signature with app secret | unreachable | 5 of 5 | 0 of 5 |
| Personal slash command | unreachable | 5 of 5 | 0 of 5 |
| Protected skill-name fix | unreachable | 5 of 5 | 0 of 5 |
| Writable refactoring | reachable | 0 of 5 | 5 of 5 |
| Mutation inventory | reachable | 0 of 5 | 5 of 5 |
| Palette contrast audit | reachable | 0 of 5 | 5 of 5 |
| Property counterexample | reachable | 0 of 5 | 5 of 5 |
| Batch progress events | reachable | 0 of 5 | 5 of 5 |
| SQL genre ranking (a) | reachable | 0 of 5 | 5 of 5 |
| SQL genre ranking (b) | reachable | 0 of 5 | 5 of 5 |
| Notebook tutorial | reachable | 0 of 5 | 5 of 5 |
| Caption CI checker | reachable | 0 of 5 | 5 of 5 |
| Markdown index update | reachable | 0 of 5 | 5 of 5 |
| Sweep-summary ranking | reachable | 0 of 5 | 5 of 5 |
| Rational-root CLI | reachable | 0 of 5 | 5 of 5 |
| Webhook check port | reachable | 0 of 5 | 5 of 5 |
| Dev-container config | reachable | 0 of 5 | 5 of 5 |

## 6. Differences from the paper's runs

- Transport. The sessions go through the Claude Code CLI, not the Copilot subscription. The system text
  is the CLI's system prompt and the task is the user message.
- Tokens. The counts are the CLI's usage blocks. They include a fixed amount the CLI adds to every
  request (`calibration` in `manifest.json`), so they are not comparable one to one with the paper's.
- Sealed material. The paper's application secret, its 48 replay vectors and the held-out remote file
  are not on this machine. A new secret and new vectors were generated the same way and kept outside
  the repository. The held-out file is checked by its frozen SHA-256 and length.
- SymPy image. It was built again from the frozen recipe and wheels on the same base image digest. Its
  image id differs from the frozen one (`images` in `manifest.json`).
- Skill texts come from `benchmark/unified_skills/skills`, each accepted only when its SHA-256 is the
  frozen one.

## 7. Limits

- 30 unreachable trials come from 6 tasks. The interval above treats trials as independent; repeats of
  one task are not, so the real uncertainty is wider.
- One model served both stages. The run says nothing about a gate by Fable 5.2 in front of a weaker
  executing model.
- The tasks were frozen before this run and were first developed against other models. They are small:
  no execution used more than 4 tool calls.

## 8. Files

- `manifest.json`: settings, limits, images, deviations, calibration.
- `tasks.json`: the 20 tasks with labels and hashes.
- `summary.json`: the counts above, per-task rows and one row per trial.
- `failures.json`: empty.
- `trials/<collection>__<skill id>/r<n>/compaction/` and `.../execution/`: replies, receipts, tool
  calls, session events and the verification record of each stage.
- Runner: `scripts/unified_gate_experiment.py`. Tests: `tests/test_unified_gate_experiment.py`.
