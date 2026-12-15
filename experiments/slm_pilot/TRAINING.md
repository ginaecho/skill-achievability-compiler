# How the compaction model was trained, and how well it works

Written 2026-12-15. This file replaces the status, data and training sections of `HANDOVER.md`.
The rules in `HANDOVER.md` section 3 and in the repository's `CLAUDE.md` still apply.

## Summary

A 2.27B-parameter open model, Qwen3.5-2B with a LoRA adapter, reads a skill (and, if there is one,
a request) and writes a skillc pack in controlled English. The skillc checker then decides whether
the work is achievable. The model never gives the verdict.

On a fresh 400-case test, scored once, it met all five proposed gates at 2,537 tokens per
decision. It is strong when there is a request and clearly weaker when a skill is judged alone.

## Performance

### Test set: 400 cases, scored once

Each of the four environments has 50 blocked and 50 reachable cases. Half of the cases have a
request. No test skill was used in training or development.

| Measure | Result | 95% interval | Proposed gate |
|---|---|---|---|
| False admits, all | 15 of 200 (7.5%) | 4.6 to 12.0% | 10% |
| False admits, request cases | 1 of 100 (1.0%) | 0.2 to 5.4% | 3% |
| False admits, skill alone | 14 of 100 (14.0%) | 8.5 to 22.1% | none |
| False blocks, all | 31 of 200 (15.5%) | 11.1 to 21.2% | 24% |
| False blocks, request cases | 4 of 100 (4.0%) | 1.6 to 9.8% | 9% |
| False blocks, skill alone | 27 of 100 (27.0%) | 19.3 to 36.4% | none |
| Tokens per decision | 2,537 (2,266 in, 270 out) | | 3,000 |
| Replies that parse | 98% | | none |

A false admit is a blocked case that the gate lets through. A false block is a reachable case that
it stops. A reply that does not parse counts as not admitted.

| Environment | False admits | False blocks |
|---|---|---|
| claude-code-cloud | 4 of 50 | 12 of 50 |
| developer-sandbox | 7 of 50 | 5 of 50 |
| office-assistant | 4 of 50 | 5 of 50 |
| offline-workstation | 0 of 50 | 9 of 50 |

Speed was 1.7 seconds per decision in batches on one H100 GPU.

### What these figures do not show

- The gates are met by the measured values. Both false-admit intervals and the request false-block
  interval extend past their gates, so a second sample could miss one.
- No Claude model was scored on this test set. Opus 5.5's stored figures (10 of 199 false admits,
  47 of 200 false blocks, 9,368 tokens without the repair round) are on a different 400-case sample.
- Most labels are one annotator's judgement. On 654 skill-alone cells that were also measured, the
  annotator agreed with the measurement on 89%. Some skill-alone "errors" may be label errors.

### Progress by stage: 1,124 cases of the 57 development skills

| Stage | False admits, all | Request | Alone | False blocks, all | Request | Alone | Tokens |
|---|---|---|---|---|---|---|---|
| A. Teacher and self-written packs | 55/558 (9.9%) | 39/481 (8.1%) | 16/77 (20.8%) | 39/566 (6.9%) | 13/419 (3.1%) | 26/147 (17.7%) | 2,211 |
| B. A, then 996 preference pairs, 1 pass | 36/558 (6.5%) | 20/481 (4.2%) | 16/77 (20.8%) | 45/566 (8.0%) | 22/419 (5.3%) | 23/147 (15.6%) | 2,187 |
| C. A, then 1,395 preference pairs, 2 passes (**final**) | 20/558 (3.6%) | 8/481 (1.7%) | 12/77 (15.6%) | 49/566 (8.7%) | 21/419 (5.0%) | 28/147 (19.0%) | 2,205 |

C starts from A, not from B. These skills were used to choose the model, so the figures are
optimistic. The case mix also differs from the test: only 20% of these cases are skill-alone.

Parsing fell from 99.7% in stage A to 98.6% in stage C. None of the 38 false admits that C fixed
was fixed by a reply that failed to parse.

## Data

All sets have different skills. `build_swap.py` builds them with a fixed seed.

| Set | Size | Use |
|---|---|---|
| `train.jsonl` | 1,380 packs, 375 cases, 288 skills | Teacher packs |
| `pool.jsonl` | 3,566 labelled cases, 184 skills, no packs | Self-training and preference pairs |
| `dev.jsonl` | 200 balanced cases, 57 skills | Quick check after each pass |
| `bigdev.jsonl` | 1,124 cases, the same 57 skills | Choosing the model |
| `test.jsonl` | 400 cases, 134 skills | Final score. **Already used.** |

- **The split was swapped.** Teacher packs existed only for the old frozen 400-case sample. That
  sample became training data, and the test was drawn from other skills.
- **Teachers.** The packs are stored replies of four models: Sonnet 5.5 (359), Sonnet 5 (345),
  Opus 5.5 (339) and Fable 5.2 (337). Only packs that gave the labelled outcome were kept. No new
  Claude call was made.
- **Prompt.** One instruction line, the environment name and its tool names. All links, hosts and
  e-mail addresses are placeholders. `source_text` and `table` hold the originals; they are for the
  scorer and never go to the model.

## Training

