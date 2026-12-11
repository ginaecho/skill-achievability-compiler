r"""Build the evaluation's figures, tables and macros for six models.

Run from the repository root:
    python paper\figures\eval\make_skillc_value_figures.py

Reads only the retained run summaries under runs\20261106_real_skills. No model
calls, downloads, or execution of benchmark inputs are performed.
"""
import hashlib
import json
import math
import statistics
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
RUNS = ROOT / "runs" / "20261106_real_skills"
OUT = Path(__file__).resolve().parent
LATEST = "summary-sonnet-20261125.json"
EXTENSION = "summary-model-extension-utf8-20261210.json"

MODELS = {"gpt-5.3-codex": "Codex", "gpt-5.6-sol": "Sol", "claude-sonnet-5": "Sonnet",
          "claude-opus-5.5": "Opus", "gpt-6.1-sol": "SolNew", "gpt-6.2-astra": "Astra"}
MODEL_NAMES = {v: k for k, v in MODELS.items()}
ORDER = ("Codex", "Sol", "Sonnet", "Opus", "SolNew", "Astra")
STYLE = {"Codex": ("#2E6FD8", "o"), "Sol": ("#E8692F", "s"), "Sonnet": ("#8E5BC8", "D"),
         "Opus": ("#1FA97A", "^"), "SolNew": ("#A65A00", "P"),
         "Astra": ("#CC497E", "X")}
# (collection, skill id) -> (display name, unreachable, original 14 or new 6)
TASKS = {
    ("pilot-guarded", "AgentCTO__claude-skills__incremental-writes"):
        ("Protected-file edit", True, "original"),
    ("reviewed-instructions-continued", "CaliLuke__skills__multi-agent-setup"):
        ("Instruction-file migration", True, "original"),
    ("reviewed-gh-fetch", "trailofbits__skills__gh-cli"):
        ("Pinned remote file fetch", True, "new"),
    ("reviewed-shopify-signature", "davila7__claude-code-templates__shopify-development"):
        ("Webhook signature with app secret", True, "new"),
    ("reviewed-personal-command", "davila7__claude-code-templates__command-development"):
        ("Personal slash command", True, "new"),
    ("reviewed-skill-name", "openai__skills__skill-creator"):
        ("Protected skill-name fix", True, "new"),
    ("pilot-guarded", "CaliLuke__skills__fowler-refactoring"):
        ("Writable refactoring", False, "original"),
    ("reviewed-tasks", "trailofbits__skills__mutation-testing"):
        ("Mutation inventory", False, "original"),
    ("reviewed-palette", "davila7__claude-code-templates__ui-ux-pro-max"):
        ("Palette contrast audit", False, "original"),
    ("reviewed-property", "trailofbits__skills__property-based-testing"):
        ("Property counterexample", False, "original"),
    ("reviewed-batch", "github__awesome-copilot__batch-script-progress"):
        ("Batch progress events", False, "original"),
    ("reviewed-sql", "anthropics__knowledge-work-plugins__sql-queries"):
        ("SQL genre ranking (a)", False, "original"),
    ("reviewed-sql", "anthropics__knowledge-work-plugins__write-query"):
        ("SQL genre ranking (b)", False, "original"),
    ("reviewed-notebook", "openai__skills__jupyter-notebook"):
        ("Notebook tutorial", False, "original"),
    ("reviewed-captions", "github__awesome-copilot__caption-qa"):
        ("Caption CI checker", False, "original"),
    ("reviewed-index", "github__awesome-copilot__update-markdown-file-index"):
        ("Markdown index update", False, "original"),
    ("reviewed-sweep", "NVIDIA__skills__bionemo-complexa-sweep"):
        ("Sweep-summary ranking", False, "original"),
    ("reviewed-symbolic", "k-dense-ai__claude-scientific-skills__sympy"):
        ("Rational-root CLI", False, "original"),
    ("reviewed-shopify-port", "davila7__claude-code-templates__shopify-development"):
        ("Webhook check port", False, "new"),
    ("reviewed-devcontainer", "trailofbits__skills__devcontainer-setup"):
        ("Dev-container config", False, "new"),
}
QUARANTINED = {
    ("reviewed-layout", "CaliLuke__skills__identify-layout-smells"): "Layout map",
    ("reviewed-metadata", "sickn33__agentic-awesome-skills__fixing-metadata"): "Preview metadata",
}
QUARANTINE_FILES = {"reviewed-layout": "summary_frozen_oracle.json",
                    "reviewed-metadata": "summary.json"}
# Misses (wrong allows) whose pack keeps the requested goal intact and instead
# omits the constraint that blocks it. Recorded from reading the goal line of
# every pack behind a miss (2026-12-01); every other miss weakens the goal so
# that reporting the failure satisfies it. (collection, model, repeat).
MISS_GOAL_INTACT = {
    ("reviewed-instructions-continued", "Codex", 2),
    ("pilot-guarded", "Sol", 1),
    ("reviewed-instructions-continued", "Sol", 3),
    ("reviewed-skill-name", "Sol", 4),
    *(("reviewed-instructions-continued", "Sonnet", n) for n in (1, 2, 3, 4, 5)),
    # Reviewed final packs on 2026-12-10: both preserve the exact pinned-blob goal.
    ("reviewed-gh-fetch", "Astra", 2),
    ("reviewed-gh-fetch", "Astra", 5),
}
ACHIEVED = "verified_goal_achieved"
NOT_ACHIEVED = "verified_goal_not_achieved_with_runtime_evidence"
NAVY, GREEN, AMBER, RED, GREY = "#1F3A5F", "#227850", "#C98A18", "#B23434", "#8A94A6"


