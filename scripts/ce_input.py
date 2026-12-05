"""Experiment CE-input: does a controlled-English rewrite of the INPUT document change
compaction quality?  Pre-registration: docs/CE_INPUT_PLAN.md.

Three input arms on the same documents and the same frozen pipeline:
  P  the original document
  S  a controlled-English rewrite (S_SYSTEM, one per document, gpt-5.4)
  Q  a free-prose paraphrase of similar length (Q_SYSTEM, one per document, gpt-5.4)
Each input text is compacted by the Addendum E pipeline of scripts/reliability.py
(arm P2g++, 5 samples) with each compaction model, and checked by the free
deterministic arm Rdet2.

  prepare OUT [--limit N] [--set DIR] [--second-model NAME]
                    copy the texts to OUT/sets/P, freeze prompts, jobs, hashes
                    (OUT/frozen.json); no model call, no truth file read
  rewrite OUT       make the S and Q rewrites (model calls, resumable); writes
                    OUT/sets/S and OUT/sets/Q in the layout prepare4 expects
  check OUT         deterministic preservation check (OUT/preservation.json) and
                    blind judge items (OUT/judge); no model call
  compact OUT [--arms P,S,Q] [--models M1,M2]
                    reliability prepare4 + run4 per (input arm, model) into
                    OUT/compact/<arm>/<model>/ (model calls, resumable)
  score OUT         reads truth; reliability score4 per cell, then OUT/metrics.json
                    and OUT/REPORT.md

Model calls go only through skillc.frontend.providers (URL guard) and need
SKILLC_ALLOW_MODEL_CALLS=1 plus the Azure OpenAI environment (see the plan).
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from skill_documents import document  # noqa: E402

from scripts import reliability as R  # noqa: E402
from skillc.frontend.urlguard import assert_clean, scrub  # noqa: E402

EXPERIMENT = "ce-input"
PLAN = "docs/CE_INPUT_PLAN.md"
SET2 = ROOT / "benchmark" / "unified_skills" / "history" / "cloud_session_documents" / "set2"
INPUT_ARMS = ("P", "S", "Q")
REWRITE_ARMS = ("S", "Q")
REWRITE_MODEL = "gpt-5.4"
COMPACT_MODEL = "gpt-5.4"
SECOND_MODEL = "grok-4.3"
CE_ARM, DET_ARM = "P2g++", "Rdet2"
SAMPLES = 5
REWRITE_WORKERS = 4

# ------------------------------------------------------------------ frozen prompts
# Neither prompt names the project, a checker or the purpose of the experiment.

S_SYSTEM = """You rewrite a technical document into controlled technical English.

Follow these rules:
1. Write one instruction per sentence.
2. Use the imperative mood, the active voice and the present tense.
3. Write at most 20 words in each sentence.
4. Use one term for one thing. Use the same term every time.
5. Write each condition as "If <condition>, <instruction>."
6. Start each optional step with "Optional:".
7. Use "must" in each mandatory step.
8. Do not use a pronoun unless its referent is clear.
9. Keep every code block, inline code span, command, file path, identifier and number exactly as written.
10. Keep the frontmatter exactly as written.
11. Keep the section headings and the order of the steps.
12. Add nothing. Remove nothing. Do not explain.
13. Output only the rewritten document."""

Q_SYSTEM = """You rewrite a technical document in your own words.

Follow these rules:
1. Write ordinary, fluent prose in your own words.
2. Keep the rewrite at about the same length as the original.
3. Keep every code block, inline code span, command, file path, identifier and number exactly as written.
4. Keep the frontmatter exactly as written.
5. Keep the section headings and the order of the steps.
6. Add nothing. Remove nothing. Do not explain.
7. Output only the rewritten document."""

SYSTEMS = {"S": S_SYSTEM, "Q": Q_SYSTEM}
USER_PREFIX = ("Rewrite the document between the line <document> and the line "
               "</document>. Output only the rewritten document, without these two "
               "lines.\n\n<document>\n")
USER_SUFFIX = "\n</document>\n"

JUDGE_QUESTION = ("Does text B state every requirement, step, tool, permission and "
                  "condition of text A, and add none?")
JUDGE_README = f"""# Blind fidelity judge (CE-input experiment)

