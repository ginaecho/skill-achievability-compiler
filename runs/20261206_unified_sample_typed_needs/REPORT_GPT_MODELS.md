# GPT models on the 400-case sample: joint and staged compaction

This report adds the GPT models to the two collections that held only Claude models before:
`runs/20261205_unified_sample` (default prompt) and `runs/20261206_unified_sample_typed_needs`
(typed-needs prompt, this folder). It covers both folders.

## Contents

1. What was run
2. Status
3. Typed needs, all 400 cases
4. Typed needs, by kind of case
5. Typed needs, by environment (`gpt-5.6-sol`)
6. Records that ended in an error
7. Incomplete runs, compared on the same cases
8. Calls, tokens and time
9. What the numbers say
10. Limits
11. How to continue
12. Files

## 1. What was run

- **Cases:** the same 400 cases as the Claude runs (`--suite unified-sample`, seed 20261205): 200
  labelled reachable and 200 labelled unreachable, half of each a skill alone and half a skill with
  a request, over four environments.
- **Modes:** `joint` (skill and request compacted in one call) and `staged` (skill compacted once,
  request compacted against it).
- **Models planned:** `gpt-5.6-sol`, `gpt-6.1-sol`, `gpt-6.2-astra`.
- **Transport:** the local GitHub Copilot CLI subscription (client 1.0.123), through the new `copilot`
  provider in `skillc.frontend.providers`. Each call is a new isolated session, with memory disabled
  and all tools denied, so no call shares memory with another. Every request is scrubbed by the URL
  guard. Every receipt names the requested model as the model that served the call. Reasoning effort
  was the client default, `medium`.
- **Dates:** 2026-12-09 and 2026-12-10 (UTC).
- **Commands:**
  `python scripts/compare_compaction_modes.py --suite unified-sample --out runs/20261206_unified_sample_typed_needs --provider copilot --model gpt-5.6-sol --model gpt-6.1-sol --model gpt-6.2-astra --ce-prompt p2g+t --workers 8`
  and the same without `--ce-prompt`, with `--out runs/20261205_unified_sample`.
- **Scoring:** as in the Claude report of this folder. Every typed-needs record was decided again
  offline by the final binder (`scripts/redecide_typed_needs.py`, no model call). For the GPT
  records the offline decision changed no outcome.

## 2. Status

The runs were stopped three times because the machine had too little free memory. They are not
complete. No result caused a stop.

| Collection | Model | joint records | staged records | Complete |
|---|---|---|---|---|
| Typed needs (this folder) | `gpt-5.6-sol` | 400 | 399 | yes, except one staged record |
| Typed needs (this folder) | `gpt-6.1-sol` | 115 | 110 | no |
| Typed needs (this folder) | `gpt-6.2-astra` | 0 | 0 | not started |
| Default prompt (`runs/20261205_unified_sample`) | `gpt-5.6-sol` | 89 | 84 | no |
| Default prompt (`runs/20261205_unified_sample`) | `gpt-6.1-sol` | 0 | 0 | not started |
| Default prompt (`runs/20261205_unified_sample`) | `gpt-6.2-astra` | 0 | 0 | not started |

The missing `gpt-5.6-sol` record is staged,
`getsentry__skills__iterate-pr--alone@developer-sandbox` (labelled unreachable).

## 3. Typed needs, all 400 cases

"Admitted" means the checker answered ACHIEVABLE and the protocol check accepted the result. For a
reachable case that is right. For an unreachable case it is wrong. A record that ended in an error
counts as not admitted.

| Model | Mode | Reachable admitted (of 200) | Unreachable admitted (of 200) | Errors (of 400) |
|---|---|---|---|---|
| Fable 5.2 | joint | 145 | 7 | 1 |
| Fable 5.2 | staged | 180 | 30 | 1 |
| Opus 5.5 | joint | 146 | 6 | 1 |
| Opus 5.5 | staged | 172 | 33 | 1 |
| Sonnet 5.5 | joint | 173 | 11 | 0 |
| Sonnet 5.5 | staged | 167 | 34 | 0 |
| Sonnet 5 | joint | 169 | 17 | 2 |
| Sonnet 5 | staged | 150 | 24 | 8 |
| GPT 5.6 Sol | joint | 161 | 19 | 12 |
| GPT 5.6 Sol | staged | 154 | 43 of 199 | 26 of 399 |

## 4. Typed needs, by kind of case

