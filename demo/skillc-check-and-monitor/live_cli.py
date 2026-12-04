"""Run one lane of a live case in this terminal: with skillc, or without it.

    python live_cli.py with-skillc    [--case K] [--recorded] [--steps] [--session DIR]
    python live_cli.py with-skillc compact [--case K] [--out DIR]
    python live_cli.py with-skillc check PACK_FILE [--case K]
    python live_cli.py without-skillc [--case K] [--recorded] [--session DIR]

Cases: command-development (default), multi-agent-setup, skill-creator.

The work is done here, in this terminal, by the harness scripts/real_skills_pilot.py, the same
calls the demo's Live run tab makes (live_view.live_run): compile_task (the model writes the pack,
the checker decides, one repair round after IMPOSSIBLE), the gate, and execute_task (a fresh agent
with one tool, Python in the harness's container), then the harness's verifier. Every model call
goes through skillc.frontend.providers and its URL guard. A command that calls the model refuses
to start unless SKILLC_ALLOW_MODEL_CALLS is 1 in this terminal. `check` and `--recorded` never
call a model. The run's containers and temporary folder are removed at the end and on Ctrl+C.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import live_terminal as lt  # noqa: E402
import live_view as lv  # noqa: E402

OPT_IN = "SKILLC_ALLOW_MODEL_CALLS"
SESSION = Path(tempfile.gettempdir()).resolve() / "skillc-live-session"
RECEIPT = "receipt.json"
TITLES = lt.TITLES
LANE_OF = {"with-skillc": "skillc", "without-skillc": "alone"}
RECEIPT_PROMPT = ("Answer with one word.", "Reply with the single word: ready.")


class Refusal(Exception):
    """The command cannot start: the message says why and what to do."""


# --- printing ---------------------------------------------------------------------------------

class Out:
    """The terminal: rows as the page prints them, a waiting line that counts seconds."""

    def __init__(self, colour: bool):
        self.screen = lt.Screen(colour)
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.ticker = threading.Thread(target=self._tick, daemon=True)
        self.ticker.start()

    def _tick(self):
        while not self.done.wait(1.0):
            with self.lock:
                self.screen.tick()

    def rows(self, rows: list[dict]):
        with self.lock:
            self.screen.rows(rows)

    def line(self, text: str = "", cls: str = ""):
        self.rows([{"text": t, "cls": cls} for t in str(text).split("\n")])

    def wait(self, text: str | None):
        with self.lock:
            self.screen.set_wait(text)

    def event(self, e: dict):
        """One harness event, printed as the page's terminal prints it."""
        if e.get("lane") == "run":
            if e.get("k") in ("error", "cleanup"):
                self.rows(lt.rows_for(e))
                self.wait(None)
            return
        self.rows(lt.rows_for(e))
        self.wait(lt.wait_after(e))

    def close(self):
        self.done.set()
        with self.lock:
            self.screen.set_wait(None)
            self.screen.clear_wait()
        sys.stdout.flush()


def header(out: Out, c: dict, lane: str, mode: str) -> None:
    info = lv.case_info(c)
    env = info["environment"]
    out.line(f"{TITLES[lane]} · case {info['key']} · model {lv.MODEL}", "strong")
    out.line(mode, "dim")
    out.line(f"Skill:       {info['skill']['name']} (public, {info['skill']['license']} licence)")
    out.line("Request:     " + info["request"]["text"].replace("\n", " "))
    out.line(f"Environment: grants {', '.join(env['grants'])}; one tool, {env['tool']} (Python in "
             "the container).")
    out.line("             " + env["description"].replace("\n", " "), "dim")
    out.line("")


# --- checks before a model call ---------------------------------------------------------------

def opt_in_refusal() -> str:
    return ("This command calls the model claude-opus-5.5, so it runs only when model calls are "
            "allowed in this terminal.\n"
            "  PowerShell:  $env:SKILLC_ALLOW_MODEL_CALLS = \"1\"\n"
            "  cmd:         set SKILLC_ALLOW_MODEL_CALLS=1\n"
            "Then type the command again. To rehearse without a model, add --recorded.")


def preflight(c: dict, *, docker: bool) -> None:
    """Refuse unless the opt-in is set here and the machine has what the run needs."""
    if os.environ.get(OPT_IN) != "1":
        raise Refusal(opt_in_refusal())
    state = lv.machine_state(c["account"], c["image"])
    need = ("docker", "image", "copilot", "signin") if docker else ("copilot", "signin")
    missing = [state[k][1] for k in need if not state[k][0]]
    if missing:
        raise Refusal("Missing on this computer:\n" + "\n".join("  - " + m for m in missing))


def load(key: str) -> dict:
    try:
        return lv.load_case(lv.spec_of(key).key)
    except lv.Missing as e:
        raise Refusal(f"The case's frozen files are not available here: {e}") from e


# --- the text receipt -------------------------------------------------------------------------

