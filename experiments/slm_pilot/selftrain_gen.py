"""Checker-filtered self-training: let the tuned model write packs for the pool cases
and keep only packs that parse and give the labelled outcome.

    python selftrain_gen.py --data DATA --model MODEL --adapter ADAPTER --out selftrain.jsonl

Step 1 writes one greedy pack per pool case. Step 2 takes the cases whose greedy
pack gave the wrong outcome and samples several candidates; the first candidate
with the labelled outcome is kept. The checker decides, with the grounding step,
exactly as in scoring. The kept rows have the format of train.jsonl.

The run can be started again: cases already in the output or in the progress
file are skipped. No hosted model is called.
"""
import argparse
import json
import os
import sys

p = argparse.ArgumentParser()
p.add_argument("--data", required=True)
p.add_argument("--pool", default="pool.jsonl")
p.add_argument("--model", required=True)
p.add_argument("--adapter", required=True)
p.add_argument("--out", required=True)
p.add_argument("--limit", type=int)
p.add_argument("--samples", type=int, default=6)
p.add_argument("--temperature", type=float, default=0.8)
p.add_argument("--max-input-tokens", type=int, default=9000)
p.add_argument("--no-sampling", action="store_true")
a = p.parse_args()

sys.path.insert(0, a.data)
import torch  # noqa: E402
from peft import PeftModel  # noqa: E402

import pilot_lib as L  # noqa: E402

envs = json.load(open(os.path.join(a.data, "envs.json"), encoding="utf-8"))
pool = L.load_jsonl(os.path.join(a.data, a.pool))[:a.limit]
progress_path = a.out + ".progress"
state = {}                                  # id -> "kept" | "greedy-wrong" | "failed"
if os.path.exists(progress_path):
    for line in open(progress_path):
        k, v = line.rstrip("\n").split("\t")
        state[k] = v
out = open(a.out, "a", encoding="utf-8")
progress = open(progress_path, "a")


def mark(case_id: str, value: str) -> None:
    state[case_id] = value
    progress.write(f"{case_id}\t{value}\n")
    progress.flush()


def right(ex: dict, reply: str) -> bool:
    s = L.score_reply(ex, reply, envs)
    return s["parsed"] and s["admitted"] == (ex["label"] == "reachable")


def keep(ex: dict, reply: str, how: str) -> None:
    row = {k: v for k, v in ex.items() if k != "full_system"}
    row["target"] = reply.strip()
    row["teacher"] = how
    out.write(json.dumps(row, ensure_ascii=False) + "\n")
    out.flush()
    mark(ex["id"], "kept")


tok, model, info = L.load_model([a.model], four_bit=False)
model = PeftModel.from_pretrained(model, a.adapter).eval()

todo = [(ex, L.prompt_ids(tok, ex["short_system"], ex["user"])) for ex in pool
        if ex["id"] not in state]
todo = [(ex, ids) for ex, ids in todo if len(ids) <= a.max_input_tokens]
todo.sort(key=lambda t: len(t[1]))
print(f"pool {len(pool)}, already done {len(state)}, greedy to do {len(todo)}", flush=True)
i = 0
while i < len(todo):
    batch = [todo[i]]
    while (i + len(batch) < len(todo) and len(batch) < 48
           and (len(batch) + 1) * len(todo[i + len(batch)][1]) <= 160_000):
        batch.append(todo[i + len(batch)])
    i += len(batch)
    try:
        outs = L.generate_batch(model, tok, [ids for _, ids in batch])
    except torch.cuda.OutOfMemoryError:
        torch.cuda.empty_cache()
        outs = [L.generate_batch(model, tok, [ids])[0] for _, ids in batch]
    for (ex, _), g in zip(batch, outs):
        if right(ex, g[0]["reply"]):
            keep(ex, g[0]["reply"], "self-greedy")
        else:
            mark(ex["id"], "greedy-wrong")
    print(f"  greedy {i} of {len(todo)}, kept so far "
          f"{sum(v == 'kept' for v in state.values())}", flush=True)

if not a.no_sampling:
    again = [(ex, L.prompt_ids(tok, ex["short_system"], ex["user"])) for ex in pool
             if state.get(ex["id"]) == "greedy-wrong"]
    again.sort(key=lambda t: len(t[1]))
    print(f"sampling for {len(again)} cases", flush=True)
    i = 0
    while i < len(again):
        batch = [again[i]]
        while (i + len(batch) < len(again) and len(batch) < 8
               and (len(batch) + 1) * a.samples * len(again[i + len(batch)][1]) <= 160_000):
            batch.append(again[i + len(batch)])
        i += len(batch)
        try:
            outs = L.generate_batch(model, tok, [ids for _, ids in batch],
                                    temperature=a.temperature, samples=a.samples)
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            outs = [[] for _ in batch]
        for (ex, _), cands in zip(batch, outs):
            good = next((c["reply"] for c in cands if right(ex, c["reply"])), None)
            if good is None:
                mark(ex["id"], "failed")
            else:
                keep(ex, good, "self-sample")
        print(f"  sampling {i} of {len(again)}, kept so far "
              f"{sum(v == 'kept' for v in state.values())}", flush=True)

counts = {}
for v in state.values():
    counts[v] = counts.get(v, 0) + 1
print("SELFTRAIN DONE", json.dumps(counts), flush=True)