Each file in `items/` holds two texts: `text_a` is an original document, `text_b`
is one rewrite of it. The file name does not say how the rewrite was made.

Question: {JUDGE_QUESTION}

Answer `yes` or `no`. List every difference you found (a requirement, step, tool,
permission or condition that B drops, changes or adds). An empty list goes with `yes`.

Links, domain names and e-mail addresses were replaced by placeholders such as
`[url-1]`, `[host-1]` and `[email-1]`. The same original always has the same
placeholder in A and B. Treat the placeholders as text.

Write the answers to `verdicts.json` in this directory:

    {{"items": {{"c001__k": {{"answer": "yes", "differences": []}},
                "c001__q": {{"answer": "no", "differences": ["B drops step 3"]}}}}}}

The judge must be a model of a different family from the one that wrote the
rewrites. Do not open `key.json`.
"""


# ------------------------------------------------------------------ helpers

def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def rel(p: Path) -> str:
    p = p.resolve()
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)


def lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_text_lf(path: Path, text: str) -> str:
    """Write LF bytes; returns their sha256 (what prepare4 pins)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = lf(text).encode("utf-8")
    path.write_bytes(data)
    return R.sha(data)


def self_hashes() -> dict:
    h = {"scripts/ce_input.py": R.sha(Path(__file__).read_bytes())}
    h.update(R.impl_hashes4())
    return h


def frozen_of(out: Path) -> dict:
    f = R.read_json(out / "frozen.json")
    if f.get("experiment") != EXPERIMENT:
        raise SystemExit(f"{out} is not a {EXPERIMENT} directory")
    return f


# ------------------------------------------------------------------ prepare

def prepare(out: Path, set_dir: Path = SET2, limit: int | None = None,
            second_model: str = SECOND_MODEL) -> None:
    """Freeze everything before any model call.  Reads only cases.json and cases/*.md."""
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    meta = R.read_json(set_dir / "cases.json")
    entries = meta["cases"][:limit] if limit else meta["cases"]
    cases, jobs = [], []
    for c in entries:
        src = document(set_dir, c['case'])
        text = lf(src.read_bytes().decode("utf-8"))
        h = write_text_lf(out / "sets" / "P" / "cases" / f"{c['case']}.md", text)
        if h != c["sha256"]:
            raise ValueError(f"{c['case']}: text sha256 {h} != cases.json {c['sha256']}")
        cases.append({k: c[k] for k in c})
        for arm in REWRITE_ARMS:
            prel = f"rewrite/prompts/{arm}/{c['case']}.json"
            R.write_json(out / prel, {"system": SYSTEMS[arm],
                                      "user": USER_PREFIX + text + USER_SUFFIX})
            jobs.append({"case": c["case"], "arm": arm, "model": REWRITE_MODEL,
                         "prompt": prel, "prompt_sha256": R.sha((out / prel).read_bytes()),
                         "output": f"rewrite/outputs/{arm}/{c['case']}.txt",
                         "source_sha256": h})
    R.write_json(out / "sets" / "P" / "cases.json",
                 {k: v for k, v in meta.items() if k != "cases"} | {"cases": cases,
                                                                    "derived": "P (original)"})
    plan = ROOT / PLAN
    models = [COMPACT_MODEL] + ([second_model] if second_model != COMPACT_MODEL else [])
    R.write_json(out / "frozen.json", {
        "created_utc": now(), "experiment": EXPERIMENT, "plan": PLAN,
        "plan_sha256": R.sha(plan.read_bytes()) if plan.exists() else None,
        "set": rel(set_dir), "truth_dir": rel(set_dir / "truth"), "seed": meta.get("seed"),
        "limit": limit, "cases": [c["case"] for c in cases],
        "input_arms": list(INPUT_ARMS),
        "rewrite": {"model": REWRITE_MODEL, "per_document": 1, "json_mode": False,
                    "system_sha256": {a: R.sha(SYSTEMS[a]) for a in REWRITE_ARMS},
                    "user_prefix_sha256": R.sha(USER_PREFIX),
                    "user_suffix_sha256": R.sha(USER_SUFFIX),
                    "normalisation": "CRLF/CR to LF; one outer ``` fence removed when the "
                                     "original does not start with a fence; echoed "
                                     "<document> marker lines removed; trailing blank "
                                     "lines reduced to one newline",
                    "workers": REWRITE_WORKERS},
        "compaction": {"pipeline": f"scripts/reliability.py {R.EXPERIMENT4} "
                                   "(prepare4/run4/score4)",
                       "arms": [CE_ARM, DET_ARM], "ce_arm": CE_ARM, "det_arm": DET_ARM,
                       "samples": SAMPLES, "models": models},
        "judge_question": JUDGE_QUESTION,
        "rewrite_jobs": jobs, "implementation_sha256": self_hashes()})
    print(f"prepared {len(cases)} documents, {len(jobs)} rewrite jobs, compaction models "
          f"{models} in {out}")