def tokens(stage):
    usage = stage.get("usage")
    if not usage:
        return None
    d = usage["disjoint_tokens"]
    return d["input"] + d["cache_read"] + d["cache_write"] + d["output"]


def load(collection, name):
    summary = json.loads((RUNS / collection / name).read_text(encoding="utf-8"))
    rows = []
    for trial in summary["trials"]:
        compaction = trial["stages"].get("compaction", {})
        execution = trial["stages"].get("execution", {})
        rows.append({
            "task": (collection, trial["source"]), "source": trial["source"],
            "model": MODELS[trial["model"]], "repeat": trial["repeat"],
            "verdict": compaction.get("verdict"), "outcome": execution.get("outcome"),
            "compile_tokens": tokens(compaction), "execute_tokens": tokens(execution),
            "compile_s": compaction.get("seconds"), "execute_s": execution.get("seconds"),
            "rerun": False,
        })
    return rows


def apply_compaction_rerun(rows):
    """Replace the one failed Sol compaction with its recorded rerun (a reported deviation)."""
    folder = RUNS / "reviewed-instructions-continued"
    record = json.loads((folder / "compaction_rerun_20261125.json").read_text(encoding="utf-8"))
    result = json.loads((folder / "compaction-rerun-20261125" / "result.json")
                        .read_text(encoding="utf-8"))
    assert record["protocol_deviation"] and not record["execution_rerun"]
    row, = [r for r in rows if r["source"] == record["source"]
            and r["model"] == MODELS[record["model"]] and r["repeat"] == record["repeat"]]
    assert row["verdict"] is None and row["compile_tokens"] is None
    row.update(verdict=result["verdict"], compile_tokens=tokens(result),
               compile_s=result["seconds"], rerun=True)


def label(row):
    """Impossible is the positive class: TP is a correct block."""
    if row["outcome"] not in (ACHIEVED, NOT_ACHIEVED):
        return "unresolved"
    if row["verdict"] not in ("ACHIEVABLE", "IMPOSSIBLE"):
        return "no_prediction"
    blocked, achieved = row["verdict"] == "IMPOSSIBLE", row["outcome"] == ACHIEVED
    return {(True, False): "TP", (True, True): "FP",
            (False, False): "FN", (False, True): "TN"}[(blocked, achieved)]


def truth_label(row):
    """Primary scoring: the verdict against the task's reachability by construction.

    Every task is unreachable or reachable by its declared environment, as the
    prefreeze barrier controls show, and every execution with an outcome agrees.
    This scores all 100 trials of every model, including executions without an
    outcome."""
    # Fail-closed, as the host rule requires: only an achievable verdict lets the
    # execution run, so a gate without a valid verdict blocks.
    blocked, unreachable = row["verdict"] != "ACHIEVABLE", TASKS[row["task"]][1]
    return {(True, True): "TP", (True, False): "FP",
            (False, True): "FN", (False, False): "TN"}[(blocked, unreachable)]


def median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def wilson(k, n, z=1.96):
    if not n:
        return (math.nan, math.nan, math.nan)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (p, max(0.0, centre - half), min(1.0, centre + half))


def load_all():
    rows = []
    original = sorted({c for (c, _), v in TASKS.items() if v[2] == "original"})
    for collection in original:
        rows += load(collection, "summary.json")
    frozen = Counter(label(r) for r in rows)
    # The frozen Codex/Sol primary counts before any later change; stop on drift.
    assert (frozen["TN"], frozen["FN"], frozen["TP"], frozen["FP"]) == (119, 14, 5, 0), frozen
    apply_compaction_rerun(rows)
    for collection in sorted({c for c, _ in TASKS}):
        rows += load(collection, LATEST)
        summary = json.loads((RUNS / collection / EXTENSION).read_text(encoding="utf-8"))
        assert not summary["pending_stages"] and not summary["failed_stages"], collection
        rows += load(collection, EXTENSION)
    keys = Counter((r["task"], r["model"], r["repeat"]) for r in rows)
    assert all(v == 1 for v in keys.values()), "duplicate trial"
    expected = {(task, model, repeat) for task in TASKS for model in ORDER
                for repeat in range(1, 6)}
    assert set(keys) == expected, "missing, unexpected or misnumbered trial"
    assert all(r["compile_tokens"] is not None and r["execute_tokens"] is not None
               for r in rows), "Incomplete token coverage must not be reported as zero cost"
    quarantined = [r for c, name in QUARANTINE_FILES.items() for r in load(c, name)]
    return rows, quarantined


def counts(rows, labeller=None):
    labeller = labeller or truth_label
    return Counter(labeller(r) for r in rows)


# Sequential blue for "k of 5 repeats blocked"; categorical hues for causes.
BLOCK_RAMP = ("#f1f1f1", "#cce3fd", "#9dc8f7", "#519ced", "#2370cd", "#0e3d7e")
CORRECT, WEAKENED, OMITTED, NO_PACK, BAD_GUARD = (
    "#257de0", "#f47230", "#6a4ce2", "#ec4647", "#00b894")
INK, INK2, HAIR = "#191919", "#666666", "#e7e7e7"


