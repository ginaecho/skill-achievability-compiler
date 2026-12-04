"""Stage the Docker build context for the hosted demo: only what app.py reads.

    python demo/skillc-check-and-monitor/deploy/build_context.py OUT_DIR

Copies src/skillc, the demo's app.py, real_runs.py (imported by app.py), sim_tenant.py (the
simulated tenant a hosted real run calls) and hook_wrapper.py (the monitor's hook, read by the
Copilot path of real_runs.py), static/, tasks/, compaction/ (Act 1's example), environments/
(the folders Act 1 reads, with their MCP configuration files), the environment files the tasks
name (Act 2 and 3 load them), cases_view.py and the case files it reads (case_files),
building_view.py and the bundled building graphs the Building act reads
(examples/building-twin: BUILDING_FILES), paper_view.py and paper/ (the Idea and Text to logic
acts: Figure 2's data, with the recorded packs copied into it), live_view.py (the Live run tab;
without runs/ its recorded run says it is not available), and deploy/selfcheck.py as the demo's
selfcheck.py (the Dockerfile runs it). Never copies benchmark question sets, runs/ or docs/.
OUT_DIR must not exist.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
ROOT = DEMO.parent.parent
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc")
FORBIDDEN_DIRS = {"runs", "docs", "benchmark"}
# The Building act (building_view.py): the bundled buildings and the original campus drawing.
BUILDING_FILES = ("rooms-25.trig", "campus-sketch.txt", "campus-building.trig",
                  "campus-sketch.svg")


def task_files() -> list[Path]:
    """The repository files the demo's tasks load: each task's environment file, and an
    intent base when it is a file rather than a built-in intent name."""
    found = []
    for path in sorted((DEMO / "tasks").glob("*.json")):
        task = json.loads(path.read_text(encoding="utf-8"))
        names = [(task.get("environment") or {}).get("file"),
                 (task.get("intent") or {}).get("base")]
        for name in filter(None, names):
            candidate = (ROOT / name).resolve()
            if candidate.is_file() and ROOT in candidate.parents:
                found.append(candidate)
    return sorted(set(found))


def case_files() -> list[Path]:
    """The files the Real cases act (cases_view.py) reads: the five public skills, their
    recorded packs and results (not the video); the ten Agent 365 workflows and run_cases.py;
    the finance agent's packs and Writer skills. The published incidents need the benchmark
    folder, which the image never carries, so that family says it is not available there."""
    skills = ROOT / "demo" / "real-skill-cases"
    a365 = ROOT / "examples" / "agent365-cases"
    finance = ROOT / "examples" / "hosted-agent-finance"
    found = [skills / "results.json", *sorted(skills.glob("natural-language/*/*")),
             *sorted(skills.glob("generated-packs/*.json")),
             a365 / "run_cases.py", a365 / "summary.json",
             *sorted(p for d in a365.glob("*/case.json") for p in d.parent.iterdir()
                     if p.is_file()),
             *sorted(finance.glob("protocol/*.ce")), *sorted(finance.glob("protocol-variants/*.ce")),
             *sorted(finance.glob("skills/*.md")), *sorted(finance.glob("skills-variants/*.md"))]
    return [p for p in found if p.is_file()]


def check_staged(out: Path) -> None:
    """Refuse a context that holds a held-out set, a run, docs or benchmark data."""
    for p in out.rglob("*"):
        rel = p.relative_to(out)
        if "heldout" in p.name.lower() or FORBIDDEN_DIRS & set(rel.parts[:-1] if p.is_file()
                                                                else rel.parts):
            raise SystemExit(f"refusing: {rel} must not be in the image")


def main(out: Path) -> int:
    if out.exists():
        sys.exit(f"{out} exists; pass a new directory")
    app = out / "app"
    shutil.copytree(ROOT / "src" / "skillc", app / "src" / "skillc", ignore=SKIP)
    dest = app / "demo" / DEMO.name
    dest.mkdir(parents=True)
    for name in ("app.py", "real_runs.py", "sim_tenant.py", "hook_wrapper.py",
                 "building_view.py"):
        shutil.copy2(DEMO / name, dest)
    if (DEMO / "cases_view.py").is_file():          # the Real cases act's server module
        shutil.copy2(DEMO / "cases_view.py", dest)
    shutil.copy2(DEMO / "paper_view.py", dest)      # the Idea and Text to logic acts
    # the Live run tab: in the image it reports the recorded run as not available (runs/ and
    # benchmark/ are never staged) and refuses live runs (they are local only)
    shutil.copy2(DEMO / "live_view.py", dest)
    shutil.copy2(HERE / "selfcheck.py", dest / "selfcheck.py")
    # static/ holds every page file (index.html, building.*, cases.*, paper.*, formal.*);
    # paper/ holds the three cases of the Idea and Text to logic acts (data and byte copies)
    for name in ("static", "tasks", "compaction", "environments", "paper"):
        shutil.copytree(DEMO / name, dest / name, ignore=SKIP)
    files = (task_files() + [ROOT / "examples" / "building-twin" / n for n in BUILDING_FILES]
             + case_files())
    for p in files:
        target = app / p.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    shutil.copy2(HERE / "Dockerfile", out / "Dockerfile")
    check_staged(out)
    print(f"staged {out} ({len(files)} task files)")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    raise SystemExit(main(Path(sys.argv[1]).resolve()))