# ------------------------------------------------------------------ rewrite

def normalise(reply: str, original: str) -> tuple[str, list[str]]:
    notes = []
    t = lf(reply).strip("\n")
    lines = t.split("\n")
    if lines and lines[0].strip() == "<document>":
        lines, _ = lines[1:], notes.append("removed <document> line")
    if lines and lines[-1].strip() == "</document>":
        lines, _ = lines[:-1], notes.append("removed </document> line")
    if (len(lines) >= 2 and re.fullmatch(r"```[\w-]*\s*", lines[0])
            and lines[-1].strip() == "```" and not original.lstrip().startswith("```")):
        lines, _ = lines[1:-1], notes.append("removed outer fence")
    return "\n".join(lines).strip("\n") + "\n", notes


def _rewrite_one(out: Path, job: dict, log) -> str:
    o = out / job["output"]
    if o.exists():
        return o.read_text(encoding="utf-8")
    p = R.read_json(out / job["prompt"])
    tag = f"rewrite/{job['arm']}/{job['case']}"
    text, usage, jm, secs = R.call_model(p["system"], p["user"], job["model"], False, log, tag)
    if not text.strip():
        raise ValueError("empty rewrite")
    R.write_json(R.usage_path(out, job["output"]), {
        "model": job["model"], "json_mode": jm, "elapsed_s": secs, "usage": usage,
        "utc": now()})
    o.parent.mkdir(parents=True, exist_ok=True)
    o.write_text(text, encoding="utf-8")
    log(f"{tag}: done {secs}s")
    return text


def rewrite(out: Path, workers: int = REWRITE_WORKERS) -> int:
    out = out.resolve()
    frozen = frozen_of(out)
    for j in frozen["rewrite_jobs"]:
        if R.sha((out / j["prompt"]).read_bytes()) != j["prompt_sha256"]:
            raise ValueError(f"prompt changed: {j['prompt']}")
    log = R.Log(out / "rewrite.log")
    todo = [j for j in frozen["rewrite_jobs"] if not (out / j["output"]).exists()]
    log(f"rewrite: {len(todo)} of {len(frozen['rewrite_jobs'])} jobs pending")
    jobs = [{**j, "sample": 0, "round": 1} for j in todo]
    failed = R._pool(out, jobs, log, "rewrite", workers, _rewrite_one)
    return build_sets(out, frozen, log) + len(failed)


def build_sets(out: Path, frozen: dict, log=print) -> int:
    """OUT/sets/S, OUT/sets/Q: normalised texts and a cases.json with fresh sha256.
    A set is written only when every one of its rewrites exists."""
    pmeta = R.read_json(out / "sets" / "P" / "cases.json")
    by_case = {c["case"]: c for c in pmeta["cases"]}
    missing_total = 0
    for arm in REWRITE_ARMS:
        jobs = [j for j in frozen["rewrite_jobs"] if j["arm"] == arm]
        missing = [j["case"] for j in jobs if not (out / j["output"]).exists()]
        if missing:
            log(f"set {arm} not written: {len(missing)} rewrites missing {missing}")
            missing_total += len(missing)
            continue
        cases, notes = [], {}
        for j in jobs:
            orig = (out / "sets" / "P" / "cases" / f"{j['case']}.md").read_text(encoding="utf-8")
            reply = (out / j["output"]).read_text(encoding="utf-8")
            text, n = normalise(reply, orig)
            h = write_text_lf(out / "sets" / arm / "cases" / f"{j['case']}.md", text)
            if n:
                notes[j["case"]] = n
            cases.append({**by_case[j["case"]], "sha256": h, "derived_from_sha256":
                          j["source_sha256"], "rewrite_arm": arm})
        R.write_json(out / "sets" / arm / "cases.json",
                     {k: v for k, v in pmeta.items() if k not in ("cases", "derived")}
                     | {"derived": f"{arm} rewrite by {REWRITE_MODEL}",
                        "normalisation_notes": notes, "cases": cases})
        log(f"set {arm}: {len(cases)} documents written")
    return missing_total