def receipt_ok(path: Path) -> bool:
    """The harness's own test of a text receipt (providers.verify_copilot_text_receipt)."""
    from skillc.frontend.providers import verify_copilot_text_receipt
    try:
        verify_copilot_text_receipt(path, lv.MODEL)
        return True
    except (OSError, ValueError):
        return False


def keep_receipt(session: Path, source: Path) -> Path | None:
    """Copy a completed receipt into the session folder if the harness accepts it."""
    if not receipt_ok(source):
        return None
    session.mkdir(parents=True, exist_ok=True)
    target = session / RECEIPT
    shutil.copyfile(source, target)
    return target


def fresh_dir(prefix: str) -> Path:
    d = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    if d.is_relative_to(lv.ROOT.resolve()):
        raise RuntimeError("the work folder must be outside the repository")
    return d


def text_call(c: dict, system: str, user: str, work: Path) -> tuple[str, dict]:
    """One text call exactly as compile_task makes it (same model, 180 s, a fresh folder)."""
    pilot, _ = lv.harness()
    token = lv.github_token(c["account"])
    text, receipt = pilot.copilot_text_session(system, user, lv.MODEL, 180, directory=work,
                                               token=token)
    if any(u.get("isByok") is not False for u in receipt["usage_native"]):
        raise RuntimeError("The call did not report subscription-only inference")
    return text, receipt


def ensure_receipt(out: Out, c: dict, session: Path) -> Path:
    """A receipt the harness accepts: the one an earlier with-skillc or compact run left in the
    session folder, or one short text call made now (its tokens are counted apart)."""
    have = session / RECEIPT
    if have.is_file() and receipt_ok(have):
        out.line("The harness gives a model a tool only after one completed text call with the "
                 f"same model. Using the receipt an earlier with-skillc run left in {session}.",
                 "dim")
        return have
    out.line("The harness gives a model a tool only after one completed text call with the same "
             "model. No receipt from an earlier with-skillc run here, so one short text call "
             f"first: \"{RECEIPT_PROMPT[1]}\"", "dim")
    work = fresh_dir("skillc-live-cli-receipt-")
    try:
        out.wait("waiting for the model...")
        t0 = time.monotonic()
        try:
            text_call(c, *RECEIPT_PROMPT, work / "call-1")
        finally:
            lv.kill_owned(work.name)
        call = work / "call-1"
        u = lv.usage_file(call / "usage.json") if (call / "usage.json").is_file() else None
        out.wait(None)
        kept = keep_receipt(session, call / "receipt.json")
        if kept is None:
            raise RuntimeError("the text call did not leave a receipt the harness accepts")
        tokens = f"{u['total']:,} tokens" if u else "tokens not reported"
        out.line(f"(receipt call: {tokens}, {lt.secs(time.monotonic() - t0)}; counted apart from "
                 "the agent's run)", "dim")
        return kept
    finally:
        shutil.rmtree(work, ignore_errors=True)


# --- the sub-commands -------------------------------------------------------------------------

def run_lane(out: Out, c: dict, lane: str, session: Path) -> int:
    """One lane through live_view.live_run: the harness's calls, its container, its clean-up."""
    run = lv.Run(c["spec"].key)
    receipt = None
    kept: list[Path] = []
    if lane == "alone":
        receipt = ensure_receipt(out, c, session)

    def on_receipt(path: Path):
        if not kept:
            k = keep_receipt(session, path)
            if k:
                kept.append(k)

    lv.live_run(run, out.event, lanes=(lane,), receipt=receipt,
                on_receipt=on_receipt if lane == "skillc" else None)
    if kept:
        out.line(f"(the first call's receipt is kept in {session} for without-skillc)", "dim")
    return 0


def compact(out: Out, c: dict, folder: Path, session: Path) -> int:
    """Step 1 of --steps: the model writes the pack (compile_task's first call, the same
    prompts); the pack goes to a file. No check here: that is step 2."""
    pilot, _ = lv.harness()
    from skillc.frontend.runtime import Runtime
    rt = Runtime.from_dict(c["runtime"])
    system, user = pilot.ce_runtime_messages(c["nl"], rt, version="p2g++")
    work = fresh_dir("skillc-live-cli-compact-")
    t0 = time.monotonic()
    try:
        out.event({"lane": "skillc", "k": "call", "n": 1, "round": "first", "t": 0.0})
        try:
            text, _ = text_call(c, system, user, work / "call-1")
        finally:
            lv.kill_owned(work.name)
        call = work / "call-1"
        u = lv.usage_file(call / "usage.json") if (call / "usage.json").is_file() else None
        out.event({"lane": "skillc", "k": "pack", "n": 1, "t": round(time.monotonic() - t0, 2),
                   "sentences": lv.read_pack(c, text)["sentences"], "usage": u})
        out.wait(None)
        folder.mkdir(parents=True, exist_ok=True)
        pack = folder / f"{c['spec'].key}.pack.txt"
        pack.write_text(text, encoding="utf-8")
        keep_receipt(session, call / "receipt.json")
        out.line(f"The pack is in {pack}", "info strong")
        out.line(f"Next, with no model: python live_cli.py with-skillc check \"{pack}\" --case "
                 f"{c['spec'].key}", "dim")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def check(out: Out, c: dict, pack: Path) -> int:
    """Step 2 of --steps: the checker on a pack file. No model, no opt-in, milliseconds."""
    text = pack.read_text(encoding="utf-8")
    r = lv.check_now(c, text)
    out.event({"lane": "skillc", "k": "pack", "n": 1, "t": 0.0, "sentences": r["sentences"]})
    out.event({"lane": "skillc", "k": "check", "n": 1, "t": round(r["ms"] / 1000, 3),
               "label": r["label"], "code": r.get("code"), "detail": r.get("detail"),
               "ms": r["ms"], "reason": r["reason"], "blocked": r.get("blocked") or {}})
    if r["label"] == "IMPOSSIBLE":
        out.event({"lane": "skillc", "k": "gate", "open": False,
                   "text": "The gate blocks: the agent is not started."})
    elif r["label"].startswith("ACHIEVABLE"):
        out.event({"lane": "skillc", "k": "gate", "open": True,
                   "text": "the agent may start (with-skillc runs it as the harness does)."})
    out.wait(None)
    out.line("No model call: the checker is a deterministic program. Run it again and it says the "
             "same.", "dim")
    return 0 if r["label"] != "INVALID" else 1


