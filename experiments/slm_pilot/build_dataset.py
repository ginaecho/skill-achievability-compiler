"""Build the pilot dataset for the small-model compaction experiment.

Run from the repository root with skillc installed. No model is called.

    python build_dataset.py <repository root> <output folder>

What it writes:
  train.jsonl  worked examples: a stored teacher pack that, decided again by the
               current binder and checker, gives the labelled outcome
  dev.jsonl    labelled cases of the development skills (no teacher pack needed)
  envs.json    the four environment manifests
  meta.json    counts and the split

PILOT ONLY. The examples come from the 400-case sample of 2026-12-05, which is
the frozen test set of the full plan. The split here is by skill inside that
sample, so an adapter trained on this file must be thrown away before the final
evaluation.

Every text a model will read is scrubbed with skillc.frontend.urlguard: links,
hosts and e-mail addresses become placeholders. The table that restores them is
kept beside each example and is never shown to the model.
"""
import collections
import json
import random
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2])
sys.path.insert(0, str(ROOT / "scripts"))

import compare_compaction_modes as M  # noqa: E402
from skillc.checker import check  # noqa: E402
from skillc.frontend import staged, urlguard  # noqa: E402
from skillc.frontend.ce import parse_ce_detailed  # noqa: E402
from skillc.frontend.contracts import abstain_ungrounded  # noqa: E402
from skillc.frontend.prompts import ce_runtime_messages  # noqa: E402
from skillc.frontend.runtime import Runtime, bind_runtime  # noqa: E402

RUN = ROOT / "runs" / "20261206_unified_sample_typed_needs"
VERSION = "p2g+t"
SEED = 20261213
DEV_SHARE = 0.2
DEV_CAP = 200

SHORT_SYSTEM = (
    "Write the CE document (version p2g+t) for the text. Name what each Tool needs "
    "as `kind:name`. Reply with one ```ce block and nothing else.\n"
    "Runtime `{name}`. Tools allowed after 'via': {tools}.\n")


def short_system(rt: Runtime) -> str:
    return SHORT_SYSTEM.format(name=rt.name, tools=", ".join(f"`{t}`" for t in rt.all_tools))


def admitted(ce_text: str, case: dict) -> bool:
    rt = Runtime.from_dict(case["runtime"])
    parsed = parse_ce_detailed(ce_text)
    bound = bind_runtime(parsed.pack, parsed.bindings, rt, prune=False)
    v = abstain_ungrounded(check(bound.pack), extracted=set(), pack=bound.pack,
                           source_text=staged.join_text(case["skill"], case["request"]))
    return v.label == "ACHIEVABLE" and v.admissible


def example(case: dict, target: str | None, teacher: str | None, full: bool) -> dict:
    rt = Runtime.from_dict(case["runtime"])
    source = staged.join_text(case["skill"], case["request"])
    full_system, user = ce_runtime_messages(source, rt, version=VERSION)
    table: dict = {}
    user_s, _ = urlguard.scrub(user, table)
    short_s, _ = urlguard.scrub(short_system(rt), table)
    row = {"id": case["key"], "skill_id": case["skill_id"], "env": case["environment"],
           "label": case["label"], "has_request": case["request"] is not None,
           "short_system": short_s, "user": user_s, "source_text": source}
    if full:
        row["full_system"] = urlguard.scrub(full_system, table)[0]
    if target is not None:
        row["target"] = "```ce\n" + urlguard.scrub(target.strip("\n"), table)[0] + "\n```"
        row["teacher"] = teacher
    row["table"] = table
    for key in ("short_system", "user", "full_system", "target"):
        if key in row:
            urlguard.assert_clean(row[key])
    return row


def main() -> None:
    sample = {c["key"]: c for c in M.load_unified_sample()}
    skills = sorted({c["skill_id"] for c in sample.values()})
    rng = random.Random(SEED)
    rng.shuffle(skills)
    dev_skills = set(skills[:round(DEV_SHARE * len(skills))])

    train, seen, stats = [], set(), collections.Counter()
    for path in sorted(RUN.glob("*/*/joint.json")):
        rec = json.loads(path.read_text())
        case = sample.get(rec.get("case"))
        if case is None or rec.get("error") or not rec.get("joint_pack"):
            stats["skipped: error or no pack"] += 1
            continue
        if case["skill_id"] in dev_skills:
            stats["skipped: development skill"] += 1
            continue
        try:
            ok = admitted(rec["joint_pack"], case) == (case["label"] == "reachable")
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
        train.append(example(case, rec["joint_pack"], rec["model"], full=False))
        stats["train examples"] += 1

    cells = collections.defaultdict(list)
    for c in M.load_unified():
        if c["skill_id"] in dev_skills:
            cells[(c["request"] is not None, c["label"])].append(c)
    dev = []
    for key in sorted(cells):
        pool = sorted(cells[key], key=lambda c: c["key"])
        rng.shuffle(pool)
        dev += pool[:DEV_CAP // 4]
    dev = [example(c, None, None, full=True) for c in sorted(dev, key=lambda c: c["key"])]

    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train.jsonl", train), ("dev.jsonl", dev)):
        (OUT / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                encoding="utf-8")
    envs = {e: json.loads((M.UNIFIED / "environments" / f"{e}.json").read_text())
            for e in sorted({r["env"] for r in train + dev})}
    (OUT / "envs.json").write_text(json.dumps(envs, indent=1), encoding="utf-8")
    meta = {"pilot_only": True, "prompt_version": VERSION, "seed": SEED,
            "sample_skills": len(skills), "dev_skills": len(dev_skills),
            "train_examples": len(train),
            "train_cases": len({r["id"] for r in train}),
            "train_labels": dict(collections.Counter(r["label"] for r in train)),
            "dev_cases": len(dev),
            "dev_cells": {f"{'request' if k[0] else 'alone'}/{k[1]}": min(len(v), DEV_CAP // 4)
                          for k, v in sorted(cells.items())},
            "build": dict(stats)}
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