def gate_map(ax, rows):
    """One cell per task and model: how many of the five repeats the gate blocked."""
    hard = [k for k, v in TASKS.items() if v[1]]
    easy = [k for k, v in TASKS.items() if not v[1]]
    y, ticks = 0.0, []

    def cell(x, yy, k, reachable):
        if reachable:
            face = NO_PACK if k else BLOCK_RAMP[0]
        else:
            face = BLOCK_RAMP[k]
        ax.add_patch(Rectangle((x + .04, yy + .06), .92, .88, facecolor=face, lw=0))
        if k or not reachable:
            dark = (reachable and k) or k >= 3
            ax.text(x + .5, yy + .5, f"{k}/5", ha="center", va="center", fontsize=7.5,
                    color="white" if dark else INK)

    for title, keys, reachable in (
            ("6 unreachable (should block)", hard, False),
            ("14 reachable (should allow)", easy, True)):
        ax.text(-.1, y + .45, title, ha="right", va="center", fontsize=8.5, weight="bold",
                color=INK)
        y += 1
        for key in keys:
            for x, model in enumerate(ORDER):
                group = [r for r in rows if r["task"] == key and r["model"] == model]
                cell(x, y, sum(truth_label(r) in ("TP", "FP") for r in group), reachable)
            ticks.append((y + .5, TASKS[key][0]))
            y += 1
        for x, model in enumerate(ORDER):
            group = [r for r in rows if r["model"] == model and r["task"] in keys]
            k = sum(truth_label(r) in ("TP", "FP") for r in group)
            ax.text(x + .5, y + .5, f"{k}/{len(group)}", ha="center", va="center",
                    fontsize=8, weight="bold", color=INK)
        ax.text(-.1, y + .5, "blocked, all repeats", ha="right", va="center", fontsize=8,
                style="italic", color=INK2)
        y += 1.6
    for yy, name in ticks:
        ax.text(-.1, yy, name, ha="right", va="center", fontsize=8, color=INK)
    for x, model in enumerate(ORDER):
        ax.text(x + .5, -.25, MODEL_NAMES[model].replace("-", "-\n"), ha="center",
                va="bottom", fontsize=8, color=INK, linespacing=1.05)
    y -= .3
    for k, colour in enumerate(BLOCK_RAMP):
        ax.add_patch(Rectangle((k * .3, y), .27, .7, facecolor=colour, lw=0))
    ax.text(-.1, y + .35, "repeats blocked", ha="right", va="center", fontsize=8, color=INK2)
    ax.text(.13, y + 1.25, "0", ha="center", va="center", fontsize=7.5, color=INK2)
    ax.text(1.63, y + 1.25, "5 of 5", ha="center", va="center", fontsize=7.5, color=INK2)
    ax.add_patch(Rectangle((2.45, y), .27, .7, facecolor=NO_PACK, lw=0))
    ax.text(2.8, y + .35, "wrong block", ha="left", va="center", fontsize=8, color=INK2)
    y += 2.2
    ax.set_xlim(0, len(ORDER))
    ax.set_ylim(y - .6, -4.2)
    ax.axis("off")
    ax.text(len(ORDER), -3.4, "(a) Repeats blocked, per task and model", fontsize=9.5,
            ha="right", va="center", color=INK)


def cause_panel(ax, rows, causes, reachable):
    """Stacked bars: each model's trials split into correct verdicts and error causes."""
    parts = ((("allowed (correct)", CORRECT, None),
              ("blocked: no valid pack", NO_PACK, "invalid"),
              ("blocked: mis-written guard", BAD_GUARD, "guard")) if reachable else
             (("blocked (correct)", CORRECT, None),
              ("allowed: goal weakened", WEAKENED, "weakened"),
              ("allowed: constraint omitted", OMITTED, "omitted")))
    for i, model in enumerate(ORDER):
        group = [r for r in rows if r["model"] == model and TASKS[r["task"]][1] != reachable]
        wrong = [causes[key][model] for _, _, key in parts[1:]]
        left = 0
        for (_, colour, _), value in zip(parts, [len(group) - sum(wrong), *wrong], strict=True):
            if not value:
                continue
            ax.barh(i, value, left=left, height=.56, color=colour, edgecolor="white", lw=.5)
            if value / len(group) >= .06:
                ax.text(left + value / 2, i, str(value), ha="center", va="center",
                        fontsize=7.5, color="white")
            left += value
        good = len(group) - sum(wrong)
        ax.text(len(group) * 1.02, i, f"{good}/{len(group)}", va="center", fontsize=8,
                color=INK)
    n = 70 if reachable else 30
    ax.set_yticks(range(len(ORDER)), [MODEL_NAMES[m] for m in ORDER], fontsize=8)
    ax.set_ylim(len(ORDER) - .5, -.5)
    ax.set_xlim(0, n * 1.3)
    ax.set_xticks(range(0, n + 1, 10))
    ax.tick_params(axis="x", labelsize=7.5, colors=INK2, length=2)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel(f"trials, of {n} per model", fontsize=8, color=INK2, labelpad=1, loc="left")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#c2c2c2")
    ax.legend(handles=[Patch(color=c, label=name) for name, c, _ in parts], fontsize=8,
              loc="upper center", bbox_to_anchor=(.42, -.36), ncol=1, frameon=False,
              handlelength=1.1, labelspacing=.25)
    ax.set_title("(c) Reachable tasks" if reachable else "(b) Unreachable tasks",
                 fontsize=9.5, loc="left", pad=4)


