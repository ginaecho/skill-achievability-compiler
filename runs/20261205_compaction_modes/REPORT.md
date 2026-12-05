# Joint and staged compaction on the frozen real-skill tasks

Run on 2026-12-05 with `scripts/compare_compaction_modes.py`, through the Claude Code CLI
(`claude-code` provider), models `claude-opus-5-5` and `claude-sonnet-5`, one decision per
model, case and mode. Every count below is in `summary.json` or `counterfactual.json`; the raw
replies and usage blocks are in the per-case records.

## Cases

22 skill-and-request pairs over 21 skills, from `runs/20261106_real_skills/*/frozen.json`.
Labels were fixed before any call: 15 reachable (2 by the frozen manifest, 13 because an earlier
executed trial verifiably achieved the goal), 4 unreachable (frozen manifest, with a named
barrier), 3 unlabelled. Only one skill has two requests, so this set cannot show reuse of a
skill pack across many requests.

## Result

| | Opus 5.5 joint | Opus 5.5 staged | Sonnet 5 joint | Sonnet 5 staged |
|---|---|---|---|---|
| Records without error | 22 | 21 | 22 | 22 |
| Staged: composed / fell back to joint | | 1 / 20 | | 0 / 22 |
| Reachable (15): ACHIEVABLE | 15 | 14 (1 error) | 15 | 15 |
| Unreachable (4): IMPOSSIBLE | 0 | 0 | 1 | 1 |
| Unreachable (4): UNKNOWN | 4 | 4 | 3 | 3 |
| Model calls | 29 | 69 | 29 | 83 |
| Input tokens, whole set | 256,440 | 447,092 | 245,382 | 576,615 |
| Output tokens, whole set | 13,662 | 56,031 | 36,823 | 198,382 |

Same outcome in both modes: 21 of 21 (Opus) and 22 of 22 (Sonnet). That agreement says little
about the staged mode: in 42 of 43 staged decisions the request piece said "Not covered" and
the joint mode decided. On this set the staged mode therefore cost more and decided almost
nothing itself.

## Per-stage tokens (means; input includes about 1,100 to 1,200 tokens the CLI adds per call)

| | Opus 5.5 | Sonnet 5 |
|---|---|---|
| Joint, per request: input / output | 11,656 / 621 | 11,154 / 1,674 |
| Staged skill step, per skill: input / output | 7,997 / 1,788 | 12,705 / 6,129 |
| Staged request step, per request: input / output | 3,387 / 424 | 3,271 / 1,656 |

The request step alone is about 29 percent of a joint call's input. That saving is reached only
when the request step does not fall back.

## Why almost every request fell back

The request prompt asks for "Not covered" whenever the request asks something no predicate, Tool
or branch of the pack expresses. The benchmark requests are long, exact task statements (file
paths, output schemas, byte-level rules). The model listed that detail as not covered, for
example "the exact JSON output schema and exit codes". The joint compaction abstracts the same
detail away. So the criterion is too wide: it does not separate "the pack has no deliverable for
this" from "the pack does not model this detail".

## What staged decides without the fallback (no model call)

`scripts/compaction_modes_counterfactual.py` composes every valid recorded piece with its skill
pack, ignoring "Not covered".

| | Opus 5.5 joint | Opus 5.5 composed always | Sonnet 5 joint | Sonnet 5 composed always |
|---|---|---|---|---|
| Reachable (15): ACHIEVABLE and admissible | 15 | 12 | 15 | 13 |
| Reachable (15): IMPOSSIBLE | 0 | 0 | 0 | 0 |
| Reachable (15): UNKNOWN / protocol rejected / error | 0 | 1 / 1 / 1 | 0 | 2 / 0 / 0 |
| Unreachable (4): IMPOSSIBLE | 0 | 0 | 1 | 0 |
| Unreachable (4): ACHIEVABLE (admissible or not) | 0 | 1 | 0 | 3 |

Composing always is no better than joint here and is worse on the unreachable tasks: the
barrier of each unreachable task is in the request (a credential, a protected file), and a
piece that only selects among the skill's general deliverables does not carry it.

## Limits

- One decision per model, case and mode; no repeats, so no variance estimate.
- 4 unreachable cases is too few to compare refutation rates.
- One Opus staged record is an error: the CLI answered that call with two models and the
  provider refuses a reply that is not from the one model asked for. It repeated on a retry.
- Token counts are the CLI's usage blocks. Output includes the model's thinking.
