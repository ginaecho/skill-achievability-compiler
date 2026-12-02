"""Stage the Docker build context for the hosted demo: only what app.py reads.

    python demo/skillc-check-and-monitor/deploy/build_context.py OUT_DIR

Copies src/skillc, scripts/question_frontend.py, the demo's app.py, real_runs.py (imported by
app.py), sim_tenant.py (the simulated tenant a hosted real run calls) and hook_wrapper.py (the
monitor's hook, read by the Copilot path of real_runs.py), static/, tasks/,
questions/examples.json and the recordings in questions/recorded/, the environment files the
tasks name (Act 2 and 3 load them), and deploy/selfcheck.py as the demo's selfcheck.py (the
Dockerfile runs it). Never copies benchmark question sets, runs/ or docs/. OUT_DIR must not
exist.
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
    (app / "scripts").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / "question_frontend.py", app / "scripts")
    dest = app / "demo" / DEMO.name
    dest.mkdir(parents=True)
    for name in ("app.py", "real_runs.py", "sim_tenant.py", "hook_wrapper.py"):
        shutil.copy2(DEMO / name, dest)
    shutil.copy2(HERE / "selfcheck.py", dest / "selfcheck.py")
    for name in ("static", "tasks"):
        shutil.copytree(DEMO / name, dest / name, ignore=SKIP)
    (dest / "questions").mkdir()
    shutil.copy2(DEMO / "questions" / "examples.json", dest / "questions")
    recorded = sorted((DEMO / "questions" / "recorded").glob("*.json"))
    if recorded:
        (dest / "questions" / "recorded").mkdir()
        for p in recorded:
            shutil.copy2(p, dest / "questions" / "recorded")
    files = task_files()
    for p in files:
        target = app / p.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    shutil.copy2(HERE / "Dockerfile", out / "Dockerfile")
    check_staged(out)
    print(f"staged {out} ({len(recorded)} recorded questions, {len(files)} task files)")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    raise SystemExit(main(Path(sys.argv[1]).resolve()))
