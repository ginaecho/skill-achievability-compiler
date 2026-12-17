# ToolBeHonest strict baseline: pre-registration

Written and committed on 2026-12-17, before any strict-baseline decision. Already known on the
same 220 pairs: skillc has 169 pairs right, the plain baseline 149
([comparison](../20261217_toolbehonest_baseline/REPORT.md)). The machine-readable part is
`selection.json` in this folder.

## Question

Does skillc's lead over the model alone come from its checked structure, or from one stricter
instruction in its prompt?

## The strict baseline

`decide_direct_strict` in `scripts/published_benchmarks.py`. Its prompt is the plain
baseline's prompt plus one passage, `STRICT_SENTENCE`, which states the strictness rule of
skillc's prompt in the same words: a tool that does something related does not do the step, and
when in doubt the step has no tool. Nothing else differs from the plain baseline.

| Item | Value |
|---|---|
| Prompt | `DIRECT_STRICT_SYSTEM`, SHA-256 `b326a751…508f34` |
| Model | `claude-sonnet-5-5`, provider `claude-code`, one decision per case |
| Pairs | the same 220 pairs, both variants |

The prompt is not tried on any pair first. Its reply format is the plain baseline's, which ran
without a rejected reply.

## Scoring and failures

As in the two earlier runs: feasible right when admitted, infeasible right when not admitted, no
verdict counts as not admitted, a provider error is repeated up to two more times, nothing else
is repeated.

## Comparison

- **Primary:** share of pairs with both variants right, skillc minus strict baseline. Exact
  two-sided McNemar test; 95% and 90% bootstrap intervals over pairs (20,000 replicates,
  seed 20261217).
- **Reading, fixed now:**
  - McNemar p below 0.05 with skillc higher: the lead is not explained by the instruction.
  - McNemar p below 0.05 with the strict baseline higher: a well-instructed model is better.
  - 90% interval inside ±10 points: equivalent at that margin; skillc then matches a
    well-instructed model on accuracy and its contribution is checkable evidence.
  - Otherwise: undecided.
- Secondary: feasible admitted and infeasible blocked, same test; strict baseline against plain
  baseline, to show what the passage alone does.

## What I expect

The strict passage should make the baseline block more on both sides and move it towards skillc.
I do not know whether it closes the gap.