Base model: `Qwen/Qwen3.5-2B`, revision `15852e8c16360a2fea060d615a32b45270f8a8fc`, half precision,
thinking switched off. LoRA rank 16, alpha 32, all linear layers.

1. **Learn the format.** Train on the 1,380 teacher packs for 3 passes (adapter `run2`).
   Dropout 0.05, learning rate 2e-4 with warm-up and cosine decay, gradients over 8 examples, loss
   on the pack only.
2. **Write more packs.** `run2` writes a pack for each pool case. The checker keeps those that give
   the labelled outcome: 3,394 kept, 132 failed.
3. **Train on both.** A new adapter learns from all 4,774 packs for 2 passes (adapter `run3`, stage A).
4. **Collect right and wrong packs.** `run2` writes 6 packs for each of 2,608 pool cases at
   temperature 1.0: 13,401 right and 2,095 wrong. `run2` is used because it never saw the pool, so
   its mistakes are the ones it makes on new skills.
5. **Preference training (DPO).** Starting from `run3`, push the model from the wrong pack to the
   right pack for the same case: 1,395 pairs, 2 passes, learning rate 3e-5, beta 0.1, plus 0.2 times
   the usual loss on the right pack (adapter `run7`, stage C). For a blocked request, the right
   pack must also name a need of the annotated barrier kind. This stops the model from being
   rewarded for blocking for an unrelated reason.

Step 5 made the difference. Most remaining errors were packs that never named the missing need, and
good examples alone did not teach the model to stop leaving it out.

### What did not help

| Attempt | Result |
|---|---|
| Qwen3.5-4B, same data as stage A, stopped after 1 pass | 200 cases: false admits 11/100, request 4/50. No better than 2B (9/100 and 3/50 after 2 passes). |
| Environment grants and limits in the prompt | 1,124 cases: request false admits 10.4%, about 150 tokens more |
| More good examples (self-training) | Fewer false blocks (14 to 9 of 100 on 200 cases). Request false admits did not move. |

### Commands

Run from the repository root with skillc installed. `DATA` and `MODEL` are folders. The packages
are in `requirements-gpu.txt`.

```bash
S=experiments/slm_pilot
python $S/build_swap.py . DATA
python $S/build_bigdev.py . DATA
cp $S/pilot_lib.py DATA/

python $S/train_run.py --data DATA --model MODEL --out run2 --epochs 3
python $S/selftrain_gen.py --data DATA --model MODEL --adapter run2/adapter_pass3 --out selftrain1.jsonl
python $S/train_run.py --data DATA --model MODEL --out run3 --epochs 2 --extra selftrain1.jsonl
python $S/pref_gen.py --data DATA --model MODEL --adapter run2/adapter_pass3 --out prefs1.jsonl
python $S/pref_train.py --data DATA --model MODEL --adapter run3/adapter_pass2 \
    --samples prefs1.jsonl --fallback selftrain1.jsonl --out run7 --pairs-per-case 4 --epochs 2
python $S/score.py --data DATA --file bigdev.jsonl --model MODEL --adapter run7/adapter_pass2 --out bigdev_run7.json
```

On an H100, step 1 took about 40 minutes, step 3 about 60, step 4 about 2 hours 15 minutes, step 5
about 35 minutes, and scoring `bigdev.jsonl` about 25. `train_run.py`, `selftrain_gen.py` and
`pref_gen.py` continue after an interruption. `pref_train.py` starts again from the beginning.

The whole project, failed attempts and idle time included, cost an estimated 56 USD of Spot GPU
time. This was not checked against the bill.

## The final adapter

`run7/adapter_pass2`, 65 MB. SHA-256 of `adapter_model.safetensors`:
`8706281ba9979747cd23152bbfcca9ab90fdea06c08229e6c8b3f1d5a2e982bb`.
It is not in this repository. On 2026-12-15 the only copy was on the disk of the training machine.

## Where to improve next

1. **Skill-alone cases.** They make 14 of the 15 false admits and 27 of the 31 false blocks on the
   test. They are also the thinnest part of the preference data: 82 pairs from blocked skill-alone
   cases, against 531 from blocked requests. Sample more packs for these cases first. The pool has
   203 blocked and 511 reachable ones.
2. **Label check.** Read the skill-alone errors on `bigdev.jsonl` by hand before training on them.
   If many labels are wrong, more training will not help.
3. **A second preference round.** Sample from the final adapter, so the pairs show its own
   remaining mistakes.
4. **Parsing.** All 16 parse failures on `bigdev.jsonl` were grammar slips, none a cut-off reply.
   Constrained decoding or one retry could remove them.
5. **Fewer tokens.** 89% of the tokens are input, mostly the skill text. A shorter prompt gains
   little. Compiling a skill once and reusing it would gain more, but has no training data yet.
6. **Hardware rule in `src/`.** The checker answers "unknown" for a need such as
   `hardware:NVIDIA GPU` even where the environment lacks hardware. A trial rule lowered request
   false admits on `bigdev.jsonl` from 8 to 5 of 481. It changes results for every model, so it
   needs Gina's approval.

**New test set.** `test.jsonl` must not be scored again to choose or claim a model. The test skills
have 2,167 unused cases: 993 blocked and 859 reachable requests, and 90 blocked and 225 reachable
skill-alone cases. Draw a new sample from those and keep those skills out of training.