| Model | Mode | Alone: reachable admitted (of 100) | Alone: unreachable admitted (of 100) | Request: reachable admitted (of 100) | Request: unreachable admitted (of 100) |
|---|---|---|---|---|---|
| Fable 5.2 | joint | 55 | 4 | 90 | 3 |
| Fable 5.2 | staged | 89 | 25 | 91 | 5 |
| Opus 5.5 | joint | 56 | 3 | 90 | 3 |
| Opus 5.5 | staged | 89 | 30 | 83 | 3 |
| Sonnet 5.5 | joint | 76 | 8 | 97 | 3 |
| Sonnet 5.5 | staged | 83 | 28 | 84 | 6 |
| Sonnet 5 | joint | 72 | 8 | 97 | 9 |
| Sonnet 5 | staged | 80 | 18 | 70 | 6 |
| GPT 5.6 Sol | joint | 68 | 13 | 93 | 6 |
| GPT 5.6 Sol | staged | 78 | 33 of 99 | 76 | 10 |

## 5. Typed needs, by environment (`gpt-5.6-sol`)

Each cell is "reachable admitted, unreachable admitted", of 25 cases each.

| Mode | Case | claude-code-cloud | developer-sandbox | office-assistant | offline-workstation |
|---|---|---|---|---|---|
| joint | alone | 15, 2 | 22, 1 | 15, 2 | 16, 8 |
| joint | request | 22, 0 | 23, 1 | 23, 0 | 25, 5 |
| staged | alone | 20, 6 | 23, 8 (of 24) | 19, 7 | 16, 12 |
| staged | request | 20, 0 | 21, 4 | 14, 0 | 21, 6 |

The offline workstation has the most wrong admissions in every row.

## 6. Records that ended in an error

An error here means that the model gave no valid document for the checker, even after the retries.

| Model | Mode | Errors | On reachable cases | On unreachable cases |
|---|---|---|---|---|
| `gpt-5.6-sol` | joint | 12 | 0 | 12 (11 of them skill alone) |
| `gpt-5.6-sol` | staged | 26 | 9 | 17 |
| `gpt-6.1-sol` (incomplete) | joint | 5 of 115 | | |
| `gpt-6.1-sol` (incomplete) | staged | 8 of 110 | | |

- An error counts as not admitted. On an unreachable case this makes the count of wrong admissions
  lower, but the checker gave no verdict there.
- Among the `gpt-5.6-sol` records with a valid document: joint admits 161 of 200 reachable and 19 of
  188 unreachable cases; staged admits 154 of 191 reachable and 43 of 182 unreachable cases.
