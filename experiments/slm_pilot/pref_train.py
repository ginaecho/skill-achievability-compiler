"""Preference training (DPO) on checker-labelled packs.

    python pref_train.py --data DATA --model MODEL --adapter START --samples samples.jsonl \
        --fallback selftrain1.jsonl --out OUT

A pair is (right pack, wrong pack) for the same case; the checker and the case
label decide which is which. For a blocked request case the right pack must also
name a need of the annotated barrier kind, so a pack that is blocked for an
unrelated reason is not rewarded. When no sample of a case is right, its pack in
`--fallback` is used. Only pool cases (training skills) are used.

Loss per pair: -log sigmoid(beta * (margin - margin of the starting adapter))
plus `--sft` times the usual loss on the right pack, which keeps the format.
"""
import argparse
import collections
import json
import math
import os
import random
import re
import sys
import time

p = argparse.ArgumentParser()
p.add_argument("--data", required=True)
p.add_argument("--pool", default="pool.jsonl")
p.add_argument("--model", required=True)
p.add_argument("--adapter", required=True)
p.add_argument("--samples", required=True)
p.add_argument("--fallback")
p.add_argument("--out", required=True)
p.add_argument("--beta", type=float, default=0.1)
p.add_argument("--sft", type=float, default=0.2)
p.add_argument("--lr", type=float, default=3e-5)
p.add_argument("--epochs", type=int, default=1)
p.add_argument("--accumulate", type=int, default=8)
p.add_argument("--pairs-per-case", type=int, default=2)
p.add_argument("--max-tokens", type=int, default=7000)
p.add_argument("--seed", type=int, default=0)
p.add_argument("--limit", type=int)
p.add_argument("--pairs-only", action="store_true", help="print the pair counts and stop")
a = p.parse_args()

sys.path.insert(0, a.data)
import pilot_lib as L  # noqa: E402

KINDS = {"credential": {"credential", "account"}, "host-tool": {"program", "tool"},
         "network": {"egress"}, "platform": {"platform"}, "hardware": {"hardware"},
         "connector": {"connector", "account", "tool"}}
NEED = re.compile(r"`(program|egress|credential|account|connector|tool|platform|hardware):[^`]+`")


def names_barrier(ex: dict, reply: str) -> bool:
    want = KINDS.get(ex.get("barrier") or "")
    if ex["label"] != "unreachable" or not ex["has_request"] or not want:
        return True
    return bool(set(NEED.findall(reply)) & want)


cases = {r["id"]: r for r in L.load_jsonl(os.path.join(a.data, a.pool))}
fallback = {r["id"]: r["target"] for r in L.load_jsonl(a.fallback)} if a.fallback else {}
rng = random.Random(a.seed)
pairs, counts = [], collections.Counter()
for row in L.load_jsonl(a.samples):
    ex = cases[row["id"]]
    good = [s["reply"] for s in row["samples"] if s["right"] and names_barrier(ex, s["reply"])]
    bad = [s["reply"] for s in row["samples"] if not s["right"] and s["parsed"]]
    if bad and not good and names_barrier(ex, fallback.get(ex["id"], "")) and ex["id"] in fallback:
        good = [fallback[ex["id"]]]
        counts["right pack from fallback"] += 1
    if not bad or not good:
        counts["no pair: " + ("all right" if not bad else "none right")] += 1
        continue
    good.sort(key=len)                       # shorter right packs first: fewer tokens
    rng.shuffle(bad)
    for k in range(min(a.pairs_per_case, len(bad))):
        pairs.append((ex, good[k % len(good)], bad[k]))
        counts[f"{ex['label']} {'request' if ex['has_request'] else 'alone'}"] += 1
rng.shuffle(pairs)
pairs = pairs[:a.limit]
print(len(pairs), "pairs", dict(counts), flush=True)
if a.pairs_only:
    raise SystemExit

import torch  # noqa: E402
from peft import PeftModel  # noqa: E402

tok, model, _ = L.load_model([a.model], four_bit=False)
model = PeftModel.from_pretrained(model, a.adapter, is_trainable=True)
model.eval()                                 # no dropout: the margin must be comparable
device = next(model.parameters()).device
cuda = device.type == "cuda"


def logp(prompt: list, target: list):
    """Sum of the target's log probabilities and the number of target tokens."""
    x = torch.tensor([prompt + target], device=device)
    with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=cuda):
        logits = model(input_ids=x, attention_mask=torch.ones_like(x),
                       logits_to_keep=len(target) + 1).logits
    lp = torch.log_softmax(logits[0, -len(target) - 1:-1].float(), dim=-1)
    return lp.gather(1, x[0, len(prompt):, None]).sum(), len(target)


data = []
for ex, good, bad in pairs:
    prompt = L.prompt_ids(tok, ex["short_system"], ex["user"])
    g, b = (tok(t, add_special_tokens=False)["input_ids"] + [tok.eos_token_id] for t in (good, bad))
    if len(prompt) + max(len(g), len(b)) <= a.max_tokens:
        data.append([prompt, g, b])
started = time.monotonic()
with torch.no_grad():
    for d in data:
        d.append(float(logp(d[0], d[1])[0] - logp(d[0], d[2])[0]))
print(f"{len(data)} pairs fit; starting margin above 0 in "
      f"{sum(d[3] > 0 for d in data) / len(data):.0%}; {time.monotonic() - started:.0f}s", flush=True)

params = [q for q in model.parameters() if q.requires_grad]
opt = torch.optim.AdamW(params, lr=a.lr, weight_decay=0.0)
scaler = torch.amp.GradScaler("cuda", enabled=cuda)
total = max(1, a.epochs * len(data) // a.accumulate)
step = done = 0
window = collections.defaultdict(list)
for epoch in range(a.epochs):
    rng.shuffle(data)
    for prompt, g, b, ref in data:
        lg, n = logp(prompt, g)
        lb, _ = logp(prompt, b)
        gain = lg - lb - ref
        loss = -torch.nn.functional.logsigmoid(a.beta * gain) + a.sft * (-lg / n)
        scaler.scale(loss / a.accumulate).backward()
        done += 1
        window["loss"].append(loss.item())
        window["gain"].append(gain.item())
        window["right"].append(float(lg > lb))
        if done % a.accumulate == 0:
            warm = min(1.0, (step + 1) / max(1, 0.1 * total))
            cos = 0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1.0, step / total)))
            for group in opt.param_groups:
                group["lr"] = a.lr * warm * cos
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            scaler.step(opt)
            scaler.update()
            opt.zero_grad(set_to_none=True)
            step += 1
        if done % 100 == 0:
            print(f"  {done} pairs, " + ", ".join(f"{k} {sum(v) / len(v):.3f}"
                  for k, v in window.items()) + f", {time.monotonic() - started:.0f}s", flush=True)
            window.clear()
    model.save_pretrained(os.path.join(a.out, f"adapter_pass{epoch + 1}"))
print("PREF TRAIN DONE", done, "pairs", step, "steps", flush=True)
