"""Build the datasets of the swapped split (decided with Gina on 2026-12-14).

    python build_swap.py <repository root> <output folder>

The stored teacher packs exist only on the 400-case sample of 2026-12-05. So
that sample becomes TRAINING data, and the test set is drawn fresh from the
other 393 skills, the same way the old sample was drawn. No model is called.

What it writes:
  train.jsonl  every stored teacher pack (prompt p2g+t) on the old sample that,
               decided again by the binder and checker, gives the labelled outcome
  dev.jsonl    200 balanced cases of the development skills, for tuning
  test.jsonl   400 cases of the test skills: in each environment 25 cases for each
               of alone/request x reachable/unreachable, each a different skill
               within its cell. SCORE IT ONCE, at the end.
  pool.jsonl   the labelled cases of the remaining skills (no pack), for
               checker-filtered self-training
  envs.json, meta.json

Skills are disjoint between train, dev, test and pool. Caution for reports:
Opus 5.5 was never scored on this test set; its stored figures are on the old
sample. Every text a model will read is scrubbed with skillc.frontend.urlguard.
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
TEST_SHARE = 0.45      # of the skills left after the development skills
PER_CELL = 25


def write(name: str, rows) -> int:
    n = 0
    with open(B.OUT / name, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n


def main() -> None:
    sample = {c["key"]: c for c in M.load_unified_sample()}
    old_skills = {c["skill_id"] for c in sample.values()}

    train, seen, stats = [], set(), collections.Counter()
    for path in sorted(B.RUN.glob("*/*/joint.json")):
        rec = json.loads(path.read_text())
        case = sample.get(rec.get("case"))
        if case is None or rec.get("error") or not rec.get("joint_pack"):
            stats["skipped: error or no pack"] += 1
            continue
        try:
            ok = B.admitted(rec["joint_pack"], case) == (case["label"] == "reachable")
        except Exception:
            ok = False
        if not ok:
            stats["skipped: wrong outcome"] += 1
            continue
        key = (case["key"], rec["joint_pack"])
        if key in seen:
            stats["skipped: duplicate"] += 1
            continue
        seen.add(key)
        train.append(B.example(case, rec["joint_pack"], rec["model"], full=False))

    rest = [c for c in M.load_unified() if c["skill_id"] not in old_skills]
    skills = sorted({c["skill_id"] for c in rest})
    rng = random.Random(SEED)
    rng.shuffle(skills)
    n_dev = round(DEV_SHARE * len(skills))
    n_test = round(TEST_SHARE * (len(skills) - n_dev))
    dev_skills = set(skills[:n_dev])
    test_skills = set(skills[n_dev:n_dev + n_test])

    cells = collections.defaultdict(list)
    for c in rest:
        if c["skill_id"] in dev_skills:
            cells[(c["request"] is not None, c["label"])].append(c)
    dev = []
    for key in sorted(cells):
        pool = sorted(cells[key], key=lambda c: c["key"])
        rng.shuffle(pool)
        dev += pool[:50]

    cells = collections.defaultdict(list)
    for c in rest:
        if c["skill_id"] in test_skills:
            cells[(c["environment"], c["request"] is None, c["label"])].append(c)
    test, short = [], {}
    for key in sorted(cells):
        pool = sorted(cells[key], key=lambda c: c["key"])
        rng.shuffle(pool)
        used, picked = set(), []
        for c in pool:
            if c["skill_id"] not in used and len(picked) < PER_CELL:
                used.add(c["skill_id"])
                picked.append(c)
        if len(picked) < PER_CELL:
            short["/".join(map(str, key))] = len(picked)
        test += picked

    B.OUT.mkdir(parents=True, exist_ok=True)
    write("train.jsonl", train)
    write("dev.jsonl", (B.example(c, None, None, full=True)
                        for c in sorted(dev, key=lambda c: c["key"])))
    write("test.jsonl", (B.example(c, None, None, full=False)
                         for c in sorted(test, key=lambda c: c["key"])))

    def pool_rows():
        for c in sorted(rest, key=lambda c: c["key"]):
            if c["skill_id"] in dev_skills or c["skill_id"] in test_skills:
                continue
            row = B.example(c, None, None, full=False)
            row["barrier"] = c.get("barrier")
            yield row
    n_pool = write("pool.jsonl", pool_rows())

    envs = {e: json.loads((M.UNIFIED / "environments" / f"{e}.json").read_text())
            for e in sorted({c["environment"] for c in rest})}
    (B.OUT / "envs.json").write_text(json.dumps(envs, indent=1), encoding="utf-8")
    meta = {"split": "swapped: old 400-case sample trains, fresh sample tests",
            "prompt_version": B.VERSION, "seed": SEED,
            "train_examples": len(train), "train_cases": len({r["id"] for r in train}),
            "train_skills": len({r["skill_id"] for r in train}),
            "train_labels": dict(collections.Counter(r["label"] for r in train)),
            "train_build": dict(stats),
            "other_skills": len(skills), "dev_skills": n_dev, "test_skills": n_test,
            "pool_skills": len(skills) - n_dev - n_test,
            "dev_cases": len(dev), "test_cases": len(test),
            "test_cells_short_of_25": short, "pool_cases": n_pool}
    (B.OUT / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
