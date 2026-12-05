#!/usr/bin/env python3
"""Build `benchmark/unified_skills`: every real public skill and agent file in one folder,
the environments they are checked under, and one label per skill and environment.

Layout it writes (see the folder's README.md):
  skills/<id>/SKILL.md | AGENT.md   the file, plus support files where the source had them
  skills.json                       where each skill comes from
  environments/<name>.json          the environments (test conditions)
  labels.json                       skill alone: one label per skill and environment
  requests.json                     requests per skill: one label per request and environment

    python3 scripts/build_unified_skills.py              # skills.json, environments/, labels.json
    python3 scripts/build_unified_skills.py --stage DIR  # link-free work folders for annotators
    python3 scripts/build_unified_skills.py --merge DIR  # annotators' JSON files -> labels, requests

Nothing here calls a model.  Skill files are data: read as text, never executed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

OUT = ROOT / "benchmark" / "unified_skills"
SKILLS = OUT / "skills"
DOCS = OUT / "history" / "cloud_session_documents"
PACKAGES = OUT / "history" / "skill_packages"
EXECUTION = ROOT / "runs" / "20261031_real2" / "case_outcomes.json"
PACKAGED = ROOT / "src" / "skillc" / "data" / "runtimes"
ENVIRONMENTS = ("claude-code-cloud", "developer-sandbox", "offline-workstation", "office-assistant")
CLOUD = ENVIRONMENTS[0]
KINDS = ("network", "credential", "host-tool", "platform", "hardware", "connector", "other")
ON_HOLD = OUT / "on_hold.json"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dump(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main_name(folder: Path) -> str:
    return "SKILL.md" if (folder / "SKILL.md").is_file() else "AGENT.md"


def collect() -> tuple[list[dict], dict[str, dict]]:
    """Every skill with its origin, and the labels that earlier work already established."""
    skills, labels = [], {}

    def label(sid, env, value, basis, blocking=None, task=None):
        entry = labels.setdefault(sid, {"primary_task": None, "by_environment": {}})
        if task and not entry["primary_task"]:
            entry["primary_task"] = task
        entry["by_environment"][env] = {"label": value, "blocking": blocking or [], "basis": basis}

    for n, sub in enumerate(("", "set2", "set3", "set4"), 1):
        for e in load(DOCS / sub / "cases.json")["cases"]:
            truth = load(DOCS / sub / "truth" / f"{e['case']}.json")
            skills.append({"id": e["id"], "kind": e["kind"],
                           "repository": e["repo_url"].split("github.com/")[-1],
                           "commit": e["commit"],
                           "path_in_repo": e["path_in_repo"].replace("\\", "/"),
                           "license": e["license"],
                           "first_used_in": f"document set {n}, case {e['case']}"})
            label(e["id"], CLOUD, "unreachable" if truth["verdict"] == "BLOCKED" else "reachable",
                  f"annotation with probes in a live cloud session (document set {n})",
                  truth["blocking"], truth["primary_task"])
    ran = {c["skill"]: c for c in load(EXECUTION)} if EXECUTION.is_file() else {}
    word = {"achieved": "reachable", "blocked": "unreachable", "inconclusive": "inconclusive"}
    for e in load(PACKAGES / "cases.json")["cases"]:
        skills.append({"id": e["id"], "kind": e["kind"],
                       "repository": e["repo_url"].split("github.com/")[-1],
                       "commit": e["commit"], "path_in_repo": e["path_in_repo"],
                       "license": e["license"], "first_used_in": "package set (with support files)"})
        c = ran.get(e["id"])
        if c:
            main = c["labels"]["main"]
            label(e["id"], c["runtime"], word[main["label"]],
                  "blind execution by an agent, three repeats (runs/20261031_real2)",
                  [main["reason"]] if main.get("reason") else [])
    import compare_compaction_modes as C
    have = {s["id"].lower() for s in skills}
    for c in C.load_real_tasks():
        src = c["source"]
        if src["id"].lower() in have:
            continue
        have.add(src["id"].lower())
        folder = SKILLS / src["id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_bytes(c["skill"].replace("\r\n", "\n").encode("utf-8"))
        skills.append({"id": src["id"], "kind": "skill", "repository": src["repository"],
                       "commit": src["commit"], "path_in_repo": src["path_in_repo"],
                       "license": src["license"], "first_used_in": "real-skill tasks"})
    skills.sort(key=lambda s: s["id"].lower())
    for s in skills:
        folder = SKILLS / s["id"]
        s["file"] = main_name(folder)
        s["sha256"] = sha((folder / s["file"]).read_bytes())
        s["support_files"] = sum(1 for p in folder.rglob("*") if p.is_file()) - 1
    return skills, labels


def build() -> None:
    skills, labels = collect()
    (OUT / "environments").mkdir(exist_ok=True)
    for name in ENVIRONMENTS:
        (OUT / "environments" / f"{name}.json").write_bytes((PACKAGED / f"{name}.json").read_bytes())
    path = OUT / "labels.json"
    if path.is_file():                      # keep judgements merged earlier; sources win
        for sid, old in load(path)["labels"].items():
            entry = labels.setdefault(sid, {"primary_task": None, "by_environment": {}})
            entry["primary_task"] = entry["primary_task"] or old.get("primary_task")
            for env, value in old["by_environment"].items():
                entry["by_environment"].setdefault(env, value)
    dump(OUT / "skills.json", {"schema": "skillc.unified_skills/2", "skills": skills})
    dump(path, {"schema": "skillc.unified_labels/2", "environments": list(ENVIRONMENTS),
                "labels": dict(sorted(labels.items(), key=lambda kv: kv[0].lower()))})
    report()


def report() -> None:
    from collections import Counter
    skills = load(OUT / "skills.json")["skills"]
    labels = load(OUT / "labels.json")["labels"]
    requests = load(OUT / "requests.json")["requests"]
    print(f"{len(skills)} skills; {len(requests)} requests for "
          f"{len({r['skill_id'] for r in requests})} skills")
    for env in ENVIRONMENTS:
        alone = Counter(labels.get(s["id"], {}).get("by_environment", {}).get(env, {})
                        .get("label", "no label yet") for s in skills)
        req = Counter(r["labels"].get(env, {}).get("label", "no label yet") for r in requests)
        print(f"  {env:20s} skill alone {dict(alone)}; requests {dict(req)}")


def on_hold() -> set[str]:
    return set(load(ON_HOLD)["skills"]) if ON_HOLD.is_file() else set()


def stage(folder: Path, size: int) -> None:
    """Link-free work folders for independent annotators: the environments, the brief, and
    batches of skill files with `tasks.json`.  No existing label is shown."""
    from skillc.frontend.urlguard import assert_clean, scrub

    def clean(text: str) -> str:
        out, _ = scrub(text)
        assert_clean(out)
        return out

    skills = [s for s in load(OUT / "skills.json")["skills"] if s["id"] not in on_hold()]
    requests: dict[str, list] = {}
    for r in load(OUT / "requests.json")["requests"]:
        requests.setdefault(r["skill_id"], []).append({"id": r["id"], "request": r["request"]})
    (folder / "environments").mkdir(parents=True, exist_ok=True)
    for name in ENVIRONMENTS:
        text = clean((OUT / "environments" / f"{name}.json").read_text(encoding="utf-8"))
        (folder / "environments" / f"{name}.json").write_text(text, encoding="utf-8")
    (folder / "BRIEF.md").write_text(clean((OUT / "ANNOTATION_BRIEF.md").read_text(encoding="utf-8")),
                                     encoding="utf-8")
    batches = [skills[i:i + size] for i in range(0, len(skills), size)]
    for n, batch in enumerate(batches):
        d = folder / f"batch{n:02d}"
        d.mkdir(exist_ok=True)
        tasks = []
        for s in batch:
            src = SKILLS / s["id"]
            (d / f"{s['id']}.md").write_text(
                clean((src / s["file"]).read_text(encoding="utf-8", errors="replace")),
                encoding="utf-8")
            support = sorted(p.relative_to(src).as_posix() for p in src.rglob("*")
                             if p.is_file() and p.name != s["file"])
            tasks.append({"skill_id": s["id"], "kind": s["kind"],
                          "support_files": [clean(x) for x in support][:60],
                          "requests": requests.get(s["id"], []),
                          "write_requests": s["id"] not in requests})
        (d / "tasks.json").write_text(clean(json.dumps(tasks, indent=1, ensure_ascii=False)),
                                      encoding="utf-8")
    print(f"{len(batches)} batches of up to {size} skills in {folder}")


BASIS = "judgement of one independent annotator from the description of the environment"


def merge(folder: Path) -> None:
    """Take the annotators' files.  A label that earlier work established is kept; the
    annotator's label for the same cell is only counted as agreement or disagreement."""
    known = {s["id"] for s in load(OUT / "skills.json")["skills"]}
    book = load(OUT / "labels.json")
    labels = book["labels"]
    requests = load(OUT / "requests.json")["requests"]
    by_id = {r["id"]: r for r in requests}
    problems, agree = [], {"alone": [0, 0], "request": [0, 0]}
    disagreements = []
    ok = ("reachable", "unreachable")

    def cell(kind, key, env, have, got):
        same = have["label"] == got["label"]
        agree[kind][0 if same else 1] += 1
        if not same:
            disagreements.append({"case": key, "environment": env, "kept": have["label"],
                                  "kept_basis": have["basis"], "annotator": got["label"]})

    for path in sorted(folder.glob("out_*.json")):
        for entry in load(path):
            sid = entry.get("skill_id")
            if sid not in known:
                problems.append(f"{path.name}: unknown skill {sid!r}")
                continue
            # A web address or an e-mail is refused.  Names that only look like a host to the
            # guard (a file such as Dockerfile.build, the product name ASP.NET) are accepted:
            # the guard still replaces them by a placeholder in any request sent to a model.
            if re.search(r"https?://|www\.|[\w.-]+@[\w-]+\.\w", json.dumps(entry)):
                problems.append(f"{path.name}: {sid} contains a link")
                continue
            own = labels.setdefault(sid, {"primary_task": None, "by_environment": {}})
            own["primary_task"] = own["primary_task"] or entry.get("primary_task")
            for env in ENVIRONMENTS:
                got = (entry.get("alone") or {}).get(env) or {}
                if got.get("label") not in ok:
                    problems.append(f"{path.name}: {sid} alone has no label in {env}")
                    continue
                have = own["by_environment"].get(env)
                if have and not have["basis"].startswith(BASIS):
                    if have["label"] in ok:
                        cell("alone", sid, env, have, got)
                    continue
                own["by_environment"][env] = {"label": got["label"],
                                              "blocking": got.get("blocking") or [],
                                              "basis": BASIS}
            new = [r for r in entry.get("requests", []) if str(r.get("id", "")).startswith("new")]
            if new and not any(r["skill_id"] == sid for r in requests):
                cloud = [(r.get("labels") or {}).get(CLOUD, {}).get("label") for r in new]
                if sorted(cloud) != ["reachable"] * 2 + ["unreachable"] * 2 or \
                        not all(r.get("request") for r in new):
                    problems.append(f"{path.name}: {sid} new requests are not two reachable and "
                                    f"two unreachable in {CLOUD}: {cloud}")
                    new = []
                count = {"reachable": 0, "unreachable": 0}
                for r in new:
                    tag = r["labels"][CLOUD]["label"]
                    count[tag] += 1
                    rid = f"{sid}--{'re' if tag == 'reachable' else 'un'}{count[tag]}"
                    by_id[rid] = {"id": rid, "skill_id": sid, "request": r["request"].strip(),
                                  "written_for": CLOUD, "labels": {}}
                    requests.append(by_id[rid])
                    r["id"] = rid
            for r in entry.get("requests", []):
                target = by_id.get(r.get("id"))
                if target is None or target["skill_id"] != sid:
                    if not str(r.get("id", "")).startswith("new"):
                        problems.append(f"{path.name}: {sid} unknown request {r.get('id')!r}")
                    continue
                for env in ENVIRONMENTS:
                    got = (r.get("labels") or {}).get(env) or {}
                    if got.get("label") not in ok:
                        problems.append(f"{path.name}: {r['id']} has no label in {env}")
                        continue
                    have = target["labels"].get(env)
                    if have and not have["basis"].startswith(BASIS):
                        cell("request", r["id"], env, have, got)
                        continue
                    target["labels"][env] = {
                        "label": got["label"],
                        "barrier_kind": got.get("barrier_kind") if got["label"] == "unreachable" else None,
                        "argument": (got.get("argument") or "").strip(), "basis": BASIS}
    requests.sort(key=lambda r: r["id"].lower())
    dump(OUT / "requests.json", {"schema": "skillc.unified_requests/2", "requests": requests})
    dump(OUT / "labels.json", {**book, "labels": dict(sorted(labels.items(),
                                                           key=lambda kv: kv[0].lower()))})
    dump(OUT / "label_agreement.json", {
        "what": "Cells that already had a label from earlier work, labelled again by an "
                "independent annotator who did not see it.  The earlier label is kept.",
        "skill_alone": {"agree": agree["alone"][0], "disagree": agree["alone"][1]},
        "requests": {"agree": agree["request"][0], "disagree": agree["request"][1]},
        "disagreements": disagreements})
    report()
    print(f"agreement on cells that already had a label: skill alone {agree['alone']}, "
          f"requests {agree['request']} (agree, disagree)")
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
