"""The pilot as a script, for a GPU machine you control (for example an Azure GPU VM).

It does what `skillc_slm_pilot.ipynb` does, with explicit paths and no installs:

    python run_pilot.py --data DATA_FOLDER --out OUT_FOLDER

DATA_FOLDER is the folder `build_dataset.py` wrote, with `pilot_lib.py` copied
into it. skillc and the packages of `requirements-gpu.txt` must be installed.

Stages: scorer check on every teacher pack, load the base model, untuned
baseline with the full prompt, timed QLoRA training, tuned model with the short
prompt. `pilot_results.json` is rewritten after each stage, so a stopped run
keeps what it measured.

PILOT ONLY: the data comes from the frozen test sample. Discard the adapter.
The model runs on this machine; no hosted model is called.
"""
import argparse
import json
import os
import random
import sys

p = argparse.ArgumentParser()
p.add_argument("--data", required=True)
p.add_argument("--out", required=True)
p.add_argument("--models", nargs="+", default=["Qwen/Qwen3.5-2B", "Qwen/Qwen3-1.7B"],
               help="model ids; the first that loads is used")
p.add_argument("--no-4bit", action="store_true", help="load in half precision (large GPU)")
p.add_argument("--baseline-cases", type=int, default=40)
p.add_argument("--baseline-minutes", type=float, default=25)
p.add_argument("--train-minutes", type=float, default=30)
p.add_argument("--tuned-cases", type=int, default=80)
p.add_argument("--tuned-minutes", type=float, default=30)
p.add_argument("--max-train-tokens", type=int, default=6000)
p.add_argument("--seed", type=int, default=0)
p.add_argument("--allow-cpu", action="store_true", help="for a plumbing test only")
a = p.parse_args()

sys.path.insert(0, a.data)
import torch  # noqa: E402

import pilot_lib as L  # noqa: E402

os.makedirs(a.out, exist_ok=True)
results: dict = {"settings": vars(a)}


def save() -> None:
    with open(os.path.join(a.out, "pilot_results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1)


def thinking_replies(rows: list) -> int:
    """Replies that hold thinking text. It must be 0: thinking is switched off."""
    return sum("<think" in r["reply"] for r in rows)


cuda = torch.cuda.is_available()
assert cuda or a.allow_cpu, "No GPU found."
if cuda:
    gpu = torch.cuda.get_device_properties(0)
    results["gpu"] = {"name": gpu.name, "memory_gb": round(gpu.total_memory / 2**30, 1)}
    print(results["gpu"])

envs = json.load(open(os.path.join(a.data, "envs.json"), encoding="utf-8"))
train = L.load_jsonl(os.path.join(a.data, "train.jsonl"))
dev = L.load_jsonl(os.path.join(a.data, "dev.jsonl"))
random.Random(a.seed).shuffle(dev)          # mixes the four kinds of case
print(len(train), "training examples,", len(dev), "development cases")

# The scorer must accept every teacher pack before any model result is trusted.
wrong = [e["id"] for e in train
         if not (lambda s: s["parsed"] and s["admitted"] == (e["label"] == "reachable"))(
             L.score_reply(e, e["target"], envs))]
assert not wrong, f"scorer check failed on {len(wrong)} teacher packs, first: {wrong[:5]}"
results["scorer_check"] = f"{len(train)} of {len(train)} teacher packs right"
print("scorer check:", results["scorer_check"])

tok, model, info = L.load_model(a.models, four_bit=not a.no_4bit)
results["model"] = info
print(json.dumps(info, indent=1))
save()

if a.baseline_cases:
    rows = L.evaluate(model, tok, dev, envs, prompt="full", limit=a.baseline_cases,
                      minutes=a.baseline_minutes,
                      out_path=os.path.join(a.out, "baseline_full_prompt.jsonl"))
    results["baseline_full_prompt"] = {**L.summarize(rows),
                                       "replies_with_thinking": thinking_replies(rows)}
    print(json.dumps(results["baseline_full_prompt"], indent=1))
    save()

if cuda:
    torch.cuda.reset_peak_memory_stats()
model = L.add_adapter(model)
model.print_trainable_parameters()
results["training"] = L.train(model, tok, train, minutes=a.train_minutes,
                              max_tokens=a.max_train_tokens, seed=a.seed)
if cuda:
    results["training"]["gpu_peak_gb"] = round(torch.cuda.max_memory_allocated() / 2**30, 1)
print(json.dumps(results["training"], indent=1))
model.save_pretrained(os.path.join(a.out, "pilot_adapter"))
save()

rows = L.evaluate(model, tok, dev, envs, prompt="short", limit=a.tuned_cases,
                  minutes=a.tuned_minutes,
                  out_path=os.path.join(a.out, "tuned_short_prompt.jsonl"))
results["tuned_short_prompt"] = {**L.summarize(rows),
                                 "replies_with_thinking": thinking_replies(rows)}
print(json.dumps(results["tuned_short_prompt"], indent=1))
save()

t = results["training"]
print("model:", info["model_id"], "| class:", info["class"], "| 4-bit:", info["four_bit"])
print("training speed:", t["tokens_per_second"], "tokens/s | peak GPU memory:",
      t.get("gpu_peak_gb"), "GB")
for name in ("baseline_full_prompt", "tuned_short_prompt"):
    r = results.get(name)
    if r:
        print(f"{name}: parsed {r['parsed_share']:.0%}, false admits {r['all']['false_admits']}, "
              f"false blocks {r['all']['false_blocks']}, "
              f"{r['mean_tokens_per_decision']} tokens per decision, "
              f"{r['replies_with_thinking']} replies with thinking text")