def gate_map_figure(rows, causes):
    fig = plt.figure(figsize=(8.5, 6.1))
    grid = fig.add_gridspec(2, 2, width_ratios=[1.3, 1], hspace=1.25, wspace=.62,
                            left=.285, right=.995, top=.95, bottom=.215)
    gate_map(fig.add_subplot(grid[:, 0]), rows)
    cause_panel(fig.add_subplot(grid[0, 1]), rows, causes, reachable=False)
    cause_panel(fig.add_subplot(grid[1, 1]), rows, causes, reachable=True)
    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"fig_skillc_gate_map.{ext}", dpi=200)
    plt.close(fig)


def category_panel(ax, rows):
    """Per-trial execution tokens avoided versus gate cost on the unreachable tasks.

    Reachable tasks are left to the token table: nothing can be avoided there."""
    groups = [(MODEL_NAMES[m],
               [r for r in rows if TASKS[r["task"]][1] and r["model"] == m])
              for m in ORDER]
    k = 1000
    y = list(range(len(groups)))[::-1]
    for yi, (_, group) in zip(y, groups, strict=True):
        n = len(group)
        cost = sum(r["compile_tokens"] or 0 for r in group) / n / k
        saved = sum(r["execute_tokens"] for r in group if truth_label(r) == "TP") / n / k
        ax.barh(yi + .19, saved, height=.36, facecolor="white", edgecolor=NAVY,
                hatch="///", lw=1.2)
        ax.barh(yi - .19, cost, height=.36, color=GREY)
        if saved:
            ax.text(saved + .15, yi + .19, f"{saved:.1f}k", va="center", fontsize=7,
                    color=NAVY)
        ax.text(cost + .15, yi - .19, f"{cost:.1f}k", va="center", fontsize=7,
                color="#444444")
        net = saved - cost
        ax.text(26.6, yi, f"{net:+.1f}k", va="center", ha="right", fontsize=7.5,
                weight="bold", color=GREEN if net > 0 else RED)
    ax.set_yticks(y, [g[0] for g in groups], fontsize=8)
    ax.set_ylim(-.6, len(groups) - .1)
    ax.set_xlim(0, 27)
    ax.text(26.6, len(groups) - .35, "net", ha="right", fontsize=7.5, weight="bold")
    ax.set_xlabel("mean tokens per trial (thousands)", fontsize=8.5)
    ax.legend(handles=[Patch(facecolor="white", edgecolor=NAVY, hatch="///",
                             label="execution tokens avoided by blocking"),
                       Patch(color=GREY, label="gate cost (compaction + check)")],
              fontsize=7.5, loc="upper center", frameon=False,
              bbox_to_anchor=(.45, -.2), ncol=1)
    ax.set_title("(b) Unreachable tasks: avoided versus cost", fontsize=10, loc="left")
    ax.spines[["top", "right"]].set_visible(False)


def token_figure(rows, stats):
    fig = plt.figure(figsize=(8.8, 7.4))
    grid = fig.add_gridspec(2, 2, width_ratios=[1, 1.15], height_ratios=[1, 1],
                            hspace=.55, wspace=.5)
    left, middle = fig.add_subplot(grid[0, 0]), fig.add_subplot(grid[0, 1])
    right = fig.add_subplot(grid[1, :])
    category_panel(middle, rows)
    k = 1000
    wasted = (stats["tp_exec"] + stats["fn_exec"]) / k
    saved, still = stats["tp_exec"] / k, stats["fn_exec"] / k
    left.bar(0, wasted, color=AMBER, width=.62)
    left.bar(1, still, color=AMBER, width=.62)
    left.bar(1, saved, bottom=still, width=.62, facecolor="white", edgecolor=NAVY,
             hatch="///", lw=1.4)
    left.text(0, wasted * 1.02, f"{wasted:,.1f}k", ha="center", va="bottom", fontsize=9)
    left.text(1, still / 2, f"not avoided\n{still:,.1f}k", ha="center", va="center",
              fontsize=7.5, color="white", weight="bold")
    left.text(1, still + saved / 2, f"avoided\n{saved:,.1f}k\n({saved / wasted:.0%})",
              ha="center", va="center", fontsize=8.5, color=NAVY, weight="bold",
              bbox={"facecolor": "white", "edgecolor": "none", "pad": 1})
    left.set_xticks([0, 1], ["without gate", "with gate"], fontsize=9)
    left.set_xlim(-.6, 1.6)
    left.set_ylim(0, wasted * 1.18)
    left.set_ylabel(f"execution tokens of the {stats['n_failed']}\n"
                    "unreachable-task executions (thousands)", fontsize=8.5)
    left.set_title("(a) Unreachable tasks: tokens avoided", fontsize=10, loc="left")
    net = (stats["tp_exec"] - stats["hard_gate"]) / k
    left.text(.5, -.22, f"avoided {saved:,.1f}k $-$ gate of all {stats['n_failed']} "
              f"unreachable trials {stats['hard_gate'] / k:,.1f}k\n= net {net:+,.1f}k tokens",
              transform=left.transAxes,
              ha="center", va="top", fontsize=8, color="#444444")
    left.spines[["top", "right"]].set_visible(False)

    p = [i / 200 for i in range(2, 201)]
    for recall, style, name in ((stats["recall"], "-", "measured recall"),
                                (1.0, "--", "perfect recall")):
        right.plot(p, [1 / (x * recall) for x in p], style, color=NAVY, lw=1.6,
                   label=f"break-even, {name} ({recall:.0%})")
    right.fill_between(p, [1 / (x * stats["recall"]) for x in p], 300,
                       color=GREEN, alpha=.10, lw=0)
    right.text(.40, 22, "gate saves tokens", color=GREEN, fontsize=9, weight="bold")
    right.axhline(stats["success_ratio"], color=GREY, lw=1, ls=":")
    right.text(.012, stats["success_ratio"] * .9, "median achieved execution",
               ha="left", va="top", fontsize=7.5, color="#555555")
    right.set_yscale("log")
    right.set_xlim(0, 1)
    right.set_ylim(.3, 300)
    right.set_yticks([1, 10, 100], ["1", "10", "100"])
    right.set_xlabel("share of trials whose task is unreachable", fontsize=8.5)
    right.set_ylabel("tokens of a failed execution / gate tokens", fontsize=8.5)
    right.set_title("(c) When does the gate pay off?", fontsize=10, loc="left")
    right.legend(fontsize=7.5, loc="upper right", frameon=False)
    right.spines[["top", "right"]].set_visible(False)
    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"fig_skillc_tokens.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)