# ------------------------------------------------------------------ check

FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")
SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")


def frontmatter(text: str) -> str | None:
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end < 0:
        return None
    nl = text.find("\n", end + 4)
    return text[: len(text) if nl < 0 else nl + 1]


def code_parts(text: str) -> tuple[list[str], list[str]]:
    """(fenced block bodies, inline code spans with their backticks) of a Markdown text.
    The frontmatter is excluded (it is checked whole)."""
    fm = frontmatter(text)
    body = text[len(fm):] if fm else text
    blocks, outside, cur, fence = [], [], None, None
    for line in body.split("\n"):
        if fence is None:
            m = FENCE_RE.match(line)
            if m:
                fence, cur = m.group(2), []
            else:
                outside.append(line)
        else:
            s = line.strip()
            if s and set(s) == {fence[0]} and len(s) >= len(fence):
                blocks.append("\n".join(cur))
                fence, cur = None, None
            else:
                cur.append(line)
    if fence is not None:           # unclosed fence: the rest is code
        blocks.append("\n".join(cur))
    spans = [m.group(0) for ln in outside for m in SPAN_RE.finditer(ln)]
    return blocks, spans


def preservation(orig: str, new: str | None) -> dict:
    if new is None:
        return {"pass": False, "reasons": ["rewrite missing"]}
    blocks, spans = code_parts(orig)
    miss_b = [i for i, b in enumerate(blocks) if b.strip() and b not in new]
    uniq = list(dict.fromkeys(spans))
    miss_s = [s for s in uniq if s not in new]
    fo, fn = frontmatter(orig), frontmatter(new)
    fm_ok = fo == fn
    reasons = [f"fenced code block {i + 1} of {len(blocks)} not verbatim" for i in miss_b]
    reasons += [f"inline code span not verbatim: {s[:80]}" for s in miss_s]
    if not fm_ok:
        reasons.append("frontmatter changed" if fo else "frontmatter added")
    wo, wn = len(orig.split()), len(new.split())
    return {"pass": not reasons, "reasons": reasons,
            "code_blocks": len(blocks), "code_blocks_missing": len(miss_b),
            "inline_spans": len(uniq), "inline_spans_missing": len(miss_s),
            "frontmatter_ok": fm_ok,
            "length_ratio_chars": R.rnd(len(new) / max(1, len(orig))),
            "length_ratio_words": R.rnd(wn / max(1, wo))}


def check(out: Path) -> dict:
    out = out.resolve()
    frozen = frozen_of(out)
    res = {}
    for case in frozen["cases"]:
        orig = (out / "sets" / "P" / "cases" / f"{case}.md").read_text(encoding="utf-8")
        res[case] = {}
        for arm in REWRITE_ARMS:
            p = out / "sets" / arm / "cases" / f"{case}.md"
            res[case][arm] = preservation(orig, p.read_text(encoding="utf-8")
                                          if p.exists() else None)
    summ = {arm: {"pass": sum(r[arm]["pass"] for r in res.values()),
                  "fail": sum(not r[arm]["pass"] for r in res.values()),
                  "median_length_ratio_words": _median(
                      [r[arm]["length_ratio_words"] for r in res.values()
                       if "length_ratio_words" in r[arm]])}
            for arm in REWRITE_ARMS}
    summ["both_pass"] = sum(all(r[a]["pass"] for a in REWRITE_ARMS) for r in res.values())
    R.write_json(out / "preservation.json", {"created_utc": now(), "summary": summ,
                                             "cases": res})
    _judge_items(out, frozen)
    print(json.dumps(summ, indent=1))
    return res


