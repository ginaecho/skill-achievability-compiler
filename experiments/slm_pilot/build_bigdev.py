"""Write bigdev.jsonl: every labelled case of the skills in dev.jsonl.

    python build_bigdev.py <repository root> <folder written by build_swap.py>

The 200 cases of dev.jsonl are too few to judge a 3% gate. This set has 1,124
cases of the same 57 skills. It also counts the cases of the test skills that
test.jsonl did not use, per cell: they are the source of a new test sample.
No model is called.
"""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_dataset as B  # noqa: E402  (reads the same two arguments)


def rows(name: str) -> list:
    with open(B.OUT / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def main() -> None:
    skills = {r["skill_id"] for r in rows("dev.jsonl")}
    test = rows("test.jsonl")
    test_skills, used = {r["skill_id"] for r in test}, {r["id"] for r in test}
    n, left = 0, collections.defaultdict(list)
    with open(B.OUT / "bigdev.jsonl", "w", encoding="utf-8") as f:
        for c in sorted(B.M.load_unified(), key=lambda c: c["key"]):
            if c["skill_id"] in skills:
                row = B.example(c, None, None, full=False)
                row["barrier"] = c.get("barrier")
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                n += 1
            elif c["skill_id"] in test_skills and c["key"] not in used:
                left["alone" if c["request"] is None else "request", c["label"]].append(c["skill_id"])
    print("bigdev cases", n, "skills", len(skills))
    for key, ids in sorted(left.items()):
        print("unused test-skill cases", key, len(ids), "cases of", len(set(ids)), "skills")


if __name__ == "__main__":
    main()
