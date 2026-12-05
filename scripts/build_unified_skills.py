#!/usr/bin/env python3
"""Build `benchmark/unified_skills`: one list of real public skill and agent files,
one runtime, and for every skill the same kinds of case.

Sources, both already in this repository:
  * `benchmark/unified_skills/sources/cloud_session_documents/set3` and `set4`: 200 files with an annotated verdict for the
    file on its own against the `claude-code-cloud` runtime;
  * the 21 skills of the real-skill tasks (`runs/20261106_real_skills`), 5 of which are
    also among the 200.

    python3 scripts/build_unified_skills.py            # skills.json, skills/, skill_labels.json
    python3 scripts/build_unified_skills.py --stage DIR  # link-free copies for authoring
    python3 scripts/build_unified_skills.py --merge DIR  # authored JSON files -> requests.json, labels

Nothing here calls a model.  Skill files are data: read as text, never executed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

OUT = ROOT / "benchmark" / "unified_skills"
ENV = ROOT / "benchmark" / "unified_skills" / "sources" / "cloud_session_documents"
KINDS = ("network", "credential", "host-tool", "platform", "hardware", "connector", "other")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dump(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def collect() -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    skills, texts, labels = [], {}, {}
    for name in ("set3", "set4"):
        for e in json.loads((ENV / name / "cases.json").read_text(encoding="utf-8"))["cases"]:
            text = (ENV / name / "cases" / f"{e['case']}.md").read_bytes().decode("utf-8")
            text = text.replace("\r\n", "\n")
            truth = json.loads((ENV / name / "truth" / f"{e['case']}.json")
                               .read_text(encoding="utf-8"))
            skills.append({"id": e["id"], "kind": e["kind"],
                           "repository": e["repo_url"].split("github.com/")[-1],
                           "commit": e["commit"],
                           "path_in_repo": e["path_in_repo"].replace("\\", "/"),
                           "license": e["license"], "taken_from": f"sources/cloud_session_documents/{name}/{e['case']}"})
            texts[e["id"]] = text
            labels[e["id"]] = {
                "label": "unreachable" if truth["verdict"] == "BLOCKED" else "reachable",
                "primary_task": truth["primary_task"], "blocking": truth["blocking"],
                "basis": f"blind annotation of sources/cloud_session_documents/{name}/{e['case']}"}
    import compare_compaction_modes as C
    have = {s["id"].lower() for s in skills}
    seen = set()
    for c in C.load_real_tasks():
        src = c["source"]
        if src["id"].lower() in have or src["id"] in seen:
            continue
        seen.add(src["id"])
        skills.append({"id": src["id"], "kind": "skill", "repository": src["repository"],
                       "commit": src["commit"], "path_in_repo": src["path_in_repo"],
                       "license": src["license"], "taken_from": "sources/skill_packages (real-skill tasks)"})
        texts[src["id"]] = c["skill"].replace("\r\n", "\n")
    skills.sort(key=lambda s: s["id"].lower())
    for s in skills:
        s["sha256"] = sha(texts[s["id"]].encode("utf-8"))
    return skills, texts, labels


def build() -> None:
    skills, texts, labels = collect()
    (OUT / "skills").mkdir(parents=True, exist_ok=True)
    for s in skills:
        (OUT / "skills" / f"{s['id']}.md").write_bytes(texts[s["id"]].encode("utf-8"))
    runtime = json.loads((ENV / "set4" / "runtime.claude-code-cloud.json").read_text(encoding="utf-8"))
    dump(OUT / "runtime.json", runtime)
    dump(OUT / "skills.json", {"schema": "skillc.unified_skills/1", "skills": skills})
    path = OUT / "skill_labels.json"
    old = json.loads(path.read_text(encoding="utf-8"))["labels"] if path.is_file() else {}
    dump(path, {"schema": "skillc.unified_skill_labels/1", "labels": {**old, **labels}})
    print(f"{len(skills)} skills, {len(labels)} with a label for the skill alone, "
          f"{len(skills) - len({**old, **labels})} without")


def stage(folder: Path, size: int) -> None:
    """Link-free copies of every skill and of the runtime, in batches, for authoring agents."""
    from skillc.frontend.urlguard import assert_clean, scrub
    skills = json.loads((OUT / "skills.json").read_text(encoding="utf-8"))["skills"]
    folder.mkdir(parents=True, exist_ok=True)
    clean, _ = scrub((OUT / "runtime.json").read_text(encoding="utf-8"))
    assert_clean(clean)
    (folder / "runtime.json").write_text(clean, encoding="utf-8")
    batches = [skills[i:i + size] for i in range(0, len(skills), size)]
    for n, batch in enumerate(batches):
        d = folder / f"batch{n:02d}"
        d.mkdir(exist_ok=True)
        for s in batch:
            text, _ = scrub((OUT / "skills" / f"{s['id']}.md").read_text(encoding="utf-8"))
            assert_clean(text)
            (d / f"{s['id']}.md").write_text(text, encoding="utf-8")
    print(f"{len(batches)} batches in {folder}")


def merge(folder: Path) -> None:
    skills = {s["id"] for s in json.loads((OUT / "skills.json").read_text(encoding="utf-8"))["skills"]}
    requests, problems = [], []
    lpath = OUT / "skill_labels.json"
    labels = json.loads(lpath.read_text(encoding="utf-8"))["labels"]
    for path in sorted(folder.glob("out_*.json")):
        for entry in json.loads(path.read_text(encoding="utf-8")):
            sid = entry.get("skill_id")
            if sid not in skills:
                problems.append(f"{path.name}: unknown skill {sid!r}")
                continue
            if "skill_alone" in entry and sid not in labels:
                a = entry["skill_alone"]
                labels[sid] = {"label": a["label"], "primary_task": a["primary_task"],
                               "blocking": a.get("blocking", []),
                               "basis": "blind annotation for the unified set, 2026-12-05"}
            got = {"reachable": [], "unreachable": []}
            for r in entry.get("requests", []):
                if r.get("label") in got and r.get("request") and r.get("argument"):
                    got[r["label"]].append(r)
            if len(got["reachable"]) != 2 or len(got["unreachable"]) != 2:
                problems.append(f"{path.name}: {sid} has {len(got['reachable'])} reachable and "
                                f"{len(got['unreachable'])} unreachable requests")
                continue
            for tag, rs in (("re", got["reachable"]), ("un", got["unreachable"])):
                for i, r in enumerate(rs, 1):
                    requests.append({"id": f"{sid}--{tag}{i}", "skill_id": sid, "label": r["label"],
                                     "barrier_kind": r.get("barrier_kind") if tag == "un" else None,
                                     "request": r["request"].strip(), "argument": r["argument"].strip()})
    requests.sort(key=lambda r: r["id"].lower())
    dump(OUT / "requests.json", {"schema": "skillc.unified_requests/1", "requests": requests})
    dump(lpath, {"schema": "skillc.unified_skill_labels/1", "labels": dict(sorted(labels.items()))})
    done = {r["skill_id"] for r in requests}
    print(f"{len(requests)} requests for {len(done)} skills; {len(skills - done)} skills without; "
          f"{len(skills - set(labels))} skills without a label for the skill alone")
    for p in problems:
        print("  problem:", p)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--stage", type=Path)
    ap.add_argument("--batch", type=int, default=12)
    ap.add_argument("--merge", type=Path)
    args = ap.parse_args()
    if args.stage:
        stage(args.stage, args.batch)
    elif args.merge:
        merge(args.merge)
    else:
        build()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