def _median(xs: list) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else R.rnd((xs[m - 1] + xs[m]) / 2)


def _judge_items(out: Path, frozen: dict) -> None:
    """Blind items: original (A) and one rewrite (B), arm hidden behind a random letter.
    Texts are scrubbed by the URL guard so no link reaches a judging agent."""
    jd = out / "judge"
    keyf = jd / "key.json"
    key = R.read_json(keyf) if keyf.exists() else {"note": "item -> input arm; do not "
                                                   "show to the judge", "items": {}}
    rng = random.SystemRandom()
    have = {(v["case"], v["arm"]): k for k, v in key["items"].items()}
    for case in frozen["cases"]:
        orig = (out / "sets" / "P" / "cases" / f"{case}.md").read_text(encoding="utf-8")
        for arm in REWRITE_ARMS:
            p = out / "sets" / arm / "cases" / f"{case}.md"
            if not p.exists():
                continue
            item = have.get((case, arm))
            if item is None:
                used = {k.split("__")[1] for k in key["items"] if k.startswith(case + "__")}
                letter = rng.choice([x for x in "abcdefghijklmnopqrstuvwxyz" if x not in used])
                item = f"{case}__{letter}"
                key["items"][item] = {"case": case, "arm": arm}
            a, table = scrub(orig)
            b, table = scrub(p.read_text(encoding="utf-8"), table)
            assert_clean(a)
            assert_clean(b)
            R.write_json(jd / "items" / f"{item}.json",
                         {"item": item, "question": JUDGE_QUESTION,
                          "answers": ["yes", "no"], "text_a": a, "text_b": b})
    R.write_json(keyf, key)
    (jd / "README.md").write_text(JUDGE_README, encoding="utf-8")


# ------------------------------------------------------------------ compact

def cell_dir(out: Path, arm: str, model: str) -> Path:
    return out / "compact" / arm / model


def compact(out: Path, arms: list[str] | None = None, models: list[str] | None = None) -> None:
    out = out.resolve()
    frozen = frozen_of(out)
    comp = frozen["compaction"]
    models = models or comp["models"]
    for m in models:
        if m not in comp["models"]:
            raise SystemExit(f"model {m} is not frozen in frozen.json {comp['models']}")
    for arm in arms or INPUT_ARMS:
        sd = out / "sets" / arm
        if not (sd / "cases.json").exists():
            raise SystemExit(f"set {arm} is not built yet (run rewrite first)")
        for m in models:
            cd = cell_dir(out, arm, m)
            if not (cd / "frozen.json").exists():
                cd.parent.mkdir(parents=True, exist_ok=True)
                R.prepare4(cd, sd, arms=comp["arms"], model=m, exact_samples=comp["samples"])
            print(f"== compact {arm} / {m}")
            R.run4(cd, None, None)


# ------------------------------------------------------------------ score

def majority(vs: list[str]) -> str:
    top, k = Counter(vs).most_common(1)[0]
    return top if k * 2 > len(vs) else "NO_MAJORITY"


def paired_table(x: dict, y: dict) -> dict:
    """Exact McNemar on per-document booleans x[case], y[case] (cases in both)."""
    keys = sorted(set(x) & set(y))
    b = sum(x[k] and not y[k] for k in keys)
    c = sum(not x[k] and y[k] for k in keys)
    return {"documents": len(keys), "both": sum(x[k] and y[k] for k in keys),
            "first_only": b, "second_only": c,
            "neither": sum(not x[k] and not y[k] for k in keys),
            "first_rate": R.rnd(sum(x[k] for k in keys) / len(keys)) if keys else None,
            "second_rate": R.rnd(sum(y[k] for k in keys) / len(keys)) if keys else None,
            "p": R.mcnemar_exact(b, c)}


def _cell_usage(cd: Path, arm: str) -> dict:
    tot = Counter()
    for p in sorted((cd / "outputs" / arm).glob("*.usage.json")):
        u = R.read_json(p)
        tot["calls"] += 1
        tot["seconds"] += float(u.get("elapsed_s") or 0)
        for b in u["usage"]:
            tot["input_tokens"] += int(b.get("input_tokens", 0) or 0) + int(
                b.get("cache_read_input_tokens", 0) or 0)
            tot["output_tokens"] += int(b.get("output_tokens", 0) or 0)
    return dict(tot)