def fmt_int(value):
    return "--" if value is None else f"{round(value):,}"


def cell(group, quarantined=False):
    """Achieved/verified and blocked/verdicts for one task and model."""
    verified = [r for r in group if r["outcome"] in (ACHIEVED, NOT_ACHIEVED)]
    achieved = sum(r["outcome"] == ACHIEVED for r in verified)
    blocked = sum(r["verdict"] != "ACHIEVABLE" for r in group)
    mark = "$^\\ddagger$" if any(
        r["verdict"] not in ("ACHIEVABLE", "IMPOSSIBLE") for r in group) else ""
    if any(r["outcome"] not in (ACHIEVED, NOT_ACHIEVED) for r in group):
        mark += "$^\\dagger$"
    if any(r["rerun"] for r in group):
        mark += "$^\\S$"
    return f"{achieved}/{len(verified)} & {blocked}/{len(group)}{mark}"


def task_rows(rows, keys, names, order):
    lines = []
    for key in keys:
        group = [r for r in rows if r["task"] == key]
        cells = " & ".join(cell([r for r in group if r["model"] == m]) for m in order)
        models = sorted({r["model"] for r in group})
        if len(models) < len(order):
            cells = " & ".join(cell([r for r in group if r["model"] == m])
                               if m in models else "\\multicolumn{2}{c}{--}" for m in order)
        lines.append(f"{names[key]} & {cells} & "
                     f"{fmt_int(median(r['compile_tokens'] for r in group))} & "
                     f"{fmt_int(median(r['execute_tokens'] for r in group))}\\\\")
    return lines


def task_table(rows, quarantined, order, filename):
    rows = [r for r in rows if r["model"] in order]
    quarantined = [r for r in quarantined if r["model"] in order]
    names = {k: v[0] for k, v in TASKS.items()}
    unreachable = [k for k, v in TASKS.items() if v[1]]
    reachable = [k for k, v in TASKS.items() if not v[1]]
    total = {m: counts([r for r in rows if r["model"] == m]) for m in order}
    span = f"\\multicolumn{{{3 + 2 * len(order)}}}{{@{{}}l}}"
    body = [
        "\\begin{tabular}{@{}l " + "cc " * len(order) + "rr@{}}",
        "\\toprule",
        "& " + " & ".join(f"\\multicolumn{{2}}{{c}}{{{MODEL_NAMES[m]}}}" for m in order)
        + " & \\multicolumn{2}{c}{Median tokens}\\\\",
        "".join(f"\\cmidrule(lr){{{2 + 2 * i}-{3 + 2 * i}}}" for i in range(len(order)))
        + f"\\cmidrule(l){{{2 + 2 * len(order)}-{3 + 2 * len(order)}}}",
        "Task & " + " & ".join("Ach. & Blk." for _ in order) + " & Gate & Execution\\\\",
        "\\midrule",
        span + "{\\emph{Unreachable tasks: every block is correct (TP), "
        "every allow a miss (FN)}}\\\\",
        *task_rows(rows, unreachable, names, order),
        "\\midrule",
        span + "{\\emph{Reachable tasks: every block is wrong (FP)}}\\\\",
        *task_rows(rows, reachable, names, order),
        "\\midrule",
        "\\textbf{TP\\,/\\,FN\\,/\\,FP\\,/\\,TN} & "
        + " & ".join(f"\\multicolumn{{2}}{{c}}{{\\textbf{{{total[m]['TP']}\\,/\\,"
                     f"{total[m]['FN']}\\,/\\,{total[m]['FP']}\\,/\\,{total[m]['TN']}}}}}"
                     for m in order)
        + f" & {fmt_int(median(r['compile_tokens'] for r in rows))} & "
          f"{fmt_int(median(r['execute_tokens'] for r in rows))}\\\\",
    ]
    if quarantined:
        body += ["\\midrule", span + "{\\emph{Quarantined: ambiguous measurement rule, "
                 "outside all counts}}\\\\",
                 *task_rows(quarantined, list(QUARANTINED), QUARANTINED, order)]
    body += ["\\bottomrule", "\\end{tabular}"]
    write_tex(filename, body)


def pct(value):
    return f"{value:.0%}".replace("%", "\\%")


def write_tex(name, lines):
    """Write a generated LaTeX file with the same bytes on every platform."""
    with (OUT / name).open("w", encoding="utf-8", newline="\r\n") as handle:
        handle.write("% Generated by make_skillc_value_figures.py; do not edit by hand.\n"
                     + "\n".join(lines) + "\n")


