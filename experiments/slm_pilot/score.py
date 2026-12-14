"""Score a trained adapter on a file of labelled cases. The checker decides every reply.

    python score.py --data DATA_FOLDER --file test.jsonl --model MODEL --adapter ADAPTER --out OUT.json

Use it once on test.jsonl, after every choice (passes, settings) is made on dev.jsonl.
"""
import argparse
import json
import os
import sys

p = argparse.ArgumentParser()
p.add_argument("--data", required=True)
p.add_argument("--file", required=True)
p.add_argument("--model", required=True)
p.add_argument("--adapter", required=True)
p.add_argument("--out", required=True)
p.add_argument("--limit", type=int)
a = p.parse_args()

sys.path.insert(0, a.data)
from peft import PeftModel  # noqa: E402

import pilot_lib as L  # noqa: E402

envs = json.load(open(os.path.join(a.data, "envs.json"), encoding="utf-8"))
cases = L.load_jsonl(os.path.join(a.data, a.file))[:a.limit]
tok, model, info = L.load_model([a.model], four_bit=False)
model = PeftModel.from_pretrained(model, a.adapter).eval()
rows = L.evaluate_batched(model, tok, cases, envs, prompt="short",
                          out_path=a.out.replace(".json", "") + ".jsonl")
s = L.summarize(rows)
s["replies_with_thinking"] = sum("<think" in r["reply"] for r in rows)
s["by_env"] = {e: L.summarize([r for r in rows if r["env"] == e])["all"]
               for e in sorted({r["env"] for r in rows})}
s["verdicts"] = {}
for r in rows:
    k = f"{r['label']}/{'request' if r['has_request'] else 'alone'}/{r['verdict']}"
    s["verdicts"][k] = s["verdicts"].get(k, 0) + 1
s["file"], s["adapter"], s["model"] = a.file, a.adapter, info["model_id"]
with open(a.out, "w", encoding="utf-8") as f:
    json.dump(s, f, indent=1)
print("SCORE", json.dumps({k: v for k, v in s.items() if k != "by_env"}))