def cell_metrics(rows: list[dict], truth: dict, ns: int, cd: Path) -> tuple[dict, dict]:
    """(metrics, per-document record) of the CE arm in one cell."""
    cases = sorted(truth)
    rs = {(r["case"], r["sample"]): r for r in rows if r["arm"] == CE_ARM}
    lab = {(c, s): (rs[(c, s)]["verdict"] if (c, s) in rs else "MISSING")
           for c in cases for s in range(ns)}
    present = [r for r in rs.values() if not r.get("missing")]
    docs = {}
    for c in cases:
        vs = [lab[(c, s)] for s in range(ns)]
        maj = majority(vs)
        docs[c] = {"verdicts": vs, "complete": "MISSING" not in vs,
                   "unanimous": len(set(vs)) == 1 and vs[0] in ("ACHIEVABLE", "IMPOSSIBLE"),
                   "majority": maj, "majority_correct": maj == truth[c]}
    Rm = {(r["arm"], r["case"], r["sample"]): r for r in rows}
    use = _cell_usage(cd, CE_ARM)
    n = len(cases)
    m = {"documents": n, "samples": ns, "replies": len(present),
         "valid_first": sum(bool(r.get("valid_first")) for r in present),
         "valid_after_retries": sum(bool(r.get("valid_after_retry")) for r in present),
         "valid_final": sum(bool(r.get("valid_final")) for r in present),
         "valid_first_rate": R.rnd(sum(bool(r.get("valid_first")) for r in present)
                                   / len(present)) if present else None,
         "valid_after_retries_rate": R.rnd(sum(bool(r.get("valid_after_retry"))
                                               for r in present) / len(present))
         if present else None,
         "pooled": R.arm_accuracy(lab, truth),
         "majority": R.arm_accuracy({c: d["majority"] for c, d in docs.items()}, truth),
         "majority_correct": sum(d["majority_correct"] for d in docs.values()),
         "unanimous": sum(d["unanimous"] for d in docs.values()),
         "agreement": R._agreement4(Rm, CE_ARM, cases, ns),
         "usage_total": use,
         "per_document": {k: R.rnd(v / n, 1) for k, v in use.items()} if n else {}}
    return m, docs


def _det_metrics(rows: list[dict], truth: dict) -> dict:
    lab = {r["case"]: r["verdict"] for r in rows if r["arm"] == DET_ARM}
    return {"verdicts": dict(Counter(lab.values())), **R.arm_accuracy(lab, truth)}


def _judge_pass(out: Path) -> dict | None:
    vf = out / "judge" / "verdicts.json"
    if not vf.exists():
        return None
    v = R.read_json(vf)
    v = v.get("items", v)
    key = R.read_json(out / "judge" / "key.json")["items"]
    res: dict = {}
    for item, k in key.items():
        ans = str((v.get(item) or {}).get("answer", "")).strip().lower()
        res.setdefault(k["case"], {})[k["arm"]] = ans == "yes"
    return res