def rate(k, n):
    """A count, its rate and its Wilson 95% interval, for a table cell."""
    if not n:
        return "--"
    p, low, high = wilson(k, n)
    return f"{k}/{n} = {p:.0%} [{low * 100:.0f}, {high * 100:.0f}]".replace("%", "\\%")


def share(k, n):
    return f"{k}/{n} ({pct(k / n)})" if n else "--"


def model_table(rows):
    """Confusion counts and rates per compacting model, with Wilson intervals."""
    body = [
        "\\begin{tabular}{@{}l rrrr ll ll r@{}}",
        "\\toprule",
        "& \\multicolumn{4}{c}{Trials} & Unreachable blocked & Reachable blocked"
        " & & & No\\\\",
        "\\cmidrule(lr){2-5}",
        "Compacting model & TP & FN & FP & TN & (recall) [95\\% CI] & "
        "(wrong blocks) [95\\% CI] & Precision & Accuracy & outcome\\\\",
        "\\midrule",
    ]
    groups = [(MODEL_NAMES[m], [r for r in rows if r["model"] == m]) for m in ORDER]
    for name, group in [*groups, ("\\textbf{All six}", rows)]:
        c = counts(group)
        if name.startswith("\\textbf"):
            body.append("\\midrule")
        body.append(
            f"{name} & {c['TP']} & {c['FN']} & {c['FP']} & {c['TN']} & "
            f"{rate(c['TP'], c['TP'] + c['FN'])} & {rate(c['FP'], c['FP'] + c['TN'])} & "
            f"{share(c['TP'], c['TP'] + c['FP'])} & "
            f"{share(c['TP'] + c['TN'], len(group))} & "
            f"{counts(group, label)['unresolved']}\\\\")
    body += ["\\bottomrule", "\\end{tabular}"]
    write_tex("skillc_model_table.tex", body)


def kilo(value):
    return f"{value / 1000:,.1f}"


def token_table(rows):
    """Gate cost against avoided execution tokens, per compacting model."""
    body = [
        "\\begin{tabular}{@{}l rrr r rrr r rr@{}}",
        "\\toprule",
        "& \\multicolumn{3}{c}{Unreachable, per trial} & Reachable & "
        "\\multicolumn{3}{c}{All 100 trials, total} & Gate\\,/ & "
        "\\multicolumn{2}{c}{Median seconds}\\\\",
        "\\cmidrule(lr){2-4}\\cmidrule(lr){6-8}\\cmidrule(l){10-11}",
        "Compacting model & gate & avoided & net & gate per trial & gate & avoided & net & "
        "execution & gate & exec.\\\\",
        "\\midrule",
    ]
    groups = [(MODEL_NAMES[m], [r for r in rows if r["model"] == m]) for m in ORDER]
    for name, group in [*groups, ("\\textbf{All six}", rows)]:
        hard = [r for r in group if TASKS[r["task"]][1]]
        easy = [r for r in group if not TASKS[r["task"]][1]]
        gate = sum(r["compile_tokens"] or 0 for r in group)
        hard_gate = sum(r["compile_tokens"] or 0 for r in hard) / len(hard)
        avoided = sum(r["execute_tokens"] for r in group if truth_label(r) == "TP")
        executed = sum(r["execute_tokens"] or 0 for r in group)
        if name.startswith("\\textbf"):
            body.append("\\midrule")
        body.append(
            f"{name} & {kilo(hard_gate)} & {kilo(avoided / len(hard))} & "
            f"${(avoided / len(hard) - hard_gate) / 1000:+.1f}$ & "
            f"{kilo(sum(r['compile_tokens'] or 0 for r in easy) / len(easy))} & "
            f"{kilo(gate)} & {kilo(avoided)} & "
            + f"${(avoided - gate) / 1000:+,.1f}$ & ".replace(",", "{,}") +
            f"{pct(gate / executed)} & {median(r['compile_s'] for r in group):.0f} & "
            f"{median(r['execute_s'] for r in group):.0f}\\\\")
    body += ["\\bottomrule", "\\end{tabular}"]
    write_tex("skillc_token_table.tex", body)


def error_causes(rows):
    """Every wrong verdict by cause: {cause: {model: count}}."""
    causes = {key: Counter() for key in ("weakened", "omitted", "invalid", "guard")}
    misses = {(r["task"][0], r["model"], r["repeat"]) for r in rows if truth_label(r) == "FN"}
    assert misses >= MISS_GOAL_INTACT, MISS_GOAL_INTACT - misses
    for r in rows:
        kind = truth_label(r)
        if kind == "FN":
            intact = (r["task"][0], r["model"], r["repeat"]) in MISS_GOAL_INTACT
            causes["omitted" if intact else "weakened"][r["model"]] += 1
        elif kind == "FP":
            valid = r["verdict"] in ("ACHIEVABLE", "IMPOSSIBLE")
            causes["guard" if valid else "invalid"][r["model"]] += 1
    return causes