- One of the five `gpt-6.1-sol` joint errors is a transport error ("Native request transport
  bypassed the envelope"), not a model result. It is kept as recorded.

## 7. Incomplete runs, compared on the same cases

Cases run in a fixed order, close to alphabetical, so the finished part is not a random sample. The tables below
compare all models on exactly the cases that the incomplete model finished in both modes. Use them
as a first indication only.

**`gpt-6.1-sol`, typed needs, 110 cases** (58 reachable, 52 unreachable; 55 skill alone, 55 with a
request):

| Model | Mode | Reachable admitted (of 58) | Unreachable admitted (of 52) | Errors |
|---|---|---|---|---|
| Fable 5.2 | joint | 44 | 1 | 0 |
| Fable 5.2 | staged | 52 | 11 | 0 |
| Opus 5.5 | joint | 47 | 1 | 0 |
| Opus 5.5 | staged | 48 | 11 | 0 |
| Sonnet 5.5 | joint | 50 | 3 | 0 |
| Sonnet 5.5 | staged | 48 | 11 | 0 |
| Sonnet 5 | joint | 51 | 5 | 0 |
| Sonnet 5 | staged | 48 | 8 | 1 |
| GPT 5.6 Sol | joint | 49 | 5 | 1 |
| GPT 5.6 Sol | staged | 52 | 8 | 7 |
| GPT 6.1 Sol | joint | 46 | 3 | 5 |
| GPT 6.1 Sol | staged | 41 | 5 | 8 |

**`gpt-5.6-sol`, default prompt, 84 cases** (47 reachable, 37 unreachable; 46 skill alone, 38 with a
request), from `runs/20261205_unified_sample`:

| Model | Mode | Reachable admitted (of 47) | Unreachable admitted (of 37) | Errors |
|---|---|---|---|---|
| Fable 5.2 | joint | 39 | 1 | 0 |
| Fable 5.2 | staged | 44 | 10 | 0 |
| Opus 5.5 | joint | 39 | 2 | 0 |
| Opus 5.5 | staged | 42 | 12 | 0 |
| Sonnet 5.5 | joint | 44 | 4 | 0 |
| Sonnet 5.5 | staged | 43 | 12 | 0 |
| Sonnet 5 | joint | 43 | 6 | 1 |
| Sonnet 5 | staged | 42 | 12 | 0 |
| GPT 5.6 Sol | joint | 44 | 8 | 0 |
| GPT 5.6 Sol | staged | 44 | 11 | 0 |

## 8. Calls, tokens and time

Totals from the records, typed needs:

| Model | Mode | Records | Model calls | Input tokens | Output tokens |
|---|---|---|---|---|---|
| `gpt-5.6-sol` | joint | 400 | 601 | 3,698,780 | 1,051,826 |
| `gpt-5.6-sol` | staged | 399 | 697 | 3,728,001 | 1,843,526 |
| `gpt-6.1-sol` (incomplete) | joint | 115 | 171 | 1,095,578 | 169,082 |
| `gpt-6.1-sol` (incomplete) | staged | 110 | 186 | 1,044,913 | 290,010 |

- **Receipts:** `copilot_receipts.jsonl` in each folder has one line per call: 1,820 calls in this
  folder and 270 in `runs/20261205_unified_sample`. Four calls in this folder and three in the other
  are the one-call calibration of a model. One of them in each folder is for `gpt-6-astra`, which
  was replaced by `gpt-6.2-astra` before any case ran.
- **Subscription counter:** the calls of this folder used about 11,600 units of the native counter
  (`nano_aiu` divided by 10^9): about 10,500 for `gpt-5.6-sol` and 1,100 for `gpt-6.1-sol`. The
  default-prompt calls used about 1,850.
- **Time:** a call took 34 seconds on average for `gpt-5.6-sol` and 38 seconds for `gpt-6.1-sol`.
  About 15 seconds of each call is the start of a new isolated session.
- **Not comparable with the Claude totals:** the two transports add different amounts of their own
  text to a call and report tokens differently. Do not compare the token totals across the two
  model families.

## 9. What the numbers say

- **`gpt-5.6-sol` admits more unreachable cases than Fable 5.2 and Opus 5.5.** Joint: 19 of 200,
  against 7 and 6. Staged: 43 of 199, the highest count of the five complete models.
- **Its reachable admissions are in the middle.** Joint: 161 of 200, between Fable 5.2 and Opus 5.5
  (145, 146) and the two Sonnet models (169, 173). Staged: 154, near Sonnet 5 (150).
- **The staged mode admits more unreachable cases for this model too,** and the difference is in the
  skill-alone cases (33 of 99 against 13 of 100). With a request the two modes are close (10 and 6
  of 100).
- **It gives more invalid documents than the Claude models:** 38 of 799 records, against 0 to 10 of
  800 for a Claude model.
- **`gpt-6.1-sol` looks more careful on the cases it finished:** 3 and 5 wrong admissions of 52,
  against 5 and 8 for `gpt-5.6-sol` on the same cases. It also admits fewer reachable cases in staged
  mode (41 of 58 against 52). This is 110 cases in a fixed order; it is not a result yet.

## 10. Limits

- One run per case and mode. No repeats, so differences of a few cases are inside run-to-run
  variation.
- The GPT default-prompt records were made with the checker code of 2026-12-09, not the code of
  2026-12-05 that made the Claude default-prompt records.
- Reasoning effort was `medium` for the GPT models. The Claude runs used the default of their client.
- Most labels are one annotator's judgement, as the Claude report of
  `runs/20261205_unified_sample` explains.

## 11. How to continue

A finished record is never run again, so the same two commands of section 1 continue the runs. Model
calls need `SKILLC_ALLOW_MODEL_CALLS=1`. The account for the Copilot token is chosen with
`SKILLC_COPILOT_GH_USER`. After a run, rebuild the offline decisions with
`python scripts/redecide_typed_needs.py runs/20261206_unified_sample_typed_needs runs/20261206_unified_sample_typed_needs/redecided.json`.

## 12. Files

- `gpt-5.6-sol/`, `gpt-6.1-sol/`, `gpt-6.2-astra/` in each run folder: `<case>/joint.json` and
  `<case>/staged.json`, the same record format as the Claude folders, and `overhead.json` (the
  calibration call).
- `copilot_receipts.jsonl` in each run folder: one line per call (time, requested and serving model,
  tokens, the native counter, and the guard settings).
- `redecided.json` (this folder): now holds the offline decisions for the GPT records too. The
  entries of the four Claude models are unchanged.
- `summary.json` in each run folder: rebuilt, with the GPT models added. The entries of the four
  Claude models are unchanged.