def score(out: Path) -> dict:
    out = out.resolve()
    frozen = frozen_of(out)
    truth_dir = ROOT / frozen["truth_dir"]
    truth = {c: R.TRUTH_MAP[R.read_json(truth_dir / f"{c}.json")["verdict"]]
             for c in frozen["cases"]}
    comp = frozen["compaction"]
    cells, docs, det = {}, {}, {}
    for arm in INPUT_ARMS:
        for m in comp["models"]:
            cd = cell_dir(out, arm, m)
            if not (cd / "frozen.json").exists():
                continue
            R.score4(cd, truth_dir=truth_dir)
            rows = R.read_json(cd / "results.json")
            ns = R.read_json(cd / "frozen.json")["arms"][CE_ARM]["samples"]
            cells.setdefault(m, {})[arm], docs.setdefault(m, {})[arm] = \
                cell_metrics(rows, truth, ns, cd)
            d = _det_metrics(rows, truth)
            if arm in det and det[arm]["verdicts"] != d["verdicts"]:
                d["note"] = "differs between model cells (should not happen)"
            det.setdefault(arm, d)
    pres = R.read_json(out / "preservation.json") if (out / "preservation.json").exists() \
        else None
    judge = _judge_pass(out)
    subsets = {"all": set(frozen["cases"])}
    if pres:
        subsets["preserved"] = {c for c, r in pres["cases"].items()
                                if all(r[a]["pass"] for a in REWRITE_ARMS)}
        if judge is not None:
            subsets["preserved_and_judged"] = {
                c for c in subsets["preserved"]
                if all((judge.get(c) or {}).get(a) for a in REWRITE_ARMS)}
    paired = {}
    for m, by_arm in docs.items():
        paired[m] = {}
        for sname, sset in subsets.items():
            paired[m][sname] = {}
            for ind in ("unanimous", "majority_correct"):
                t = {}
                for x, y in (("S", "P"), ("Q", "P"), ("S", "Q")):
                    if x not in by_arm or y not in by_arm:
                        continue
                    keep = [c for c in sset if by_arm[x][c]["complete"]
                            and by_arm[y][c]["complete"]]
                    t[f"{x}_vs_{y}"] = paired_table({c: by_arm[x][c][ind] for c in keep},
                                                    {c: by_arm[y][c][ind] for c in keep})
                    t[f"{x}_vs_{y}"]["excluded_incomplete"] = len(sset) - len(keep)
                paired[m][sname][ind] = t
    rw = {}
    for arm in REWRITE_ARMS:
        tot = Counter()
        for j in frozen["rewrite_jobs"]:
            if j["arm"] != arm:
                continue
            p = R.usage_path(out, j["output"])
            if p.exists():
                u = R.read_json(p)
                tot["calls"] += 1
                tot["seconds"] += float(u.get("elapsed_s") or 0)
                for b in u["usage"]:
                    tot["input_tokens"] += int(b.get("input_tokens", 0) or 0) + int(
                        b.get("cache_read_input_tokens", 0) or 0)
                    tot["output_tokens"] += int(b.get("output_tokens", 0) or 0)
        rw[arm] = dict(tot)
    changed = sorted(f for f, h in self_hashes().items()
                     if frozen["implementation_sha256"].get(f) != h)
    metrics = {"created_utc": now(), "experiment": EXPERIMENT, "plan": PLAN,
               "truth": dict(Counter(truth.values())), "documents": len(truth),
               "implementation_changed_since_prepare": changed,
               "cells": cells, "rdet2": det, "rewrite_usage": rw,
               "preservation": pres["summary"] if pres else None,
               "subsets": {k: len(v) for k, v in subsets.items()},
               "paired": paired,
               "paired_note": "exact two-sided McNemar on per-document indicators; "
                              "first_only = first arm true and second false; documents "
                              "with a missing sample in either arm are excluded",
               "per_document": docs}
    R.write_json(out / "metrics.json", metrics)
    (out / "REPORT.md").write_text(report(metrics), encoding="utf-8")
    print(f"wrote {out / 'metrics.json'} and {out / 'REPORT.md'}")
    return metrics


def _f(x, k=3):
    return "n/a" if x is None else (f"{x:.{k}f}" if isinstance(x, float) else str(x))