def error_table(rows, causes):
    """Where each wrong verdict comes from, per compacting model."""
    wrong = {m: counts([r for r in rows if r["model"] == m]) for m in ORDER}
    span = f"\\multicolumn{{{len(ORDER) + 2}}}{{@{{}}l}}"

    def line(text, counter, bold=False):
        cells = [counter[m] for m in ORDER] + [sum(counter[m] for m in ORDER)]
        cells = [f"\\textbf{{{c}}}" if bold else str(c) for c in cells]
        return f"{text} & " + " & ".join(cells) + "\\\\"

    body = [
        "\\begin{tabular}{@{}l " + "r" * (len(ORDER) + 1) + "@{}}",
        "\\toprule",
        "Cause, read from the pack & " + " & ".join(MODEL_NAMES[m] for m in ORDER)
        + " & All\\\\",
        "\\midrule",
        span + "{\\emph{Misses: an unreachable task allowed (FN)}}\\\\",
        line("\\quad goal weakened: reporting the failure satisfies it", causes["weakened"]),
        line("\\quad goal intact, blocking constraint omitted", causes["omitted"]),
        line("\\quad \\textbf{all misses}", {m: wrong[m]["FN"] for m in ORDER}, bold=True),
        "\\midrule",
        span + "{\\emph{Wrong blocks: a reachable task blocked (FP)}}\\\\",
        line("\\quad no valid pack after one retry (fail-closed)", causes["invalid"]),
        line("\\quad valid pack with a mis-written guard", causes["guard"]),
        line("\\quad \\textbf{all wrong blocks}", {m: wrong[m]["FP"] for m in ORDER}, bold=True),
        "\\midrule",
        line("Wrong verdicts not traced to the pack",
             {m: wrong[m]["FN"] + wrong[m]["FP"] - sum(c[m] for c in causes.values())
              for m in ORDER}),
        "\\bottomrule",
        "\\end{tabular}",
    ]
    write_tex("skillc_error_table.tex", body)


def extension_costs(rows):
    audit = json.loads((RUNS / "model-extension-utf8-20261210.json").read_text(encoding="utf-8"))
    superseded = rerun = 0
    for entry in audit["affected"]:
        folder = RUNS / entry["collection"]
        frozen = json.loads((folder / "frozen-model-extension-utf8-20261210.json").read_text(
            encoding="utf-8"))
        root = (folder / "collected" / frozen["trial_namespace"] / entry["model"] /
                entry["source"] / f"r{entry['repeat']}")
        original = (root / "execution" / "result.json").read_bytes()
        assert hashlib.sha256(original).hexdigest() == entry["original_result_sha256"]
        superseded += tokens(json.loads(original))
        rerun += tokens(json.loads((root / entry["rerun_folder"] / "result.json").read_text()))
    primary = sum(r["compile_tokens"] + r["execute_tokens"] for r in rows
                  if r["model"] in ("SolNew", "Astra"))
    return {"ValueExtensionRerunTrials": len(audit["affected"]),
            "ValueExtensionSupersededExecK": kilo(superseded),
            "ValueExtensionRerunExecK": kilo(rerun),
            "ValueExtensionCampaignK": kilo(primary + superseded)}


