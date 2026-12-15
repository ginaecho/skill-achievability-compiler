# Small-model compaction pilot

A short experiment: can a small open-weight model, tuned with QLoRA, write skillc packs
from a short prompt? Nothing here is imported by `src/`, and no hosted model is called.

| File | What it does |
|---|---|
| `build_dataset.py` | Builds `train.jsonl`, `dev.jsonl`, `envs.json` and `meta.json` from the stored records of `runs/20261206_unified_sample_typed_needs`. Every text a model reads is scrubbed with `skillc.frontend.urlguard`. |
| `pilot_lib.py` | Loads the model, runs it, trains the adapter for a fixed time, and lets the skillc checker decide every reply. |
| `skillc_slm_pilot.ipynb` | The Kaggle notebook: untuned baseline, timed training, tuned model. |
| `run_pilot.py` | The notebook as a script for a GPU machine you control: `python run_pilot.py --data DATA --out OUT`. Checks every teacher pack against the scorer first. Tested on CPU with a tiny random model only. |
| `requirements-gpu.txt` | Pinned packages for the GPU machine. |
| `TRAINING.md` | **Start here.** How the model was trained, how well it works, what to improve. |
| `build_swap.py`, `build_bigdev.py` | Build the training, pool, development and test sets. |
| `train_run.py`, `selftrain_gen.py`, `score.py` | Multi-pass training, checker-filtered self-training, scoring. |
| `pref_gen.py` | Samples packs for the pool cases; the checker marks each right or wrong. |
| `pref_train.py` | Preference training (DPO) on those right and wrong packs. |
| `smoke_test.py` | CPU test of `pilot_lib.py` with a tiny random model. |

Build the dataset folder (from the repository root, with skillc installed):

```bash
python experiments/slm_pilot/build_dataset.py . OUT_FOLDER
cp experiments/slm_pilot/pilot_lib.py OUT_FOLDER/
pip wheel --no-deps -w OUT_FOLDER .
```

**Pilot only.** The examples come from the 400-case sample of 2026-12-05, which is the
frozen test set of the full plan. An adapter trained on them must not be used in the
final evaluation.

## Result of 2026-12-15

Qwen3.5-2B with a rank 16 adapter (`run7/adapter_pass2`), scored once on the fresh
400-case test of `build_swap.py` (50 blocked and 50 reachable cases per environment):

| Measure | Test, 400 cases | 95% interval | Proposed gate |
|---|---|---|---|
| False admits, all | 15 of 200 (7.5%) | 4.6 to 12.0% | 10% |
| False admits, request cases | 1 of 100 (1.0%) | 0.2 to 5.4% | 3% |
| False admits, skill alone | 14 of 100 (14.0%) | 8.5 to 22.1% | none |
| False blocks, all | 31 of 200 (15.5%) | 11.1 to 21.2% | 24% |
| False blocks, request cases | 4 of 100 (4.0%) | 1.6 to 9.8% | 9% |
| False blocks, skill alone | 27 of 100 (27.0%) | 19.3 to 36.4% | none |
| Tokens per decision | 2,537 (2,266 in, 270 out) | | 3,000 |

98% of the replies parse. Opus was not scored on this test set, so the two cannot be
compared directly. The test set is now used: choose later models on the development
skills and draw a new sample for a new final claim.

The same measures on the 1,124 cases of the 57 development skills, by training stage:

| Stage | False admits, all | False admits, request | False blocks, all | Tokens |
|---|---|---|---|---|
| Teacher and self-written packs (`train_run.py`, 2 passes) | 9.9% | 8.1% | 6.9% | 2,211 |
| plus preference training, 996 pairs, 1 pass | 6.5% | 4.2% | 8.0% | 2,187 |
| plus preference training, 1,395 pairs, 2 passes | 3.6% | 1.7% | 8.7% | 2,205 |

Both preference rows start from the first row's adapter. The development skills were
used to choose the model, so those figures are optimistic.

Order of the steps: `build_swap.py`; `train_run.py` (3 passes, teacher packs);
`selftrain_gen.py` with that adapter; `train_run.py --extra` (2 passes);
`pref_gen.py` with the first adapter, which never saw the pool; `pref_train.py
--pairs-per-case 4 --epochs 2` from the second adapter; `score.py`.
