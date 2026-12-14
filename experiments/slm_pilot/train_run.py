"""Train the adapter for several passes and score the development cases after each pass.

    python train_run.py --data DATA_FOLDER --out OUT_FOLDER --model MODEL_PATH_OR_ID

It saves a checkpoint as it goes. If the machine stops (a Spot machine can be
evicted), run the same command again: it continues from the last checkpoint and
keeps the scores of the passes already finished. `results.json` is rewritten
after every pass.

The model runs on this machine; no hosted model is called. With the pilot data
the result is a learning curve only: that data comes from the frozen test sample.
"""
import argparse
import json
import os
import random
import sys

p = argparse.ArgumentParser()
p.add_argument("--data", required=True)
p.add_argument("--out", required=True)
p.add_argument("--model", required=True)
p.add_argument("--four-bit", action="store_true")
p.add_argument("--epochs", type=int, default=3)
p.add_argument("--lr", type=float, default=2e-4)
p.add_argument("--rank", type=int, default=16)
p.add_argument("--accumulate", type=int, default=8)
p.add_argument("--max-train-tokens", type=int, default=12000)
p.add_argument("--gradient-checkpointing", action="store_true")
p.add_argument("--dev-cases", type=int, default=200)
p.add_argument("--seed", type=int, default=0)
p.add_argument("--extra", nargs="*", default=[],
               help="more training files, for example the output of selftrain_gen.py")
a = p.parse_args()

sys.path.insert(0, a.data)
import torch  # noqa: E402

import pilot_lib as L  # noqa: E402

os.makedirs(a.out, exist_ok=True)
res_path = os.path.join(a.out, "results.json")
results = json.load(open(res_path)) if os.path.exists(res_path) else {"epochs": {}}
results["settings"] = vars(a)


def save() -> None:
    with open(res_path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1)
    os.replace(res_path + ".tmp", res_path)


envs = json.load(open(os.path.join(a.data, "envs.json"), encoding="utf-8"))
train = L.load_jsonl(os.path.join(a.data, "train.jsonl"))
for extra in a.extra:
    train += L.load_jsonl(extra)
dev =L.load_jsonl(os.path.join(a.data, "dev.jsonl"))
random.Random(a.seed).shuffle(dev)
dev = dev[:a.dev_cases]
print(len(train), "training examples,", len(dev), "development cases", flush=True)

tok, model, info = L.load_model([a.model], four_bit=a.four_bit)
results["model"] = info
model = L.add_adapter(model, r=a.rank, alpha=2 * a.rank,
                      gradient_checkpointing=a.gradient_checkpointing)
model.print_trainable_parameters()


def after_pass(epoch: int) -> None:
    model.save_pretrained(os.path.join(a.out, f"adapter_pass{epoch}"))
    rows = L.evaluate_batched(model, tok, dev, envs, prompt="short",
                              out_path=os.path.join(a.out, f"dev_pass{epoch}.jsonl"))
    s = L.summarize(rows)
    s["replies_with_thinking"] = sum("<think" in r["reply"] for r in rows)
    s["gpu_peak_gb"] = round(torch.cuda.max_memory_allocated() / 2**30, 1)
    results["epochs"][str(epoch)] = s
    save()
    print(f"PASS {epoch}: parsed {s['parsed_share']:.0%} | all: false admits "
          f"{s['all']['false_admits']}, false blocks {s['all']['false_blocks']} | alone: "
          f"{s['skill_alone']['false_admits']}, {s['skill_alone']['false_blocks']} | request: "
          f"{s['with_request']['false_admits']}, {s['with_request']['false_blocks']} | "
          f"{s['mean_tokens_per_decision']} tokens per decision", flush=True)


results["training"] = L.train(
    model, tok, train, minutes=None, lr=a.lr, accumulate=a.accumulate,
    max_tokens=a.max_train_tokens, seed=a.seed, epochs=a.epochs, schedule=True,
    checkpoint_dir=os.path.join(a.out, "checkpoint"), on_epoch_end=after_pass, log_every=100)
save()
print("RUN DONE", json.dumps({k: v for k, v in results["training"].items() if k != "loss_curve"}),
      flush=True)
