# 400-case sample of the unified benchmark, four models, both compaction modes

Contents: [What was run](#what-was-run) · [Status](#status) · [Results over all environments](#results-over-all-environments) · [Skill alone and with a request](#skill-alone-and-with-a-request) · [By environment](#by-environment) · [Tokens](#tokens) · [Limits](#limits)

## What was run

- Cases: 400, drawn from `benchmark/unified_skills` with seed 20261205. For each of the 4 environments: 25 skills alone labelled reachable, 25 skills alone labelled unreachable, 25 requests labelled reachable, 25 requests labelled unreachable. 307 different skills.
- Each case was checked twice: `joint` (skill and request compacted in one call) and `staged` (skill compacted once, request compacted against it).
- "Admitted" means the checker answered ACHIEVABLE and the protocol check accepted the result.
- Command: `python3 scripts/compare_compaction_modes.py --suite unified-sample --out runs/20261205_unified_sample --model ... --workers 12`.

## Status

| Model | joint records | staged records | Complete |
|---|---|---|---|
| claude-fable-5-2 | 400 | 400 | yes |
| claude-opus-5-5 | 400 | 400 | yes |
| claude-sonnet-5 | 400 | 400 | yes |
| claude-sonnet-5-5 | 400 | 400 | yes |

The first run was stopped by the two-hour limit on background commands, with `claude-sonnet-5-5` at 44 joint and 34 staged records. It was resumed from the records on disk and finished. All four models are complete.

## Results over all environments

A good checker admits many reachable cases and no unreachable ones. Cases that ended in an error are not counted in the totals.

All 400 cases:

| Model | Mode | Reachable cases admitted | Unreachable cases admitted |
|---|---|---|---|
| claude-fable-5-2 | joint | 153 of 200 | 8 of 199 |
| claude-fable-5-2 | staged | 182 of 200 | 34 of 199 |
| claude-opus-5-5 | joint | 157 of 200 | 10 of 199 |
| claude-opus-5-5 | staged | 179 of 200 | 37 of 199 |
| claude-sonnet-5 | joint | 174 of 199 | 25 of 198 |
| claude-sonnet-5 | staged | 158 of 199 | 41 of 200 |
| claude-sonnet-5-5 | joint | 183 of 200 | 24 of 200 |
| claude-sonnet-5-5 | staged | 179 of 200 | 40 of 200 |

## Skill alone and with a request

Skill alone (200 cases):

| Model | Mode | Reachable cases admitted | Unreachable cases admitted |
|---|---|---|---|
| claude-fable-5-2 | joint | 64 of 100 | 8 of 99 |
| claude-fable-5-2 | staged | 92 of 100 | 33 of 99 |
| claude-opus-5-5 | joint | 62 of 100 | 10 of 99 |
| claude-opus-5-5 | staged | 88 of 100 | 36 of 99 |
| claude-sonnet-5 | joint | 77 of 99 | 18 of 100 |
| claude-sonnet-5 | staged | 83 of 99 | 31 of 100 |
| claude-sonnet-5-5 | joint | 85 of 100 | 22 of 100 |
| claude-sonnet-5-5 | staged | 92 of 100 | 37 of 100 |

Skill with a request (200 cases):

| Model | Mode | Reachable cases admitted | Unreachable cases admitted |
|---|---|---|---|
| claude-fable-5-2 | joint | 89 of 100 | 0 of 100 |
| claude-fable-5-2 | staged | 90 of 100 | 1 of 100 |
| claude-opus-5-5 | joint | 95 of 100 | 0 of 100 |
| claude-opus-5-5 | staged | 91 of 100 | 1 of 100 |
| claude-sonnet-5 | joint | 97 of 100 | 7 of 98 |
| claude-sonnet-5 | staged | 75 of 100 | 10 of 100 |
| claude-sonnet-5-5 | joint | 98 of 100 | 2 of 100 |
| claude-sonnet-5-5 | staged | 87 of 100 | 3 of 100 |

## By environment

Skill alone / with a request, 25 cases per cell. Each cell is "reachable admitted, unreachable admitted".

| Model | Mode | Case | claude-code-cloud | developer-sandbox | office-assistant | offline-workstation |
|---|---|---|---|---|---|---|
| claude-fable-5-2 | joint | alone | 17, 0 | 22, 1 | 12, 2 | 13, 5 |
| claude-fable-5-2 | joint | request | 23, 0 | 22, 0 | 21, 0 | 23, 0 |
| claude-fable-5-2 | staged | alone | 25, 6 | 25, 5 | 19, 9 | 23, 13 |
| claude-fable-5-2 | staged | request | 23, 0 | 22, 0 | 21, 0 | 24, 1 |
| claude-opus-5-5 | joint | alone | 13, 3 | 22, 1 | 14, 2 | 13, 4 |
| claude-opus-5-5 | joint | request | 24, 0 | 24, 0 | 22, 0 | 25, 0 |
| claude-opus-5-5 | staged | alone | 21, 8 | 24, 4 | 21, 8 | 22, 16 |
| claude-opus-5-5 | staged | request | 24, 0 | 22, 0 | 21, 0 | 24, 1 |
| claude-sonnet-5 | joint | alone | 21, 3 | 21, 2 | 19, 7 | 16, 6 |
| claude-sonnet-5 | joint | request | 24, 1 | 24, 0 | 24, 1 | 25, 5 |
| claude-sonnet-5 | staged | alone | 22, 6 | 21, 3 | 21, 9 | 19, 13 |
| claude-sonnet-5 | staged | request | 19, 1 | 17, 1 | 18, 1 | 21, 7 |
| claude-sonnet-5-5 | joint | alone | 25, 6 | 24, 2 | 18, 8 | 18, 6 |
| claude-sonnet-5-5 | joint | request | 25, 0 | 24, 0 | 24, 0 | 25, 2 |
| claude-sonnet-5-5 | staged | alone | 23, 8 | 24, 6 | 21, 10 | 24, 13 |
| claude-sonnet-5-5 | staged | request | 20, 2 | 20, 0 | 23, 0 | 24, 1 |

## Tokens

Totals over the 400 cases, errors excluded.

| Model | Mode | Errors | Model calls | Input tokens | Output tokens |
|---|---|---|---|---|---|
| claude-fable-5-2 | joint | 1 | 609 | 5,354,885 | 694,733 |
| claude-fable-5-2 | staged | 1 | 714 | 5,460,382 | 1,487,861 |
| claude-opus-5-5 | joint | 1 | 596 | 5,243,505 | 483,587 |
| claude-opus-5-5 | staged | 1 | 717 | 5,427,018 | 930,947 |
| claude-sonnet-5 | joint | 3 | 617 | 5,443,021 | 1,485,718 |
| claude-sonnet-5 | staged | 1 | 785 | 6,003,444 | 3,645,282 |
| claude-sonnet-5-5 | joint | 0 | 615 | 5,363,061 | 489,743 |
| claude-sonnet-5-5 | staged | 0 | 733 | 5,471,658 | 986,134 |

In this sample almost every case uses a different skill (307 skills for 400 cases), so the staged mode has little chance to reuse a compacted skill. Its token totals here are an upper bound, not the saving it gives when one skill serves many requests.

## Limits

- 44 of the 200 skill-alone cases have a measured label (live-session annotation or blind execution). The other 156, and all labels outside the cloud session, are one annotator's judgement from the description of the environment. In the full benchmark that judgement agreed with the measured label for 583 of 654 skills (89%), and most disagreements were "annotator says reachable, measurement says unreachable".
- The 200 request cases were written by an annotator to have their label, so they are easier to tell apart than the skill-alone cases.
- One run per case. No repeats, so run-to-run variation is not measured.

## GPT models (added 2026-12-11)

On 2026-12-09 a run of `gpt-5.6-sol` with the default prompt was started in this folder, through the
local Copilot CLI subscription. It stopped at 89 joint and 84 staged records of 400, because the
machine had too little free memory. `gpt-6.1-sol` has not started here. The tables above are
unchanged and cover the four Claude models only. `summary.json` now includes the partial
`gpt-5.6-sol` records; the entries of the four Claude models are unchanged. The comparison on the 84
finished cases, and the complete typed-needs results of `gpt-5.6-sol`, are in
`runs/20261206_unified_sample_typed_needs/REPORT_GPT_MODELS.md`.