def recorded(out: Out, c: dict, lane: str, pace: float) -> int:
    """The recorded trial of the case, this lane only, at the page's pace. No model, no Docker."""
    view = lv.recorded_view(c["spec"].key)
    if not view.get("available"):
        raise Refusal(view.get("why") or "The recorded run is not available here.")
    date = (view["events"][0].get("origin") or {}).get("date") or "an earlier day"
    out.line(f"recorded on {date}, not run now", "warn strong")
    header(out, c, lane, "A replay of the recorded trial: no model call, no Docker.")
    for e in view["events"]:
        if e.get("lane") != lane:
            continue
        out.event(e)
        time.sleep(lv.PACE.get(e.get("k"), 0.9) * pace)
    out.wait(None)
    return 0


def steps_text(key: str) -> str:
    return ("Step by step, for the same case:\n"
            f"  python live_cli.py with-skillc compact --case {key}\n"
            f"      the model writes the pack; it is saved to a file (needs {OPT_IN}=1)\n"
            f"  python live_cli.py with-skillc check <the pack file> --case {key}\n"
            "      the checker decides, with no model and no opt-in; repeat it as often as you "
            "like\n"
            "The one-command form also runs the repair round and the gate.")


# --- main -------------------------------------------------------------------------------------

def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="live_cli.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="lane", required=True)
    for name, help_ in (("with-skillc", "the model writes the pack, the checker decides, the "
                                        "gate opens or blocks"),
                        ("without-skillc", "a fresh agent tries the task in the container")):
        p = sub.add_parser(name, help=help_)
        if name == "with-skillc":
            p.add_argument("step", nargs="?", choices=("compact", "check"),
                           help="run one step: compact (model), or check PACK_FILE (no model)")
            p.add_argument("pack", nargs="?", type=Path, help="the pack file, for check")
            p.add_argument("--steps", action="store_true",
                           help="print the step-by-step commands for this case")
            p.add_argument("--out", type=Path, default=None,
                           help="the folder compact writes the pack to (default: the session)")
        p.add_argument("--case", default=lv.DEFAULT_CASE, choices=list(lv.CASES))
        p.add_argument("--recorded", action="store_true",
                       help="replay the recorded trial of the case: no model, no Docker")
        p.add_argument("--pace", type=float, default=1.0, help=argparse.SUPPRESS)
        p.add_argument("--session", type=Path, default=SESSION,
                       help="where the first call's receipt is kept between the two commands")
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    lane = LANE_OF[a.lane]
    step = getattr(a, "step", None)
    if step == "check" and a.pack is None:
        parser().error("check needs the pack file")
    colour = lt.console_setup(TITLES[lane], None)
    out = Out(colour)
    code = 0
    try:
        if getattr(a, "steps", False):
            out.line(steps_text(a.case))
            return 0
        if step == "check":
            c = load(a.case)
            header(out, c, lane, "Check only: no model call, no opt-in needed.")
            return check(out, c, a.pack)
        if a.recorded:
            return recorded(out, load(a.case), lane, a.pace)
        c = load(a.case)
        preflight(c, docker=step != "compact")
        if step == "compact":
            header(out, c, lane, "Live: step 1, the model writes the pack.")
            return compact(out, c, a.out or a.session, a.session)
        header(out, c, lane, "Live: real model calls with claude-opus-5.5 now.")
        return run_lane(out, c, lane, a.session)
    except Refusal as e:
        out.line(str(e), "bad")
        code = 2
    except KeyboardInterrupt:
        out.line("Stopped: you pressed Ctrl+C. The run's processes, containers and temporary "
                 "folder were removed.", "bad strong")
        code = 130
    finally:
        out.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
