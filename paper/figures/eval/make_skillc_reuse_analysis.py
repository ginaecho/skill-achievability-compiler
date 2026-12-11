r"""Zero-cost re-analyses of the six-model evaluation: tables and macros.

Run from the repository root, after make_skillc_value_figures.py:
    python paper\figures\eval\make_skillc_reuse_analysis.py

Reads only retained replies, per-call native usage receipts and run summaries
under runs\20261106_real_skills. It makes no model calls and executes no
benchmark input. Checks run sequentially (z3 is not thread-safe).

1. Deterministic reader: the zero-token requirement reader on the 20 tasks.
2. Fixed gate (post hoc): skip the confirmation call when the declared runtime
   blocks a Tool. The recorded two-call procedure is replayed first and must
   reproduce every recorded verdict.
3. Compile once: one recorded compaction per task and model serves its five
   executions; every choice of the cached repeat is reported.
"""
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from scripts import real_skills_model_extension as ext  # noqa: E402
from scripts import real_skills_pilot as pilot  # noqa: E402
from skillc.frontend.llm import reader_refutation  # noqa: E402

spec = importlib.util.spec_from_file_location("vf", HERE / "make_skillc_value_figures.py")
vf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vf)
RUNS = vf.RUNS
KEYS = ("input", "cache_read", "cache_write", "output")
RERUN = "compaction-rerun-20261125"


def cases():
    out = {}
    for manifest in sorted(RUNS.glob("*/frozen*.json"), reverse=True):
        for case in json.loads(manifest.read_text(encoding="utf-8")).get("cases", []):
            out.setdefault((manifest.parent.name, case["id"]), []).append(case)
    return out


def stage_dir(row):
    coll, sid = row["task"]
    if row["rerun"]:
        return RUNS / coll / RERUN
    exact = vf.MODEL_NAMES[row["model"]]
    found = [d for d in RUNS.glob(f"{coll}/collected/*/{exact}/{sid}/r{row['repeat']}/compaction*")
             if (d / "result.json").is_file() and vf.tokens(json.loads(
                 (d / "result.json").read_text(encoding="utf-8"))) == row["compile_tokens"]]
    assert found, (coll, sid, exact, row["repeat"])
    return found[0]


def replay(directory, runtime, sid, calls, confirm_blocked):
    """(verdict, calls used, a Tool blocked at the first valid pack)."""
    previous, verdict, used, blocked = None, "INVALID", 0, False
    for attempt in range(1, calls + 1):
        used = attempt
        reply = (directory / f"reply-{attempt}.txt").read_text(encoding="utf-8")
        cand = pilot.bcr.parse_reply(
            {"id": sid, "set": "public_skill_pilot", "runtime": runtime.name}, reply, runtime)
        if not cand["ok"]:
            if attempt == 1:
                continue
            verdict = "INVALID"
            break
        if previous is not None and pilot.repair_violations(previous, cand["parsed"]):
            break
        verdict = pilot.check(cand["pack"]).label
        if previous is None:
            blocked = bool(cand["blocked"])
        if verdict != "IMPOSSIBLE" or previous is not None or (blocked and not confirm_blocked):
            break
        previous = cand["parsed"]
    return verdict, used, blocked


def call_tokens(directory, used, recorded):
    if not (directory / "call-1").is_dir():
        # shortcut: the one documented rerun lacks per-call receipts; charge its full cost.
        return recorded
    total = 0
    for n in range(1, used + 1):
        usage = json.loads((directory / f"call-{n}" / "usage.json").read_text(encoding="utf-8"))
        total += sum(usage["tokenDetails"][k]["tokenCount"] for k in KEYS)
    return total


def fixed_gate(rows):
    by_case = cases()
    for row in rows:
        coll, sid = row["task"]
        directory = stage_dir(row)
        calls = json.loads((directory / "result.json").read_text(encoding="utf-8"))["calls"]
        for case in by_case[(coll, sid)]:
            runtime = pilot.Runtime.from_dict(pilot.task_runtime(case))
            if replay(directory, runtime, sid, calls, True)[0] == row["verdict"]:
                break
        else:
            raise AssertionError(f"recorded verdict not reproduced: {row['task']} {row['model']}")
        verdict, used, _ = replay(directory, runtime, sid, calls, False)
        row["fixed_verdict"] = verdict
        row["fixed_gate"] = (row["compile_tokens"] if used == calls
                             else call_tokens(directory, used, row["compile_tokens"]))


def reader():
    hits = {True: [0, 0], False: [0, 0]}
    for (coll, sid), task in sorted(ext.tasks().items()):
        frozen = json.loads((ext.RUN / coll / ext.MANIFEST).read_text(encoding="utf-8"))
        case = next(c for c in frozen["cases"] if c["id"] == sid)
        text = ("Original public skill text:\n" + ext.retained_skill(case).decode()
                + "\n\nConcrete task request:\n" + case["task_request"])
        runtime = pilot.Runtime.from_dict(pilot.task_runtime(case))
        hits[task[1]][0] += reader_refutation(text, runtime)[0] is not None
        hits[task[1]][1] += 1
    return hits