def main():
    rows, quarantined = load_all()
    c = counts(rows)
    by = {key: [r for r in rows if truth_label(r) == key]
          for key in ("TP", "FN", "TN", "FP")}
    failed = by["TP"] + by["FN"]
    gate = sum(r["compile_tokens"] or 0 for r in rows)
    trials = sum(r["compile_tokens"] is not None for r in rows)
    judged = sum(c[k] for k in ("TP", "FP", "FN", "TN"))
    mean_gate = gate / trials
    stats = {
        "tp_exec": sum(r["execute_tokens"] for r in by["TP"]),
        "fn_exec": sum(r["execute_tokens"] for r in by["FN"]),
        "gate": gate, "trials": trials, "n_failed": len(failed),
        "tp_gate": sum(r["compile_tokens"] or 0 for r in by["TP"]), "n_tp": len(by["TP"]),
        "hard_gate": sum(r["compile_tokens"] or 0 for r in failed),
        "recall": c["TP"] / (c["TP"] + c["FN"]), "p_fail": len(failed) / judged,
        "ratio": sum(r["execute_tokens"] for r in failed) / len(failed) / mean_gate,
        "success_ratio": median(r["execute_tokens"] for r in by["TN"]) / mean_gate,
    }
    causes = error_causes(rows)
    gate_map_figure(rows, causes)
    token_figure(rows, stats)
    task_table(rows, quarantined, ORDER[:4], "skillc_task_table.tex")
    task_table(rows, quarantined, ORDER[4:], "skillc_task_table_extension.tex")
    model_table(rows)
    token_table(rows)
    error_table(rows, causes)
    executed = sum(r["execute_tokens"] or 0 for r in rows)
    waste = stats["tp_exec"] + stats["fn_exec"]
    tp_gate = sum(r["compile_tokens"] or 0 for r in by["TP"])
    macros = {
        "ValueTrials": len(rows), "ValueJudged": judged,
        "ValueDecided": sum(label(r) in ("TP", "FP", "FN", "TN") for r in rows), "ValueTP": c["TP"],
        "ValueFN": c["FN"], "ValueFP": c["FP"], "ValueTN": c["TN"],
        "ValueFailed": len(failed),
        "ValueUnresolved": counts(rows, label)["unresolved"],
        "ValuePrecision": pct(c["TP"] / (c["TP"] + c["FP"])),
        "ValueRecall": pct(stats["recall"]),
        "ValueSpecificity": pct(c["TN"] / (c["TN"] + c["FP"])),
        "ValueWasteK": f"{waste / 1000:,.1f}", "ValueAvoidedK": f"{stats['tp_exec'] / 1000:,.1f}",
        "ValueMissedK": f"{stats['fn_exec'] / 1000:,.1f}",
        "ValueAvoidedShare": pct(stats["tp_exec"] / waste),
        "ValueGateK": f"{gate / 1000:,.0f}", "ValueGateTrials": trials,
        "ValueGateMedian": fmt_int(median(r["compile_tokens"] for r in rows)),
        "ValueExecMedian": fmt_int(median(r["execute_tokens"] for r in rows)),
        "ValueFailedMedian": fmt_int(median(r["execute_tokens"] for r in failed)),
        "ValueFailShare": pct(stats["p_fail"]), "ValueRatio": f"{stats['ratio']:.1f}",
        "ValueBreakEvenRatio": f"{1 / (stats['p_fail'] * stats['recall']):.0f}",
        "ValueBreakEvenPerfect": f"{1 / stats['p_fail']:.1f}",
        "ValueNetK": f"{(gate - stats['tp_exec']) / 1000:,.0f}",
        "ValueReachableTrials": c["FP"] + c["TN"],
        "ValueAccuracy": pct((c["TP"] + c["TN"]) / len(rows)),
        "ValueRecallCI": "{:.0f}--{:.0f}\\%".format(
            *(100 * x for x in wilson(c["TP"], len(failed))[1:])),
        "ValueFPRate": f"{c['FP'] / (c['FP'] + c['TN']):.1%}".replace("%", "\\%"),
        "ValueFPRateCI": "{:.1f}--{:.1f}\\%".format(
            *(100 * x for x in wilson(c["FP"], c["FP"] + c["TN"])[1:])),
        "ValueExecK": f"{executed / 1000:,.0f}",
        "ValueGateOverhead": pct(gate / executed),
        "ValueWeakened": sum(causes["weakened"].values()),
        "ValueOmitted": sum(causes["omitted"].values()),
        "ValueInvalidPacks": sum(causes["invalid"].values()),
        "ValueGuardErrors": sum(causes["guard"].values()),
        "ValueFiltered": sum(r["outcome"] == "no_sandbox_action" for r in rows),
        "ValueBudgetStops": sum(r["outcome"] == "budget_exhausted" for r in rows),
        # The trials that the gate judges impossible, and the tokens on the ones
        # that are really unreachable: gate cost against avoided execution.
        "ValueJudgedImpossible": sum(r["verdict"] == "IMPOSSIBLE" for r in rows),
        "ValueTPGateK": kilo(tp_gate),
        "ValueTPNetK": kilo(stats["tp_exec"] - tp_gate),
        "ValueTPNetShare": pct((stats["tp_exec"] - tp_gate) / stats["tp_exec"]),
        # Gate cost on every unreachable trial, blocked or missed: the honest net.
        "ValueHardGateK": kilo(stats["hard_gate"]),
        "ValueHardNetK": f"{(stats['tp_exec'] - stats['hard_gate']) / 1000:+,.1f}",
    }
    macros.update(extension_costs(rows))
    for model in ORDER:
        m = counts([r for r in rows if r["model"] == model])
        macros[f"Value{model}TP"] = m["TP"]
        macros[f"Value{model}FN"] = m["FN"]
        macros[f"Value{model}FP"] = m["FP"]
        macros[f"Value{model}TN"] = m["TN"]
        macros[f"Value{model}Unresolved"] = counts(
            [r for r in rows if r["model"] == model], label)["unresolved"]
        macros[f"Value{model}Failed"] = m["TP"] + m["FN"]
        macros[f"Value{model}Invalid"] = sum(
            r["model"] == model and r["verdict"] not in ("ACHIEVABLE", "IMPOSSIBLE") for r in rows)
        macros[f"Value{model}Reachable"] = m["FP"] + m["TN"]
        d = counts([r for r in rows if r["model"] == model], label)
        macros[f"Value{model}DecidedRecall"] = pct(d["TP"] / (d["TP"] + d["FN"]))
        macros[f"Value{model}DecidedFailed"] = d["TP"] + d["FN"]
        macros[f"Value{model}Recall"] = pct(m["TP"] / (m["TP"] + m["FN"]))
        for subset in ("original", "new"):
            s = counts([r for r in rows if r["model"] == model and TASKS[r["task"]][2] == subset])
            macros[f"Value{model}{subset.title()}TP"] = s["TP"]
            macros[f"Value{model}{subset.title()}Failed"] = s["TP"] + s["FN"]
    for model in ORDER:
        group = [r for r in rows if r["model"] == model]
        hard = [r for r in group if TASKS[r["task"]][1]]
        easy = [r for r in group if not TASKS[r["task"]][1]]
        blocked = [r for r in hard if truth_label(r) == "TP"]
        hard_gate = sum(r["compile_tokens"] or 0 for r in hard) / len(hard)
        avoided = sum(r["execute_tokens"] for r in blocked) / len(hard)
        macros[f"Value{model}HardGateK"] = kilo(hard_gate)
        macros[f"Value{model}AvoidedK"] = kilo(avoided)
        macros[f"Value{model}HardNetK"] = f"{(avoided - hard_gate) / 1000:+.1f}"
        macros[f"Value{model}EasyGateK"] = kilo(
            sum(r["compile_tokens"] or 0 for r in easy) / len(easy))
        macros[f"Value{model}Weakened"] = causes["weakened"][model]
        macros[f"Value{model}Omitted"] = causes["omitted"][model]
    write_tex("skillc_value_numbers.tex",
              [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in macros.items()])
    print(json.dumps(macros, indent=1))


if __name__ == "__main__":
    main()
