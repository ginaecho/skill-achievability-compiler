"""Build the labelled cases of the skills OUTSIDE the frozen 400-case test sample.

    python build_pool.py <repository root> <output folder>

These are the cases the real training may use. They have labels but no teacher
pack: a pack has to come from a teacher run or from checker-filtered
self-training. No model is called here.

What it writes:
  pool.jsonl       every labelled case of the pool skills (no target)
  pool_dev.jsonl   200 balanced cases of the development skills, with the full prompt
  envs.json        the environment manifests
  pool_meta.json   counts and the split by skill

The split is by skill: a development skill never appears in pool.jsonl. Every
text a model will read is scrubbed with skillc.frontend.urlguard, as in
build_dataset.py.
"""
import collections
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_dataset as B  # noqa: E402  (reads the same two arguments)

M = B.M
SEED = 20261214
DEV_SHARE = 0.15
DEV_CAP = 200


def main() -> None:
    test_skills = {c["skill_id"] for c in M.load_unified_sample()}
    cases = [c for c in M.load_unified() if c["skill_id"] not in test_skills]
    skills = sorted({c["skill_id"] for c in cases})
    rng = random.Random(SEED)
    rng.shuffle(skills)
    dev_skills = set(skills[:round(DEV_SHARE * len(skills))])

    cells = collections.defaultdict(list)
    for c in cases:
        if c["skill_id"] in dev_skills:
            cells[(c["request"] is not None, c["label"])].append(c)
    dev = []
    for key in sorted(cells):
        pool = sorted(cells[key], key=lambda c: c["key"])
        rng.shuffle(pool)
        dev += pool[:DEV_CAP // 4]

    B.OUT.mkdir(parents=True, exist_ok=True)
    counts = collections.Counter()
    with open(B.OUT / "pool.jsonl", "w", encoding="utf-8") as f:
        for c in sorted(cases, key=lambda c: c["key"]):
            if c["skill_id"] in dev_skills:
                continue
            row = B.example(c, None, None, full=False)
            row["barrier"] = c.get("barrier")
            row["label_basis"] = c.get("label_basis")
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            counts[f"{'request' if row['has_request'] else 'alone'}/{row['label']}"] += 1
    with open(B.OUT / "pool_dev.jsonl", "w", encoding="utf-8") as f:
        for c in sorted(dev, key=lambda c: c["key"]):
            f.write(json.dumps(B.example(c, None, None, full=True), ensure_ascii=False) + "\n")
    envs = {e: json.loads((M.UNIFIED / "environments" / f"{e}.json").read_text())
            for e in sorted({c["environment"] for c in cases})}
    (B.OUT / "envs.json").write_text(json.dumps(envs, indent=1), encoding="utf-8")
    meta = {"test_sample_skills_excluded": len(test_skills), "skills": len(skills),
            "dev_skills": len(dev_skills), "pool_skills": len(skills) - len(dev_skills),
            "labelled_cases": len(cases), "pool_cases": sum(counts.values()),
            "pool_cells": dict(sorted(counts.items())), "dev_cases": len(dev), "seed": SEED}
    (B.OUT / "pool_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
