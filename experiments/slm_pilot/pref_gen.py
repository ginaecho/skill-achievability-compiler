"""Sample several packs per pool case and let the checker label each one.

    python pref_gen.py --data DATA --model MODEL --adapter ADAPTER --out samples.jsonl

Use an adapter that was NOT trained on the pool, so that its mistakes are the
ones it makes on unseen skills. One output line per case: the case id and its
distinct samples, each with the outcome the checker gave. `pref_train.py` turns
the lines into (right pack, wrong pack) pairs.

Cases: every blocked pool case and `--reachable` reachable ones (the latter keep
false blocks in check). A run started again skips the cases already written.
No hosted model is called.
"""
import argparse
import json
import os
import random
import sys

p = argparse.ArgumentParser()
p.add_argument("--data", required=True)
p.add_argument("--pool", default="pool.jsonl")
p.add_argument("--model", required=True)
p.add_argument("--adapter", required=True)
p.add_argument("--out", required=True)
p.add_argument("--samples", type=int, default=6)
p.add_argument("--temperature", type=float, default=1.0)
p.add_argument("--reachable", type=int, default=900)
p.add_argument("--max-input-tokens", type=int, default=6000)
p.add_argument("--batch-tokens", type=int, default=160_000)
p.add_argument("--max-new-tokens", type=int, default=900)
p.add_argument("--limit", type=int)
p.add_argument("--seed", type=int, default=0)
a = p.parse_args()

sys.path.insert(0, a.data)
import torch  # noqa: E402
from peft import PeftModel  # noqa: E402

import pilot_lib as L  # noqa: E402

torch.manual_seed(a.seed)
envs = json.load(open(os.path.join(a.data, "envs.json"), encoding="utf-8"))
pool = L.load_jsonl(os.path.join(a.data, a.pool))
random.Random(a.seed).shuffle(pool)
blocked = [r for r in pool if r["label"] == "unreachable"]
reachable = [r for r in pool if r["label"] == "reachable"][:a.reachable]
cases = (blocked + reachable)[:a.limit]
done = {r["id"] for r in L.load_jsonl(a.out)} if os.path.exists(a.out) else set()

tok, model, _ = L.load_model([a.model], four_bit=False)
model = PeftModel.from_pretrained(model, a.adapter).eval()
todo = [(ex, L.prompt_ids(tok, ex["short_system"], ex["user"])) for ex in cases
        if ex["id"] not in done]
todo = sorted((t for t in todo if len(t[1]) <= a.max_input_tokens), key=lambda t: len(t[1]))
print(f"{len(blocked)} blocked and {len(reachable)} reachable cases, {len(todo)} to do", flush=True)

right = wrong = mixed = i = 0
with open(a.out, "a", encoding="utf-8") as out:
    while i < len(todo):
        batch = [todo[i]]
        while (i + len(batch) < len(todo) and len(batch) < 16 and
               (len(batch) + 1) * a.samples * len(todo[i + len(batch)][1]) <= a.batch_tokens):
            batch.append(todo[i + len(batch)])
        i += len(batch)
        try:
            outs = L.generate_batch(model, tok, [ids for _, ids in batch], a.max_new_tokens,
                                    temperature=a.temperature, samples=a.samples)
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            print("  out of memory, batch skipped", flush=True)
            continue
        for (ex, _), cands in zip(batch, outs):
            rows, seen = [], set()
            for c in cands:
                reply = c["reply"].strip()
                if reply in seen:
                    continue
                seen.add(reply)
                s = L.score_reply(ex, reply, envs)
                ok = s["parsed"] and s["admitted"] == (ex["label"] == "reachable")
                rows.append({"reply": reply, "right": bool(ok), "parsed": s["parsed"],
                             "admitted": s["admitted"], "tokens_out": c["tokens_out"]})
            n = sum(r["right"] for r in rows)
            right += n
            wrong += len(rows) - n
            mixed += 0 < n < len(rows)
            out.write(json.dumps({"id": ex["id"], "samples": rows}, ensure_ascii=False) + "\n")
        out.flush()
        print(f"  {i} of {len(todo)} cases: {right} right, {wrong} wrong, "
              f"{mixed} cases with both", flush=True)
print("PREF GEN DONE", flush=True)
