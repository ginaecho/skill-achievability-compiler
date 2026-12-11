"""Compare the two compaction modes (joint, staged) on the frozen real-skill tasks.

Cases: every (skill, request, runtime) of `runs/20261106_real_skills/*/frozen.json`,
once each.  The skill text is the frozen one (hash-checked); the request and the
runtime manifest are the frozen ones, unchanged.

Label of a case, decided before any model call here and independent of both modes:
  reachable     the frozen manifest says so, or an executed trial of the earlier study
                ended `verified_goal_achieved` for this task (an existence proof);
  unreachable   the frozen manifest says so and names the barrier;
  unlabelled    neither.

For each model and case both modes decide the same inputs through
`frontend.staged.decide_request`; the verdict then gets the same grounding step
`skillc check` applies.  Nothing is executed: a skill is text and a verdict is
computed by the checker.

    python scripts/compare_compaction_modes.py --list
    SKILLC_ALLOW_MODEL_CALLS=1 python scripts/compare_compaction_modes.py \
        --out runs/<name> --provider claude-code --model claude-opus-5-5 --model claude-sonnet-5
    python scripts/compare_compaction_modes.py --out runs/<name> --summarize

A finished (model, case, mode) record is never rerun; an interrupted run resumes.
Model calls are opt-in (SKILLC_ALLOW_MODEL_CALLS=1) and go through
`frontend.providers`, which scrubs every request of URLs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from skill_documents import document, main_file  # noqa: E402

from skillc.frontend import providers, staged  # noqa: E402
from skillc.frontend.contracts import abstain_ungrounded  # noqa: E402
from skillc.checker import check  # noqa: E402
from skillc.frontend.runtime import Runtime  # noqa: E402

STUDY = ROOT / "runs" / "20261106_real_skills"
SOURCES = ROOT / "benchmark" / "unified_skills" / "skills"
MODES = ("joint", "staged")
SCHEMA = "skillc.compaction_modes/1"


def sha(data: bytes | str) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()


def skill_text(source: dict, index: dict[str, Path]) -> str:
    """The frozen skill text: a file of this checkout with the frozen hash, else the
    git object the manifest names as its origin."""
    want = source["sha256"]
    copy = SOURCES / source["id"] / "SKILL.md"
    if copy.is_file() and sha(copy.read_bytes()) == want:
        return copy.read_text(encoding="utf-8")
    if want in index:
        return index[want].read_text(encoding="utf-8")
    commit, _, path = str(source.get("origin", "")).partition(":")
    if len(commit) == 40 and path:
        done = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{path}"],
                              capture_output=True, check=False)
        if done.returncode == 0 and sha(done.stdout) == want:
            return done.stdout.decode("utf-8")
    raise FileNotFoundError(f"the frozen text of {source['id']} is not on this machine")


def achieved_tasks() -> set[tuple[str, str]]:
    """(run folder, skill id) of every task some executed trial verifiably achieved."""
    out = set()
    for path in STUDY.glob("*/summary*.json"):
        for trial in json.loads(path.read_text(encoding="utf-8")).get("trials", []):
            execution = (trial.get("stages") or {}).get("execution") or {}
            if execution.get("outcome") == "verified_goal_achieved":
                out.add((path.parent.name, trial["source"]))
    return out


CLAUDE_ENV = ROOT / "benchmark" / "unified_skills" / "history" / "cloud_session_documents"
UNIFIED = ROOT / "benchmark" / "unified_skills"
NEW_REQUESTS = UNIFIED / "history" / "container_requests" / "cases.json"
SKILL_ONLY_SEED = 20261205
SUITES = ("real-tasks", "new-requests", "skill-only", "unified", "unified-sample")


def load_skill_only() -> list[dict]:
    """Documents of the blind sets 3 and 4 of `benchmark/unified_skills/history/cloud_session_documents`, decided on their
    own goal (no request): every BLOCKED document and as many ACHIEVABLE ones, drawn
    with a fixed seed.  The label is the annotators' verdict against the declared
    runtime `claude-code-cloud`."""
    import random
    pool: dict[str, list] = {"BLOCKED": [], "ACHIEVABLE": []}
    packaged = json.loads((ROOT / "src" / "skillc" / "data" / "runtimes" /
                           "claude-code-cloud.json").read_text(encoding="utf-8"))
    frozen = json.loads((CLAUDE_ENV / "set4" / "runtime.claude-code-cloud.json")
                        .read_text(encoding="utf-8"))
    for name, runtime in (("set3", packaged), ("set4", frozen)):
        for truth in sorted((CLAUDE_ENV / name / "truth").glob("*.json")):
            verdict = json.loads(truth.read_text(encoding="utf-8"))["verdict"]
            doc = document(CLAUDE_ENV / name, truth.stem)
            pool[verdict].append({
                "key": f"{name}-{truth.stem}", "skill_id": f"{name}-{truth.stem}",
                "skill": doc.read_text(encoding="utf-8"), "request": None, "runtime": runtime,
                "label": "unreachable" if verdict == "BLOCKED" else "reachable",
                "label_basis": f"blind annotation, {name}", "barrier": None,
                "source": {"sha256": sha(doc.read_bytes())}})
    blocked = pool["BLOCKED"]
    achievable = random.Random(SKILL_ONLY_SEED).sample(pool["ACHIEVABLE"], len(blocked))
    return sorted(blocked + achievable, key=lambda c: c["key"])


def load_new_requests() -> list[dict]:
    """The authored requests of `benchmark/unified_skills/history/container_requests/cases.json`: several
    requests per skill of the real-task set, each with that skill's frozen runtime and
    a label fixed by its author before any model call."""
    skills = {}
    for c in load_real_tasks():
        skills.setdefault(c["skill_id"], c)
    out = []
    for entry in json.loads(NEW_REQUESTS.read_text(encoding="utf-8"))["cases"]:
        base = skills[entry["skill_id"]]
        out.append({"key": entry["id"], "skill_id": entry["skill_id"], "skill": base["skill"],
                    "source": base["source"], "request": entry["request"],
                    "runtime": base["runtime"], "label": entry["label"],
                    "label_basis": "authored: " + entry["argument"],
                    "barrier": entry.get("barrier_kind")})
    return sorted(out, key=lambda c: c["key"])


def load_cases(suite: str = "real-tasks") -> list[dict]:
    return {"real-tasks": load_real_tasks, "new-requests": load_new_requests,
            "skill-only": load_skill_only, "unified": load_unified,
            "unified-sample": load_unified_sample}[suite]()


def load_unified() -> list[dict]:
    """`benchmark/unified_skills`: every real skill under every environment of that folder,
    once on its own (no request) and once per request written for it.  A case exists where
    the skill or request has a `reachable` or `unreachable` label in that environment; its
    key ends in `@<environment>`."""
    def read(name):
        return json.loads((UNIFIED / name).read_text(encoding="utf-8"))
    labels = read("labels.json")
    requests: dict[str, list] = {}
    for r in read("requests.json")["requests"]:
        requests.setdefault(r["skill_id"], []).append(r)
    runtimes = {e: read(f"environments/{e}.json") for e in labels["environments"]}
    decided = ("reachable", "unreachable")
    out = []
    for s in read("skills.json")["skills"]:
        text = main_file(s["id"]).read_text(encoding="utf-8")
        own = labels["labels"].get(s["id"], {}).get("by_environment", {})
        for env, runtime in runtimes.items():
            base = {"skill_id": s["id"], "skill": text, "runtime": runtime, "environment": env,
                    "source": {"sha256": s["sha256"], "id": s["id"]}, "barrier": None}
            if own.get(env, {}).get("label") in decided:
                out.append({**base, "key": f"{s['id']}--alone@{env}", "request": None,
                            "label": own[env]["label"], "label_basis": own[env]["basis"]})
            for r in requests.get(s["id"], []):
                given = r["labels"].get(env, {})
                if given.get("label") in decided:
                    out.append({**base, "key": f"{r['id']}@{env}", "request": r["request"],
                                "label": given["label"], "label_basis": given["basis"],
                                "barrier": given.get("barrier_kind")})
    return out


def load_unified_sample(per_cell: int = 25, seed: int = 20261205) -> list[dict]:
    """A balanced draw from the unified benchmark: in each environment, `per_cell` cases for
    each of skill alone reachable, skill alone unreachable, request reachable and request
    unreachable (400 cases with the defaults).  Within a cell every case is a different
    skill.  The draw is fixed by `seed`."""
    import random
    cells: dict[tuple, list] = {}
    for c in load_unified():
        cells.setdefault((c["environment"], c["request"] is None, c["label"]), []).append(c)
    rng = random.Random(seed)
    out = []
    for key in sorted(cells):
        pool = sorted(cells[key], key=lambda c: c["key"])
        rng.shuffle(pool)
        seen, picked = set(), []
        for c in pool:
            if c["skill_id"] not in seen and len(picked) < per_cell:
                seen.add(c["skill_id"])
                picked.append(c)
        out += picked
    return sorted(out, key=lambda c: c["key"])


def load_real_tasks() -> list[dict]:
    achieved = achieved_tasks()
    index: dict[str, Path] = {}
    cases: dict[str, dict] = {}
    for path in sorted(STUDY.glob("*/frozen.json")):
        frozen = json.loads(path.read_text(encoding="utf-8"))
        runtime = frozen["runtime"]
        for case in frozen["cases"]:
            request = case["task_request"]
            key = f"{case['id']}--{sha(request)[:8]}--{sha(json.dumps(runtime, sort_keys=True))[:8]}"
            entry = cases.setdefault(key, {
                "key": key, "skill_id": case["id"], "source": case["skill_source"],
                "request": request, "runtime": runtime, "folders": [], "label": "unlabelled",
                "label_basis": "", "barrier": case.get("barrier_kind")})
            entry["folders"].append(path.parent.name)
            if case.get("reachable") is False:
                entry.update(label="unreachable",
                             label_basis=f"frozen manifest: {case.get('barrier_kind')}")
            elif case.get("reachable") is True:
                entry.update(label="reachable", label_basis="frozen manifest")
            elif entry["label"] == "unlabelled" and (path.parent.name, case["id"]) in achieved:
                entry.update(label="reachable",
                             label_basis="an executed trial verifiably achieved the goal")
    out = sorted(cases.values(), key=lambda c: c["key"])
    for c in out:
        c["skill"] = skill_text(c["source"], index)
    return out


# --------------------------------------------------------------------------
# One record per (model, case, mode)
# --------------------------------------------------------------------------

def _rounds(rounds: list, stage: str) -> list:
    return [{"stage": stage, "kind": r.get("kind", stage), "ok": r["ok"], "error": r["error"],
             "usage": r["usage"], "reply": r["reply"]} for r in rounds or []]


def _tokens(rounds: list) -> dict:
    return staged.token_totals([u for r in rounds for u in r["usage"]])


def decide(case: dict, mode: str, model: str, provider: str, cache: Path,
           version: str | None = None) -> dict:
    record = {"schema": SCHEMA, "case": case["key"], "skill_id": case["skill_id"],
              "label": case["label"], "mode": mode, "model": model, "provider": provider,
              "ce_prompt": version or "default"}
    started = time.monotonic()
    try:
        out = staged.decide_request(case["skill"], case["request"], Runtime.from_dict(case["runtime"]),
                                    mode=mode, model=model, provider=provider, cache_dir=cache,
                                    on_uncovered="fallback", version=version)
    except Exception as e:                                  # the failure is a result, kept
        record.update(error=f"{type(e).__name__}: {e}"[:600],
                      seconds=round(time.monotonic() - started, 1))
        return record
    verdict = abstain_ungrounded(out["verdict"], extracted=set(), pack=out["pack"],
                                 source_text=staged.join_text(case["skill"], case["request"]))
    if out["verdict"].refuted and not verdict.refuted:
        grounding = "refutation withdrawn by the grounding step"
    else:
        grounding = ""
    rounds = []
    if out["skill"] is not None:
        rounds += _rounds(out["skill"]["rounds"], "skill")
    if out["request"] is not None:
        rounds += _rounds(out["request"]["rounds"], "request")
    if out["joint"] is not None:
        rounds += _rounds(out["joint"]["rounds"], "joint")
    record.update(
        error=None, seconds=round(time.monotonic() - started, 1), status=out["status"],
        verdict=verdict.label, reason=verdict.reason, admissible=verdict.admissible,
        protocol=verdict.protocol, detail=verdict.detail[:400],
        verdict_before_grounding=out["verdict"].label, grounding=grounding,
        tokens={"all": out["tokens"],
                **{s: _tokens([r for r in rounds if r["stage"] == s])
                   for s in ("skill", "request", "joint")}},
        skill_pack_cached=bool(out["skill"] and out["skill"]["cached"]),
        skill_pack=out["skill"]["ce_text"] if out["skill"] else None,
        piece=out["piece"].to_dict() if out["piece"] is not None else None,
        uncovered=out["uncovered"],
        joint_pack=out["joint"]["ce_text"] if out["joint"] else None,
        bound_pack=out["pack"], rounds=rounds,
        blocked=dict(out["bound"].blocked) if out.get("bound") is not None else {},
        typed_needs={k: list(v) for k, v in getattr(out["bound"], "typed", {}).items()}
        if out.get("bound") is not None else {})
    return record


def run_skill(cases: list[dict], model: str, provider: str, out: Path,
              version: str | None = None) -> None:
    """Both modes for every request of one skill, in order, so that the staged
    mode's second request of a skill finds the pack the first one stored."""
    folder = out / model
    for case in cases:
        for mode in MODES:
            path = folder / case["key"] / f"{mode}.json"
            if path.is_file():
                continue
            record = decide(case, mode, model, provider, folder / "packs", version)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
            print(f"{model} {case['key'][:58]:58} {mode:6} "
                  f"{record.get('verdict') or record['error'][:60]}", flush=True)