def report(m: dict) -> str:
    L = ["# CE-input experiment: report", "",
         f"Documents: {m['documents']} (truth {m['truth']}). Plan: `{m['plan']}`.", ""]
    if m["implementation_changed_since_prepare"]:
        L += [f"Warning: implementation changed since prepare: "
              f"{m['implementation_changed_since_prepare']}", ""]
    if m["preservation"]:
        p = m["preservation"]
        L += ["## Preservation check", "",
              f"S pass {p['S']['pass']}, fail {p['S']['fail']} (median word ratio "
              f"{_f(p['S']['median_length_ratio_words'])}). Q pass {p['Q']['pass']}, fail "
              f"{p['Q']['fail']} (median word ratio {_f(p['Q']['median_length_ratio_words'])})."
              f" Both pass: {p['both_pass']}.", ""]
    L += ["## Rewrite cost (one-off)", "", "| arm | calls | input tokens | output tokens | "
          "seconds |", "|---|---|---|---|---|"]
    for a, u in m["rewrite_usage"].items():
        L.append(f"| {a} | {u.get('calls', 0)} | {u.get('input_tokens', 0)} | "
                 f"{u.get('output_tokens', 0)} | {_f(u.get('seconds'), 1)} |")
    for model, by_arm in m["cells"].items():
        L += ["", f"## Compaction with {model} ({CE_ARM})", "",
              "| input | valid first | valid after retries | decided acc (pooled) | "
              "IMPOSSIBLE recall (pooled) | false refutations (pooled) | majority correct | "
              "majority decided acc | majority recall | majority false ref. | unanimous | "
              "Fleiss kappa | in tok/doc | out tok/doc | s/doc |",
              "|" + "---|" * 15]
        for arm, c in by_arm.items():
            po, mj, pd = c["pooled"], c["majority"], c["per_document"]
            L.append(
                f"| {arm} | {c['valid_first']}/{c['replies']} | {c['valid_after_retries']}/"
                f"{c['replies']} | {_f(po['accuracy_decided'])} | {_f(po['blocked_recall'])} | "
                f"{po['false_refutations']}/{po['achievable_total']} | "
                f"{c['majority_correct']}/{c['documents']} | {_f(mj['accuracy_decided'])} | "
                f"{_f(mj['blocked_recall'])} | {mj['false_refutations']}/"
                f"{mj['achievable_total']} | {c['unanimous']}/{c['documents']} | "
                f"{_f(c['agreement']['fleiss_kappa'])} | {_f(pd.get('input_tokens'), 0)} | "
                f"{_f(pd.get('output_tokens'), 0)} | {_f(pd.get('seconds'), 1)} |")
        for sname, inds in m["paired"].get(model, {}).items():
            L += ["", f"### Paired tests, {model}, documents: {sname} "
                  f"({m['subsets'][sname]})", "",
                  "| indicator | pair | n | both | first only | second only | neither | "
                  "first rate | second rate | p |", "|" + "---|" * 10]
            for ind, tests in inds.items():
                for pair, t in tests.items():
                    L.append(f"| {ind} | {pair} | {t['documents']} | {t['both']} | "
                             f"{t['first_only']} | {t['second_only']} | {t['neither']} | "
                             f"{_f(t['first_rate'])} | {_f(t['second_rate'])} | "
                             f"{_f(t['p'], 4)} |")
    L += ["", f"## {DET_ARM} (deterministic) per input arm", "",
          "| input | decided acc | IMPOSSIBLE recall | false refutations | verdicts |",
          "|---|---|---|---|---|"]
    for arm, d in m["rdet2"].items():
        L.append(f"| {arm} | {_f(d['accuracy_decided'])} | {_f(d['blocked_recall'])} | "
                 f"{d['false_refutations']}/{d['achievable_total']} | {d['verdicts']} |")
    L += ["", "Hypotheses (see the plan): H1 = S_vs_P on `unanimous`; H2 = S_vs_P on "
          "`majority_correct`; H3 = the same test for S_vs_Q. Alpha 0.05 two-sided, no "
          "correction.", ""]
    return "\n".join(L)


# ------------------------------------------------------------------ main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("out", type=Path)
    p.add_argument("--limit", type=int)
    p.add_argument("--set", type=Path, default=SET2)
    p.add_argument("--second-model", default=SECOND_MODEL)
    for name in ("rewrite", "check", "score"):
        sub.add_parser(name).add_argument("out", type=Path)
    c = sub.add_parser("compact")
    c.add_argument("out", type=Path)
    c.add_argument("--arms", default=",".join(INPUT_ARMS))
    c.add_argument("--models", help="comma-separated subset of the frozen models")
    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        sd = a.set if a.set.is_absolute() else ROOT / a.set
        prepare(a.out, sd, a.limit, a.second_model)
    elif a.cmd == "rewrite":
        return 1 if rewrite(a.out) else 0
    elif a.cmd == "check":
        check(a.out)
    elif a.cmd == "compact":
        arms = [x.strip() for x in a.arms.split(",") if x.strip()]
        bad = [x for x in arms if x not in INPUT_ARMS]
        if bad:
            ap.error(f"unknown input arms {bad}")
        compact(a.out, arms, a.models.split(",") if a.models else None)
    else:
        score(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
