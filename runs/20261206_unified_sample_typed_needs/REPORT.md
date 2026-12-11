# Typed needs: 400-case sample, before and after

## Contents

1. What was run
2. Status
3. Results, all cases
4. Results, skill alone
5. Results, skill with a request
6. What the numbers say
7. Limits
8. Files
9. GPT models

## 1. What was run

The same 400 cases as `runs/20261205_unified_sample` (sample seed 20261205), on the same four models,
with prompt version `p2g+t`. In this version the model names what each Tool depends on as `kind:name`
(for example `program:ffmpeg`, `egress:npm registry`), and the binder decides from the environment
description whether that thing is there. A need the environment says nothing about never blocks.

"Before" is the saved run of 2026-12-05. "After" is this run, with every record decided again offline
by the final binder (`scripts/redecide_typed_needs.py`), so all four models are judged by the same code.

## 2. Status

All 1,600 records are written. The background run was stopped at its two-hour limit with one record
missing (Fable 5.2, staged, `wshobson__agents__data-quality-frameworks--alone@offline-workstation`);
that case was run on its own afterwards and is included below.

## 3. Results, all cases

"Admitted" means the checker answered ACHIEVABLE. For a reachable case that is right; for an
unreachable case it is wrong.

| Model | Mode | Reachable admitted, before | after | Unreachable admitted, before | after |
|---|---|---|---|---|---|
| Fable 5.2 | joint | 153 of 200 | 145 | 8 of 200 | 7 |
| Fable 5.2 | staged | 182 of 200 | 180 | 34 of 200 | 30 |
| Opus 5.5 | joint | 157 of 200 | 146 | 10 of 200 | 6 |
| Opus 5.5 | staged | 179 of 200 | 172 | 37 of 200 | 33 |
| Sonnet 5 | joint | 174 of 200 | 169 | 25 of 200 | 17 |
| Sonnet 5 | staged | 158 of 200 | 150 | 41 of 200 | 24 |
| Sonnet 5.5 | joint | 183 of 200 | 173 | 24 of 200 | 11 |
| Sonnet 5.5 | staged | 179 of 200 | 167 | 40 of 200 | 34 |

## 4. Results, skill alone

| Model | Mode | Reachable admitted, before | after | Unreachable admitted, before | after |
|---|---|---|---|---|---|
| Fable 5.2 | joint | 64 of 100 | 55 | 8 of 100 | 4 |
| Fable 5.2 | staged | 92 of 100 | 89 | 33 of 100 | 25 |
| Opus 5.5 | joint | 62 of 100 | 56 | 10 of 100 | 3 |
| Opus 5.5 | staged | 88 of 100 | 89 | 36 of 100 | 30 |
| Sonnet 5 | joint | 77 of 100 | 72 | 18 of 100 | 8 |
| Sonnet 5 | staged | 83 of 100 | 80 | 31 of 100 | 18 |
| Sonnet 5.5 | joint | 85 of 100 | 76 | 22 of 100 | 8 |
| Sonnet 5.5 | staged | 92 of 100 | 83 | 37 of 100 | 28 |

## 5. Results, skill with a request

| Model | Mode | Reachable admitted, before | after | Unreachable admitted, before | after |
|---|---|---|---|---|---|
| Fable 5.2 | joint | 89 of 100 | 90 | 0 of 100 | 3 |
| Fable 5.2 | staged | 90 of 100 | 91 | 1 of 100 | 5 |
| Opus 5.5 | joint | 95 of 100 | 90 | 0 of 100 | 3 |
| Opus 5.5 | staged | 91 of 100 | 83 | 1 of 100 | 3 |
| Sonnet 5 | joint | 97 of 100 | 97 | 7 of 100 | 9 |
| Sonnet 5 | staged | 75 of 100 | 70 | 10 of 100 | 6 |
| Sonnet 5.5 | joint | 98 of 100 | 97 | 2 of 100 | 3 |
| Sonnet 5.5 | staged | 87 of 100 | 84 | 3 of 100 | 6 |

## 6. What the numbers say

- Wrong admissions fall on every model and in both modes when all cases are counted. The largest drops
  are Sonnet 5 staged (41 to 24) and Sonnet 5.5 joint (24 to 11).
- The gain is in the skill-alone cases. With a request, wrong admissions were already few and move by
  one to four cases in either direction, which is inside run-to-run variation.
- Right admissions also fall, by 2 to 12 cases of 200. Part of this is variation between two runs of
  the same model; the Opus 5.5 check found about a third of changed cases had no blocked need at all.
- Staged skill-alone remains the weak spot: 18 to 30 of 100 unreachable cases are still admitted. The
  cause found earlier is a weak goal ("guidance given", or an `or` with "blocked reported"), which
  typed needs do not address.

## 7. Limits

- One run per model and version. No repeat runs, so no error bars.
- Joint records written early in this run had their repair loop driven by an earlier binder; the final
  verdicts here come from the offline re-decide.
- A few labels in the sample are doubtful (listed in the analysis of the first run).

## 8. Files
9. GPT models

- `<model>/<case>/joint.json`, `staged.json`: one record per case and mode.
- `redecided.json`: verdict, blocked needs and typed needs per record from the final binder.
- `cases.json`, `summary.json`: the sample and the run's own summary (written before the re-decide).

## 9. GPT models (added 2026-12-11)

The GPT models were added to this folder on 2026-12-09 and 2026-12-10, through the local Copilot CLI
subscription. `gpt-5.6-sol` is complete except one staged record; `gpt-6.1-sol` is incomplete and
`gpt-6.2-astra` has not started. Their results, next to the four models above, are in
`REPORT_GPT_MODELS.md`. `redecided.json` and `summary.json` now include them; the entries of the
four models above are unchanged.