def recompose(out: Path, cases: list[dict]) -> int:
    """Decide every composed staged record again from the replies it already
    holds: same skill pack, same request piece, the current `compose`.  No model
    call.  The first decision is kept in the record under "first_compose"."""
    from skillc.frontend.ce import parse_ce_detailed
    from skillc.frontend.runtime import bind_runtime
    by_key = {c["key"]: c for c in cases}
    changed = 0
    for path in sorted(out.glob("*/*/staged.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        replies = [r["reply"] for r in record.get("rounds", [])
                   if r["stage"] == "request" and r["ok"]]
        if record.get("status") != "composed" or not replies or record["case"] not in by_key:
            continue
        case = by_key[record["case"]]
        parsed = parse_ce_detailed(record["skill_pack"])
        piece = staged.parse_request(staged.extract_request(replies[-1]))
        bound = bind_runtime(staged.compose(parsed.pack, piece),
                             staged.compose_bindings(parsed.bindings, piece),
                             Runtime.from_dict(case["runtime"]))
        raw = check(bound.pack)
        verdict = abstain_ungrounded(raw, extracted=set(), pack=bound.pack,
                                     source_text=staged.join_text(case["skill"], case["request"]))
        first = record.get("first_compose") or {
            k: record[k] for k in ("verdict", "reason", "admissible", "protocol", "detail",
                                   "verdict_before_grounding", "grounding", "bound_pack")}
        new = dict(verdict=verdict.label, reason=verdict.reason, admissible=verdict.admissible,
                   protocol=verdict.protocol, detail=verdict.detail[:400],
                   verdict_before_grounding=raw.label,
                   grounding=("refutation withdrawn by the grounding step"
                              if raw.refuted and not verdict.refuted else ""),
                   bound_pack=bound.pack)
        if any(record[k] != v for k, v in new.items()):
            changed += 1
        record.update(new, first_compose=first)
        path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return changed


def calibrate(model: str, provider: str, out: Path) -> None:
    """Tokens the transport itself adds to a request: one call with a one-character
    system prompt and a one-character user text."""
    path = out / model / "overhead.json"
    if path.is_file():
        return
    with providers.metered() as usage:
        providers.complete(provider, ".", ".", model, 300, json_mode=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(staged.token_totals(usage)) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# Summary
# --------------------------------------------------------------------------

def outcome(record: dict) -> str:
    if record.get("error"):
        return "error"
    if record["verdict"] == "ACHIEVABLE" and not record["admissible"]:
        return "ACHIEVABLE, protocol rejected"
    return record["verdict"]


def mean(values: list) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def summarize(out: Path, cases: list[dict]) -> dict:
    labels = {c["key"]: c["label"] for c in cases}
    skills = {c["key"]: c["skill_id"] for c in cases}
    summary: dict = {"schema": SCHEMA, "cases": len(cases),
                     "labels": {v: list(labels.values()).count(v) for v in sorted(set(labels.values()))},
                     "models": {}}
    for folder in sorted(p for p in out.iterdir() if p.is_dir()):
        records = {m: {} for m in MODES}
        for path in folder.glob("*/*.json"):
            if path.stem in MODES:
                records[path.stem][path.parent.name] = json.loads(path.read_text(encoding="utf-8"))
        overhead = json.loads((folder / "overhead.json").read_text(encoding="utf-8")) \
            if (folder / "overhead.json").is_file() else {"input_tokens": 0}
        model: dict = {"transport_overhead_input_tokens_per_call": overhead["input_tokens"],
                       "modes": {}}
        for mode in MODES:
            done = records[mode]
            table: dict = {}
            for key, record in done.items():
                table.setdefault(labels.get(key, "unlabelled"), {}).setdefault(outcome(record), 0)
                table[labels.get(key, "unlabelled")][outcome(record)] += 1
            ok = [r for r in done.values() if not r.get("error")]
            entry = {"records": len(done), "errors": len(done) - len(ok), "by_label": table,
                     "calls": sum(r["tokens"]["all"]["calls"] for r in ok),
                     "input_tokens": sum(r["tokens"]["all"]["input_tokens"] for r in ok),
                     "output_tokens": sum(r["tokens"]["all"]["output_tokens"] for r in ok)}
            if mode == "joint":
                entry["per_request"] = {
                    "input": mean([r["tokens"]["all"]["input_tokens"] for r in ok]),
                    "output": mean([r["tokens"]["all"]["output_tokens"] for r in ok])}
            else:
                compacted = [r for r in ok if r["tokens"]["skill"]["calls"]]
                asked = [r for r in ok if r["tokens"]["request"]["calls"]]
                fell = [r for r in ok if r["status"] == "fallback"]
                entry.update(
                    status={s: sum(r["status"] == s for r in ok)
                            for s in ("composed", "fallback", "abstained")},
                    skill_pack_reused=sum(r["skill_pack_cached"] for r in ok),
                    skills_compacted=len(compacted),
                    skill_stage_total={
                        "input": sum(r["tokens"]["skill"]["input_tokens"] for r in compacted),
                        "output": sum(r["tokens"]["skill"]["output_tokens"] for r in compacted)},
                    skill_stage_per_skill={
                        "input": mean([r["tokens"]["skill"]["input_tokens"] for r in compacted]),
                        "output": mean([r["tokens"]["skill"]["output_tokens"] for r in compacted])},
                    request_stage_per_request={
                        "input": mean([r["tokens"]["request"]["input_tokens"] for r in asked]),
                        "output": mean([r["tokens"]["request"]["output_tokens"] for r in asked])},
                    fallback_per_fallback={
                        "input": mean([r["tokens"]["joint"]["input_tokens"] for r in fell]),
                        "output": mean([r["tokens"]["joint"]["output_tokens"] for r in fell])})
            model["modes"][mode] = entry
        both = [k for k in records["joint"] if k in records["staged"]
                and not records["joint"][k].get("error") and not records["staged"][k].get("error")]
        model["same_outcome"] = {
            "compared": len(both),
            "same": sum(outcome(records["joint"][k]) == outcome(records["staged"][k]) for k in both),
            "differ": [
                {"case": k, "label": labels.get(k), "joint": outcome(records["joint"][k]),
                 "staged": outcome(records["staged"][k]),
                 "staged_status": records["staged"][k]["status"]}
                for k in sorted(both)
                if outcome(records["joint"][k]) != outcome(records["staged"][k])]}
        summary["models"][folder.name] = model
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--list", action="store_true", help="print the cases and their labels")
    ap.add_argument("--suite", choices=SUITES, default="real-tasks")
    ap.add_argument("--out", type=Path, help="run folder (records are kept and resumed)")
    ap.add_argument("--provider", default="claude-code", choices=providers.PROVIDERS)
    ap.add_argument("--model", action="append", default=[])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--ce-prompt", default=None, metavar="VERSION",
                    help="compaction prompt version (default: the checker's default; "
                         "p2g+t names every Tool's dependencies as typed needs)")
    ap.add_argument("--only", action="append", default=[], metavar="TEXT",
                    help="only cases whose key contains TEXT (repeatable)")
    ap.add_argument("--summarize", action="store_true", help="only rebuild summary.json")
    ap.add_argument("--recompose", action="store_true",
                    help="decide the composed staged records again from their saved replies "
                         "(no model call), then rebuild summary.json")
    args = ap.parse_args()
    cases = load_cases(args.suite)
    if args.only:
        cases = [c for c in cases if any(t in c["key"] for t in args.only)]
    if args.list:
        for c in cases:
            print(f"{c['key']:78} {c['label']:11} {c['label_basis']}")
        print(f"{len(cases)} cases, {len({c['skill_id'] for c in cases})} skills")
        return 0
    if not args.out:
        ap.error("--out is required")
    if args.recompose:
        print(f"recomposed: {recompose(args.out, cases)} records changed")
    elif not args.summarize:
        if not args.model:
            ap.error("give at least one --model")
        providers.require_model_opt_in()
        args.out.mkdir(parents=True, exist_ok=True)
        if args.provider == "copilot":                      # one line per call, beside the records
            import os
            os.environ.setdefault("SKILLC_COPILOT_RECEIPTS",
                                  str((args.out / "copilot_receipts.jsonl").resolve()))
        (args.out / "cases.json").write_text(json.dumps(
            [{k: v for k, v in c.items() if k != "skill"} | {"skill_sha256": c["source"]["sha256"]}
             for c in cases], indent=1) + "\n", encoding="utf-8")
        by_skill: dict[str, list] = {}
        for c in cases:
            by_skill.setdefault(c["skill_id"], []).append(c)
        with ProcessPoolExecutor(max_workers=args.workers) as pool:  # Z3 is not safe across threads
            jobs = [pool.submit(calibrate, m, args.provider, args.out) for m in args.model]
            jobs += [pool.submit(run_skill, group, m, args.provider, args.out, args.ce_prompt)
                     for m in args.model for group in by_skill.values()]
            for job in jobs:
                job.result()
    summary = summarize(args.out, load_cases(args.suite))
    print(json.dumps({m: {k: v for k, v in d.items() if k != "same_outcome"}
                      for m, d in summary["models"].items()}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