def net(group, verdict_key, gate_key):
    hard = [r for r in group if vf.TASKS[r["task"]][1]]
    avoided = sum(r["execute_tokens"] for r in hard if r[verdict_key] != "ACHIEVABLE")
    return avoided - sum(r[gate_key] for r in hard), avoided - sum(r[gate_key] for r in group)


def compile_once(group):
    """Net tokens and wrongly blocked reachable runs for each cached repeat."""
    tasks = defaultdict(dict)
    for r in group:
        tasks[(r["model"], r["task"])][r["repeat"]] = r
    out = []
    for k in range(1, 6):
        total = wrong = 0
        for runs in tasks.values():
            cached = runs[k]
            blocked = cached["verdict"] != "ACHIEVABLE"
            total -= cached["compile_tokens"]
            for r in runs.values():
                if blocked and vf.TASKS[r["task"]][1]:
                    total += r["execute_tokens"]
                wrong += blocked and not vf.TASKS[r["task"]][1]
        out.append((total, wrong))
    return out


def k(value, signed=False):
    text = f"{value / 1000:+,.1f}" if signed else f"{value / 1000:,.1f}"
    return text.replace("-", "$-$").replace("+", "$+$") if signed else text


def main():
    rows, _ = vf.load_all()
    fixed_gate(rows)
    hits = reader()
    changed = sum((r["verdict"] != "ACHIEVABLE") != (r["fixed_verdict"] != "ACHIEVABLE")
                  for r in rows)
    lines = ["\\begin{tabular}{@{}l rr rr rr r@{}}", "\\toprule",
             "& \\multicolumn{2}{c}{Unreachable, net per trial} & "
             "\\multicolumn{2}{c}{All 100 trials, net} & "
             "\\multicolumn{3}{c}{Compile once, reuse five times}\\\\",
             "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\\cmidrule(l){6-8}",
             "Compacting model & recorded & fixed & recorded & fixed & "
             "lowest net & highest net & wrong blocks\\\\", "\\midrule"]
    macros = {"ReaderUnreachableRefuted": hits[True][0], "ReaderUnreachable": hits[True][1],
              "ReaderReachableRefuted": hits[False][0], "ReaderReachable": hits[False][1],
              "FixedVerdictChanges": changed}
    groups = [(vf.MODEL_NAMES[m], [r for r in rows if r["model"] == m]) for m in vf.ORDER]
    positive = 0
    for name, group in groups + [("\\textbf{All six}", rows)]:
        hard = sum(vf.TASKS[r["task"]][1] for r in group)
        rec_hard, rec_all = net(group, "verdict", "compile_tokens")
        fix_hard, fix_all = net(group, "fixed_verdict", "fixed_gate")
        reuse = compile_once(group)
        low, high = min(n for n, _ in reuse), max(n for n, _ in reuse)
        worst = max(w for _, w in reuse)
        if name.startswith("\\textbf"):
            lines.append("\\midrule")
            macros.update({
                "FixedHardNetPerTrialK": k(fix_hard / hard, True),
                "RecordedHardNetK": k(rec_hard, True), "FixedHardNetK": k(fix_hard, True),
                "FixedAllNetK": k(fix_all, True),
                "FixedGateSavedK": k(sum(r["compile_tokens"] - r["fixed_gate"] for r in rows)),
                "ReuseNetMinK": k(low, True), "ReuseNetMaxK": k(high, True),
                "ReuseWrongMax": worst,
                "ReuseReachableRuns": sum(not vf.TASKS[r["task"]][1] for r in rows)})
        else:
            positive += low > 0
        lines.append(f"{name} & {k(rec_hard / hard, True)} & {k(fix_hard / hard, True)} & "
                     f"{k(rec_all, True)} & {k(fix_all, True)} & {k(low, True)} & "
                     f"{k(high, True)} & {worst}\\\\")
    macros["ReusePositiveModels"] = positive
    lines += ["\\bottomrule", "\\end{tabular}"]
    header = "% Generated by make_skillc_reuse_analysis.py; do not edit by hand.\n"
    for name, body in (("skillc_reuse_table.tex", lines),
                       ("skillc_reuse_numbers.tex",
                        [f"\\newcommand{{\\{key}}}{{{value}}}" for key, value in macros.items()])):
        with (HERE / name).open("w", encoding="utf-8", newline="\r\n") as handle:
            handle.write(header + "\n".join(body) + "\n")
    print(json.dumps(macros, indent=1))


if __name__ == "__main__":
    main()
