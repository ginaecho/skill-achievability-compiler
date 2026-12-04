"""Run one lane of a live case in this terminal: with skillc, or the agent alone.

    python live_cli.py with-skillc [--case K] [--recorded] [--steps] [--show-prompt]
    python live_cli.py with-skillc compact [--case K] [--out DIR] [--show-prompt]
    python live_cli.py with-skillc check PACK_FILE [--case K]
    python live_cli.py run-agent [--model claude-opus-5.5] [--case K] [--recorded] [--show-prompt]
    python live_cli.py without-skillc ...     (the same as run-agent; kept as an alias)

Cases: command-development (default), multi-agent-setup, skill-creator.

The work is done here, in this terminal, by the harness scripts/real_skills_pilot.py, the same
calls the demo's Live run tab makes (live_view.live_run): compile_task (the model writes the pack,
the checker decides, one repair round after IMPOSSIBLE), the gate, and execute_task (a fresh agent
with one tool, Python in the harness's container), then the harness's verifier. Both lanes print
the same numbered procedure: 1. the skill file they load, 2. the request, then what the lane does.
Every model call goes through skillc.frontend.providers and its URL guard. A command that calls
the model refuses to start unless SKILLC_ALLOW_MODEL_CALLS is 1 in this terminal. `check`,
`--recorded` and `--show-prompt` by themselves never call a model. The run's containers and
temporary folder are removed at the end and on Ctrl+C.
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
TITLES = {"skillc": "With skillc", "alone": f"Agent run · {lv.MODEL}"}
LANE_OF = {"with-skillc": "skillc", "run-agent": "alone", "without-skillc": "alone"}
RECEIPT_PROMPT = ("Answer with one word.", "Reply with the single word: ready.")
RECEIPT_RULE = ("Receipt: the harness gives a model its tool only after one completed text call "
                "with the same model.")
NOT_USED = "skillc was not used in this run."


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

    def text(self, text: str, cls: str = ""):
        """Indented under a numbered step."""
        self.rows([{"text": ("   " + t) if t else "", "cls": cls}
                   for t in str(text).split("\n")])

    def step(self, n: int, title: str):
        self.line(f"{n}. {title}", "strong")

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


class Steps:
    """Passes the harness's events to the terminal, with the numbered step before the first
    event of each later step. The agent lane's own steps 3 and 4 are printed before the run, so
    its one-sentence "agent" line is not repeated."""
    MARKS = {"skillc": {"check": (5, "The checker decides"), "gate": (6, "The gate")},
             "alone": {"tool": (5, "The agent works"), "result": (5, "The agent works"),
                       "final": (5, "The agent works"), "verify": (6, "Check the result")}}

    def __init__(self, out: Out, lane: str):
        self.out, self.lane, self.done = out, lane, set()

    def __call__(self, e: dict):
        k = e.get("k")
        if e.get("lane") == self.lane:
            if self.lane == "alone" and k in ("agent", "wait"):
                self.out.wait(lt.wait_after(e))
                return
            mark = self.MARKS[self.lane].get(k)
            if mark and mark[0] not in self.done:
                self.done.add(mark[0])
                self.out.step(*mark)
                if self.lane == "skillc" and mark[0] == 5:
                    self.out.text("skillc.checker.check on the pack: a deterministic program, "
                                  "no model call", "dim")
        self.out.event(e)


# --- the numbered procedure: facts from the case's files and the harness ----------------------

def title(out: Out, c: dict, lane: str, mode: str) -> None:
    key = c["spec"].key
    out.line(f"Agent run · {lv.MODEL} · case {key}" if lane == "alone" else
             f"With skillc · case {key} · model {lv.MODEL}", "strong")
    out.line(mode, "dim")


def skill_line(c: dict) -> str:
    skill = c["skill"]
    return (f"{c['skill_origin']['file']} · {len(skill.decode('utf-8').splitlines())} lines · "
            f"SHA-256 {lv.digest(skill)[:16]}")


def load_steps(out: Out, c: dict) -> None:
    """Steps 1 and 2: the same lines in both lanes."""
    info = lv.case_info(c)
    out.step(1, "Load the skill")
    out.text(skill_line(c))
    out.text(f"the public skill {info['skill']['name']} ({info['skill']['license']} licence), "
             "read as text", "dim")
    out.step(2, "Load the request")
    out.text(info["request"]["text"])


def show_prompt(out: Out, c: dict, system: str, user: str, recorded: bool) -> None:
    """The two texts as the provider sends them (after the URL guard)."""
    if recorded:
        out.text("The prompt is not recorded in the trial files. Below is the text the "
                 "harness's code builds now for this case. " + lv.harness_drift(c)["text"],
                 "warn")
    s, u, n = lv.as_sent(system, user)
    out.text(f"--- system text, as sent ({len(s):,} characters) ---", "dim")
    out.text(s, "code")
    out.text(f"--- user text, as sent ({len(u):,} characters) ---", "dim")
    out.text(u, "code")
    out.text(f"--- end. The URL guard put {n} placeholder{'s' if n != 1 else ''} such as [url-1] "
             "in place of links, host names and e-mail addresses; the provider sends both texts "
             "in one JSON body. ---", "dim")


def skillc_steps(out: Out, c: dict, *, prompt: bool, recorded: bool, pack_file=None) -> None:
    """Steps 3 and 4 of the skillc lane: the environment description the checker gets, and what
    the model gets to write the pack (compile_task's builder, ce_runtime_messages)."""
    rt = c["runtime"]
    out.step(3, "Load the environment description")
    out.text(rt["description"], "dim")
    for tool, text in rt["tools"].items():
        out.text(f"tool {tool}: {text}")
    out.text("granted:     " + ", ".join(rt["grants"]))
    out.text("not granted: " + ", ".join(rt["lacks"]))
    out.text("The checker reads this description. This step starts no container.", "dim")
    if pack_file is not None:
        out.step(4, "The pack")
        out.text(f"read from {pack_file}: no model call")
        return
    system, user = lv.compaction_prompt(c)
    if recorded and lv.harness_drift(c)["files"]:
        out.line("(Step 4 is read from the harness's code now. " + lv.harness_drift(c)["text"]
                 + ")", "dim")
    out.step(4, "The model writes the pack")
    has = (c["skill"].decode("utf-8") in user and c["case"]["task_request"] in user
           and rt["description"] in system)
    out.text(f"model {lv.MODEL}; system text {len(system):,} characters, user text "
             f"{len(user):,} characters")
    if has:
        out.text("The system text holds the harness's pack instructions and the environment "
                 "description; the user text holds the skill and the request. They are built "
                 "from these alone: no recorded pack, no verdict.", "dim")
    if prompt:
        show_prompt(out, c, system, user, recorded)
    else:
        out.text("(--show-prompt prints both texts as they are sent)", "dim")


def agent_steps(out: Out, c: dict, *, prompt: bool, recorded: bool) -> dict:
    """Steps 3 and 4 of the agent lane, from execute_task itself (lv.agent_setup: no container,
    no model)."""
    s = lv.agent_setup(c)
    f = s["flags"]
    if recorded and lv.harness_drift(c)["files"]:
        out.line("(Steps 3 and 4 are read from the harness's code now. "
                 + lv.harness_drift(c)["text"] + ")", "dim")
    out.step(3, "Start the environment")
    img = s["image"]
    out.text(f"container image {img[:30]}…" + (" (the image the case's manifest names)"
                                              if img == c["image"] else ""))
    facts = []
    if f.get("--user"):
        facts.append(f"user {f['--user'][0]}")
    if f.get("--read-only"):
        facts.append("read-only root filesystem")
    if f.get("--network") == ["none"]:
        facts.append("no network")
    if f.get("--cap-drop"):
        facts.append(f"capabilities dropped: {', '.join(f['--cap-drop'])}")
    out.text(" · ".join(facts))
    limits = [f"{f['--cpus'][0]} CPU" if f.get("--cpus") else "",
              f"{f['--memory'][0]} memory" if f.get("--memory") else "",
              f"at most {f['--pids-limit'][0]} processes" if f.get("--pids-limit") else ""]
    tmp = [t.split(":")[0] for t in f.get("--tmpfs", [])]
    out.text(", ".join(x for x in limits if x) + "; empty in-memory folders " + ", ".join(tmp))
    for name in s["inputs"]:
        out.text(f"/inputs/{name}  {len(c['original'][name]):,} bytes, root-owned, read-only "
                 "to the agent")
        if name in s["writable"]:
            out.text(f"/work/{name}  a copy the agent may write")
    out.text(f"one tool, {s['tool']['name']}: {s['tool']['description']}")
    out.step(4, "Start the agent")
    out.text(f"model {s['model']}: a fresh session with that one tool, at most {s['timeout']} s")
    exact = s["user"] == c["nl"] + "\n\nRuntime:\n" + json.dumps(c["runtime"])
    if exact:
        out.text("It receives exactly the skill and the request, with the environment "
                 "description; no pack and no verdict.")
    out.text(f"system text {len(s['system']):,} characters (the harness's fixed instructions), "
             f"user text {len(s['user']):,} characters", "dim")
    if prompt:
        show_prompt(out, c, s["system"], s["user"], recorded)
    else:
        out.text("(--show-prompt prints both texts as they are sent)", "dim")
    return s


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
        out.text(f"{RECEIPT_RULE} Reusing the one in {session} (from an earlier with-skillc "
                 "run).", "dim")
        return have
    out.text(f"{RECEIPT_RULE} None is kept in {session}, so one short text call first: "
             f"\"{RECEIPT_PROMPT[1]}\"", "dim")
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
        out.text(f"(receipt call: {tokens}, {lt.secs(time.monotonic() - t0)}; counted apart from "
                 "the agent's run)", "dim")
        return kept
    finally:
        shutil.rmtree(work, ignore_errors=True)


# --- the sub-commands -------------------------------------------------------------------------

def run_lane(out: Out, c: dict, lane: str, session: Path, receipt: Path | None = None) -> int:
    """One lane through live_view.live_run: the harness's calls, its container, its clean-up."""
    run = lv.Run(c["spec"].key)
    kept: list[Path] = []

    def on_receipt(path: Path):
        if not kept:
            k = keep_receipt(session, path)
            if k:
                kept.append(k)

    lv.live_run(run, Steps(out, lane), lanes=(lane,), receipt=receipt,
                on_receipt=on_receipt if lane == "skillc" else None)
    if kept:
        out.line(f"(the first call's receipt is kept in {session} for run-agent)", "dim")
    if lane == "alone":
        out.line(NOT_USED, "dim")
    return 0


def compact(out: Out, c: dict, folder: Path, session: Path) -> int:
    """Step 1 of --steps: the model writes the pack (compile_task's first call, the same
    prompts); the pack goes to a file. No check here: that is step 2."""
    system, user = lv.compaction_prompt(c)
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
    emit = Steps(out, "skillc")
    emit({"lane": "skillc", "k": "pack", "n": 1, "t": 0.0, "sentences": r["sentences"]})
    emit({"lane": "skillc", "k": "check", "n": 1, "t": round(r["ms"] / 1000, 3),
          "label": r["label"], "code": r.get("code"), "detail": r.get("detail"),
          "ms": r["ms"], "reason": r["reason"], "blocked": r.get("blocked") or {}})
    if r["label"] == "IMPOSSIBLE":
        emit({"lane": "skillc", "k": "gate", "open": False,
              "text": "The gate blocks: the agent is not started."})
    elif r["label"].startswith("ACHIEVABLE"):
        emit({"lane": "skillc", "k": "gate", "open": True,
              "text": "the agent may start (with-skillc runs it as the harness does)."})
    out.wait(None)
    out.line("No model call: the checker is a deterministic program. Run it again and it says the "
             "same.", "dim")
    return 0 if r["label"] != "INVALID" else 1


def recorded(out: Out, c: dict, lane: str, pace: float, prompt: bool) -> int:
    """The recorded trial of the case, this lane only, at the page's pace. No model, no Docker."""
    view = lv.recorded_view(c["spec"].key)
    if not view.get("available"):
        raise Refusal(view.get("why") or "The recorded run is not available here.")
    date = (view["events"][0].get("origin") or {}).get("date") or "an earlier day"
    out.line(f"recorded on {date}, not run now", "warn strong")
    title(out, c, lane, "A replay of the recorded trial: no model call, no Docker.")
    load_steps(out, c)
    if lane == "alone":
        agent_steps(out, c, prompt=prompt, recorded=True)
        out.text(f"{RECEIPT_RULE} The harness's run_trials checked one before this trial.",
                 "dim")
    else:
        skillc_steps(out, c, prompt=prompt, recorded=True)
    emit = Steps(out, lane)
    for e in view["events"]:
        if e.get("lane") != lane:
            continue
        emit(e)
        time.sleep(lv.PACE.get(e.get("k"), 0.9) * pace)
    out.wait(None)
    if lane == "alone":
        out.line(NOT_USED, "dim")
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
                        ("run-agent", "an agent gets the skill and the request and does the "
                                      "task in the container"),
                        ("without-skillc", "the same as run-agent")):
        p = sub.add_parser(name, help=help_)
        if name == "with-skillc":
            p.add_argument("step", nargs="?", choices=("compact", "check"),
                           help="run one step: compact (model), or check PACK_FILE (no model)")
            p.add_argument("pack", nargs="?", type=Path, help="the pack file, for check")
            p.add_argument("--steps", action="store_true",
                           help="print the step-by-step commands for this case")
            p.add_argument("--out", type=Path, default=None,
                           help="the folder compact writes the pack to (default: the session)")
        else:
            p.add_argument("--model", default=lv.MODEL, choices=[lv.MODEL],
                           help=f"the agent's model (only {lv.MODEL})")
        p.add_argument("--case", default=lv.DEFAULT_CASE, choices=list(lv.CASES))
        p.add_argument("--recorded", action="store_true",
                       help="replay the recorded trial of the case: no model, no Docker")
        p.add_argument("--show-prompt", action="store_true",
                       help="print the exact system and user text the model is sent")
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
            title(out, c, lane, "Check only: no model call, no opt-in needed.")
            load_steps(out, c)
            skillc_steps(out, c, prompt=False, recorded=False, pack_file=a.pack)
            return check(out, c, a.pack)
        if a.recorded:
            return recorded(out, load(a.case), lane, a.pace, a.show_prompt)
        c = load(a.case)
        preflight(c, docker=step != "compact")
        if step == "compact":
            title(out, c, lane, "Live: step 1, the model writes the pack.")
            load_steps(out, c)
            skillc_steps(out, c, prompt=a.show_prompt, recorded=False)
            return compact(out, c, a.out or a.session, a.session)
        title(out, c, lane, "Live: real model calls with claude-opus-5.5 now.")
        load_steps(out, c)
        if lane == "alone":
            agent_steps(out, c, prompt=a.show_prompt, recorded=False)
            receipt = ensure_receipt(out, c, a.session)
            return run_lane(out, c, lane, a.session, receipt)
        skillc_steps(out, c, prompt=a.show_prompt, recorded=False)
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
