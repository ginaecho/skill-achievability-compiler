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
