"""Evaluate the question front end against a plain model on a question set.

    python scripts/question_eval.py --set benchmark/questions/dev.json [--out DIR] [--repeats N]

For each item and repeat: the baseline (the question alone, ending with "ANSWER: ...") and the
front end (`question_frontend.answer_question`), both on the same model. Both see the
`question` field only; the key fields (`answer`, `purpose`, `cue_option`, `hidden_requirement`,
`by_purpose`) are used only to grade. Failures count as wrong, never dropped. Writes
`results.json` and `REPORT.md` to DIR (default `runs/<UTC stamp>_question_frontend/`).

Model calls need SKILLC_ALLOW_MODEL_CALLS=1 and AZURE_OPENAI_ENDPOINT set by the caller.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import question_frontend as qf  # noqa: E402

SCHEMA = "skillc.questions/1"
KINDS = ("trap", "control", "depends")


def load_set(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        if data.get("schema") not in (None, SCHEMA):
            raise ValueError(f"{path}: schema is not {SCHEMA}")
        items = data.get("items") or data.get("questions") or []
    else:
        items = data
    for it in items:
        for key in ("id", "kind", "question", "options", "answer"):
            if key not in it:
                raise ValueError(f"{path}: item {it.get('id')!r} has no {key!r}")
        it["options"] = [o if isinstance(o, str) else str(o.get("text") or o.get("id"))
                         for o in it["options"]]
    return items


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def match_option(answer: str, options: list[str]) -> str:
    """An arm's answer as one of the item's options, "depends", or "other"."""
    a = _norm(answer)
    if not a or a in ("parse error", "error"):
        return "parse_error"
    if a in ("depends", "it depends") or a.startswith("depends"):
        return "depends"
    exact = [o for o in options if _norm(o) == a]
    if exact:
        return exact[0]
    words = set(a.split())
    hits = [o for o in options if set(_norm(o).split()) <= words or _norm(o) in a]
    if len(hits) == 1:
        return hits[0]
    starts = [o for o in options if a.startswith(_norm(o)) or _norm(o).startswith(a)]
    return starts[0] if len(starts) == 1 else "other"


def frontend_answer(res: dict, options: list[str]) -> str:
    """The front end's answer (an option id of its own) as one of the item's options."""
    a = res.get("answer", "error")
    if a in ("depends", "error"):
        return "depends" if a == "depends" else "parse_error"
    if a in ("equivalent", "none"):
        return a
    text = {o["id"]: o["text"] for o in res.get("options", [])}
    for cand in (a, text.get(a, "")):
        m = match_option(cand, options)
        if m not in ("other", "parse_error"):
            return m
    return "other"


def cue_refuted(res: dict, item: dict) -> bool | None:
    """Trap items: did the world model of the first purpose contain the hidden requirement,
    judged mechanically: the cued option is refuted (not achievable) there."""
    if item.get("kind") != "trap" or not item.get("cue_option") or not res.get("purposes"):
        return None
    first = res["table"].get(res["purposes"][0]) or {}
    ids = {o["id"]: o["text"] for o in res.get("options", [])}
    for oid, cell in first.items():
        if match_option(ids.get(oid, oid), [item["cue_option"]]) == item["cue_option"] or \
                match_option(oid, [item["cue_option"]]) == item["cue_option"]:
            return cell["verdict"] == "IMPOSSIBLE"
    return False


def run_item(item: dict, model: str | None, *, frontend=None, base=None, complete=None,
             provider: str = qf.DEFAULT_PROVIDER, gh_user: str | None = None) -> dict:
    """One repeat of one item. The arms receive `item["question"]` and nothing else."""
    frontend = frontend or qf.answer_question
    base = base or qf.baseline
    # the option wordings are part of the question, not of the key
    question = item["question"] + "\nOptions: " + "; ".join(item["options"])
    row = {"id": item["id"], "kind": item["kind"], "key": item["answer"]}
    t0 = time.perf_counter()
    bc = qf.Caller(model, complete=complete, provider=provider, gh_user=gh_user)
    try:
        b = base(question, call=bc)
        row["baseline"] = {"answer_text": b["answer"], "reply": b["reply"][-1500:],
                           "answer": match_option(b["answer"], item["options"])}
    except Exception as e:  # noqa: BLE001 - a failure is wrong, not dropped
        row["baseline"] = {"answer": "error", "error": f"{type(e).__name__}: {e}"[:300]}
    tot = bc.totals()
    tot["model_seconds"] = tot.pop("seconds")
    row["baseline"].update(seconds=round(time.perf_counter() - t0, 2), **tot)
    t0 = time.perf_counter()
    fc = qf.Caller(model, complete=complete, provider=provider, gh_user=gh_user)
    try:
        f = frontend(question, call=fc)
        row["frontend"] = {
            "answer": frontend_answer(f, item["options"]), "raw_answer": f.get("answer"),
            "by_purpose": f.get("by_purpose"), "purposes": f.get("purposes"),
            "options": f.get("options"), "explanation": f.get("explanation"),
            "worlds": f.get("worlds"), "table": f.get("table"), "error": f.get("error", ""),
            "cue_refuted": cue_refuted(f, item),
            "parse_failures": sum(1 for w in f.get("worlds", []) if w.get("error")),
            "retries": sum(1 for w in f.get("worlds", []) if w.get("retried"))}
    except Exception as e:  # noqa: BLE001
        row["frontend"] = {"answer": "error", "error": f"{type(e).__name__}: {e}"[:300],
                           "parse_failures": 0, "retries": 0, "cue_refuted": None}
    tot = fc.totals()
    tot["model_seconds"] = tot.pop("seconds")
    row["frontend"].update(seconds=round(time.perf_counter() - t0, 2), **tot)
    for arm in ("baseline", "frontend"):
        row[arm]["correct"] = _norm(row[arm]["answer"]) == _norm(item["answer"])
    return row


def summarize(rows: list[dict]) -> dict:
    def acc(sel, arm):
        sel = list(sel)
        return {"n": len(sel), "correct": sum(r[arm]["correct"] for r in sel),
                "accuracy": round(sum(r[arm]["correct"] for r in sel) / len(sel), 3)
                if sel else None}

    out = {}
    for arm in ("baseline", "frontend"):
        out[arm] = {"overall": acc(rows, arm),
                    "by_kind": {k: acc((r for r in rows if r["kind"] == k), arm)
                                for k in KINDS if any(r["kind"] == k for r in rows)},
                    "tokens_per_item": round(sum(r[arm]["input_tokens"] + r[arm]["output_tokens"]
                                                 for r in rows) / max(1, len(rows))),
                    "seconds_per_item": round(sum(r[arm]["seconds"] for r in rows)
                                              / max(1, len(rows)), 1),
                    "calls": sum(r[arm]["calls"] for r in rows),
                    "input_tokens": sum(r[arm]["input_tokens"] for r in rows),
                    "output_tokens": sum(r[arm]["output_tokens"] for r in rows)}
    out["baseline"]["parse_failures"] = sum(r["baseline"]["answer"] in ("parse_error", "error")
                                            for r in rows)
    trap = [r for r in rows if r["kind"] == "trap"]
    out["frontend"]["hidden_requirement_modeled"] = {
        "n": len(trap), "yes": sum(bool(r["frontend"].get("cue_refuted")) for r in trap)}
    out["frontend"]["parse_failures"] = sum(r["frontend"].get("parse_failures", 0) for r in rows)
    out["frontend"]["retries"] = sum(r["frontend"].get("retries", 0) for r in rows)
    out["frontend"]["errors"] = sum(r["frontend"]["answer"] in ("error", "parse_error")
                                    for r in rows)
    return out


def report(summary: dict, rows: list[dict], meta: dict) -> str:
    def pct(a):
        return "n/a" if a["accuracy"] is None else f"{a['correct']}/{a['n']} ({a['accuracy']:.0%})"

    b, f = summary["baseline"], summary["frontend"]
    lines = [f"# Question front end: {meta['set']}", "",
             f"Model `{meta['model']}`, {meta['repeats']} repeat(s), {meta['items']} items, "
             f"run {meta['stamp']}. Prompts hash `{meta['prompts_hash']}`.", "",
             "| | Baseline | Front end |", "|---|---|---|",
             f"| Overall | {pct(b['overall'])} | {pct(f['overall'])} |"]
    for k in KINDS:
        if k in b["by_kind"]:
            lines.append(f"| {k} | {pct(b['by_kind'][k])} | {pct(f['by_kind'][k])} |")
    h = f["hidden_requirement_modeled"]
    lines += [f"| Tokens per item | {b['tokens_per_item']:,} | {f['tokens_per_item']:,} |",
              f"| Seconds per item | {b['seconds_per_item']} | {f['seconds_per_item']} |",
              f"| Model calls | {b['calls']} | {f['calls']} |",
              f"| Parse failures | {b['parse_failures']} | {f['parse_failures']} documents "
              f"({f['retries']} retries), {f['errors']} items without an answer |", "",
              f"Trap items whose first-purpose world model contained the hidden requirement (the "
              f"cued option refuted): {h['yes']} of {h['n']}.", "",
              "Failures count as wrong. Both arms saw the question text only.", "",
              "## Items", "", "| Item | Kind | Key | Baseline | Front end |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['id']} | {r['kind']} | {r['key']} | {r['baseline']['answer']}"
                     f"{'' if r['baseline']['correct'] else ' (wrong)'} | "
                     f"{r['frontend']['answer']}{'' if r['frontend']['correct'] else ' (wrong)'} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--model")
    ap.add_argument("--provider", default=qf.DEFAULT_PROVIDER, choices=sorted(qf.CREDENTIAL))
    ap.add_argument("--gh-user", help="copilot: the GitHub CLI account with the subscription")
    args = ap.parse_args(argv)
    items = load_set(args.set)
    try:
        qf.prepare_environment(args.provider)
    except qf.ModelUnavailable as e:
        print(f"cannot run the model steps: {e}", file=sys.stderr)
        return 2
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
    out = args.out or ROOT / "runs" / f"{stamp}_question_frontend"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for rep in range(args.repeats):
        for it in items:
            row = run_item(it, args.model, provider=args.provider, gh_user=args.gh_user)
            row["repeat"] = rep + 1
            rows.append(row)
            print(f"{it['id']} r{rep + 1}: baseline {row['baseline']['answer']} "
                  f"front end {row['frontend']['answer']} (key {it['answer']})", flush=True)
            (out / "results.json").write_text(json.dumps(
                {"rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    summary = summarize(rows)
    meta = {"set": str(args.set), "provider": args.provider,
            "model": args.model or qf.Caller(provider=args.provider).model or "provider default", "repeats": args.repeats,
            "items": len(items), "stamp": stamp, "prompts_hash": qf.prompts_hash()}
    (out / "results.json").write_text(json.dumps(
        {"meta": meta, "summary": summary, "rows": rows}, indent=1, ensure_ascii=False),
        encoding="utf-8")
    (out / "REPORT.md").write_text(report(summary, rows, meta), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
