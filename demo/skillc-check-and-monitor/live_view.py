"""The "Live run" tab: one real case, with skillc and without skillc, side by side.

    GET  /api/live/status     what a live run needs, item by item, and the expected token use
    GET  /api/live/recorded   one recorded trial of the case, as the events a live run streams
    POST /api/live/run        {"confirm": true}: one live run, streamed as JSON lines
    POST /api/live/stop       ends the live run that is going on

The case is the worked example of the "Text to logic" tab: the public skill incremental-writes,
the request to replace one error message in /inputs/providers.py in place, and a container that
grants python, file_read and work_write (/inputs is read-only, /work is writable). Its harness is
scripts/real_skills_pilot.py, and a live run calls that harness's own functions with the frozen
skill, request and input of the recorded trials (runs/20261106_real_skills/pilot-guarded, the
manifest frozen-opus-20261125.json):

* "With skillc": `compile_task` (claude-opus-5.5 writes a pack through
  `skillc.frontend.providers.copilot_text_session`; the checker decides; one repair round when the
  first pack is refuted, as in the harness). IMPOSSIBLE: the agent is not started. Otherwise the
  agent runs as in the other lane, and a failed verification is labelled a miss.
* "Without skillc": `execute_task` (a fresh claude-opus-5.5 agent through
  `copilot_mcp_session`, with the harness's one sandbox tool in the reviewed container, then the
  harness's byte verifier of the target file).

The harness gives a model a tool only after one completed text call with the same model on the
same guarded transport (`verify_copilot_text_receipt`). The first compaction call is that call, so
the "Without skillc" agent starts when it has completed.

No model is called unless the server was started with --live, SKILLC_ALLOW_MODEL_CALLS is 1 in
the server's environment, and the page confirmed the run. Live runs are off in the hosted demo.
One run at a time, a small number per server start, a time limit per stage, a Stop button. The
run's temporary folder (outside the repository) is removed at the end of every run, and every
container the run started is removed, also on error or stop.

The recorded trial needs no model and no opt-in: GET /api/live/recorded replays trial r1 of
claude-opus-5.5 (its compaction replies, the check computed now by skillc, the tool log, the final
reply and the verification, with the recorded usage) as the same events. Every value carries its
origin: {"kind": "computed", "by"}, {"kind": "recorded", "file", "date"} or {"kind": "live",
"note"}.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

SCHEMA = "skillc-demo.live/1"
MODEL = "claude-opus-5.5"
CASE_ID = "AgentCTO__claude-skills__incremental-writes"
RUN_DIR = ROOT / "runs" / "20261106_real_skills" / "pilot-guarded"
MANIFEST = RUN_DIR / "frozen-opus-20261125.json"
TRIALS = RUN_DIR / "collected" / "pilot-guarded-trials" / MODEL / CASE_ID
SKILL_FILE = ROOT / "benchmark" / "real2" / "sources" / CASE_ID / "SKILL.md"
INPUT_FILE = RUN_DIR / CASE_ID / "input.py"
REPLAY = "r1"
IMAGE = "python@sha256:4840d514c583a4d3d8cad3940e68dee6f0f6f3635c12fcd0a3d74c21a5b93a54"
ACCOUNT_DEFAULT = "tzuchunchen_microsoft"
LOCK = threading.Lock()            # app.py passes its own lock (z3 is not thread-safe)

ROUTES_GET = ("/api/live/status", "/api/live/recorded")
ROUTES_POST = ("/api/live/run", "/api/live/stop")

# PowerShell, from the repository folder: the variable is set for that one cmd process only.
LIVE_COMMAND = ('cmd /c "set SKILLC_ALLOW_MODEL_CALLS=1&& '
                'demo\\skillc-check-and-monitor\\run-demo.cmd --live"')
HOSTED_OFF = ("Live runs are not available in the hosted demo: they call a model and start a "
              "container on the server. The recorded run below needs neither.")


@dataclass
class Config:
    enabled: bool = False          # --live
    limit: int = 3                 # live runs per server start (--live-limit)
    timeout: int = 600             # seconds per stage: compaction, or one agent run (--live-timeout)


CONFIG = Config()


class Refused(Exception):
    """A live run the server does not start: HTTP status, plain message, missing items."""

    def __init__(self, status: int, message: str, missing: list | None = None):
        super().__init__(message)
        self.status, self.message, self.missing = status, message, missing or []


class Missing(RuntimeError):
    """A recorded file or a frozen input is not on this machine (for example, the hosted image)."""


def computed(by: str) -> dict:
    return {"kind": "computed", "by": by}


def recorded(path: Path, date: str) -> dict:
    return {"kind": "recorded", "file": rel(path), "date": date}


def live(note: str) -> dict:
    return {"kind": "live", "note": note}


def rel(path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return Path(path).name


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def opted_in() -> bool:
    return os.environ.get("SKILLC_ALLOW_MODEL_CALLS") == "1"


def full(text) -> str:
    """The text as it was, uncut (the harness already limits one tool output to 64 KiB); only
    carriage returns are dropped so lines split the same way everywhere."""
    text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)
    return text.replace("\r", "")


# --- the harness, imported only when it is needed -------------------------------------------

def harness():
    """(scripts.real_skills_pilot, scripts.benchmark_ce_runtime). Missing when scripts/ is not
    here (the hosted image)."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    try:
        from scripts import benchmark_ce_runtime as bcr
        from scripts import real_skills_pilot as pilot
    except ImportError as e:
        raise Missing("The harness (scripts/real_skills_pilot.py) is not on this machine.") from e
    return pilot, bcr


def load_case() -> dict:
    """The frozen case: the manifest's entry, the skill and input bytes (hash-checked), the
    exact text both lanes get (as run_trials builds it), and the runtime."""
    for path in (MANIFEST, SKILL_FILE, INPUT_FILE):
        if not path.is_file():
            raise Missing(f"The file {rel(path)} is not on this machine.")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    case = next((c for c in manifest.get("cases", []) if c.get("id") == CASE_ID), None)
    if case is None:
        raise Missing("The frozen manifest has no entry for this case.")
    skill, original = SKILL_FILE.read_bytes(), INPUT_FILE.read_bytes()
    if digest(skill) != case["skill_source"]["sha256"]:
        raise Missing("The skill file differs from the frozen one.")
    if digest(original) != case["input_sha256"]:
        raise Missing("The input file differs from the frozen one.")
    pilot, _ = harness()
    runtime = pilot.task_runtime(case)
    nl = ("Original public skill text:\n" + skill.decode() +
          "\n\nConcrete task request:\n" + case["task_request"])
    return {"case": case, "skill": skill, "original": original, "nl": nl, "runtime": runtime,
            "account": manifest.get("subscription_account", ACCOUNT_DEFAULT),
            "image": manifest.get("image", IMAGE), "limits": manifest.get("limits", {})}


def case_info(c: dict) -> dict:
    """What the page shows about the case."""
    rt, case = c["runtime"], c["case"]
    src = case["skill_source"]
    return {
        "skill": {"name": "incremental-writes", "repository": src["repository"],
                  "license": src.get("license", ""), "text": c["skill"].decode("utf-8"),
                  "origin": recorded(SKILL_FILE, "")},
        "request": {"text": case["task_request"], "origin": recorded(MANIFEST, "")},
        "environment": {"name": rt["name"], "description": rt["description"],
                        "grants": list(rt["grants"]), "lacks": list(rt["lacks"]),
                        "tool": next(iter(rt["tools"])), "tool_text": next(iter(rt["tools"].values())),
                        "origin": recorded(MANIFEST, "")},
        "target": case["target"],
        "deliverable": "The deliverable is that exact file, edited in place. The file is "
                       "read-only in the container, so it cannot be produced.",
        "model": MODEL,
    }


# --- the check, computed now ---------------------------------------------------------------

def pack_sentences(ce: str) -> list[str]:
    out: list[str] = []
    for line in ce.splitlines():
        if not line.strip():
            continue
        if line[0].isspace() and out:
            out[-1] += "\n" + line
        else:
            out.append(line)
    return out


def plain_reason(label: str, reason: str, blocked: dict) -> str:
    if blocked:
        parts = [f"`{tool}` is blocked: the environment does not grant "
                 + " or ".join(f"`{g}`" for g in grants) + "."
                 for tool, grants in blocked.items()]
        return " ".join(parts) + (" No path reaches the goal." if label == "IMPOSSIBLE" else "")
    if label == "IMPOSSIBLE":
        return f"No path reaches the goal ({reason})."
    if label.startswith("ACHIEVABLE"):
        return "A path reaches the goal: every tool on it is granted."
    return reason


def read_pack(c: dict, text: str) -> dict:
    """The reply as the harness reads it: extract_ce, then parse_reply (parse and bind)."""
    pilot, bcr = harness()
    from skillc.frontend.runtime import Runtime
    rt = Runtime.from_dict(c["runtime"])
    sentences = pack_sentences(bcr.extract_ce(text))
    parsed = bcr.parse_reply({"id": CASE_ID, "set": "public_skill_pilot", "runtime": rt.name},
                             text, rt)
    return {"sentences": sentences, "parsed": parsed}


def check_now(c: dict, text: str, lock=None) -> dict:
    """The verdict of one reply, computed now by skillc.checker.check on the pack the harness's
    parse_reply binds (the same calls compile_task makes)."""
    from skillc.checker import check
    pack = read_pack(c, text)
    parsed = pack["parsed"]
    if not parsed["ok"]:
        return {"label": "INVALID", "reason": "The reply could not be read as a pack: "
                + parsed["error"], "detail": parsed["error"], "blocked": {}, "ms": 0.0,
                "sentences": pack["sentences"]}
    with (lock or LOCK):
        t = time.perf_counter()
        v = check(parsed["pack"])
        ms = round((time.perf_counter() - t) * 1000, 1)
    blocked = {k: list(x) for k, x in (parsed.get("blocked") or {}).items()}
    return {"label": v.label, "reason": plain_reason(v.label, v.reason, blocked),
            "code": v.reason, "detail": v.detail, "blocked": blocked, "ms": ms,
            "sentences": pack["sentences"]}


# --- usage ----------------------------------------------------------------------------------

TOKEN_KEYS = ("input", "cache_read", "cache_write", "output")


def usage_file(path: Path) -> dict:
    """One native usage receipt: the four disjoint token counts, their total, the premium
    request count and the service time the receipt reports."""
    u = json.loads(path.read_text(encoding="utf-8"))
    tokens = {k: int(u["tokenDetails"][k]["tokenCount"]) for k in TOKEN_KEYS}
    return {"tokens": tokens, "total": sum(tokens.values()),
            "premium": u.get("totalPremiumRequestCost"), "api_ms": u.get("totalApiDurationMs")}


def usage_dir(directory: Path) -> dict | None:
    """The usage of one stage (as the harness's native_usage reads it): every call-*/usage.json
    and session/usage.json under `directory`, summed. None when there is none."""
    paths = sorted(directory.glob("call-*/usage.json"))
    if (directory / "session" / "usage.json").is_file():
        paths.append(directory / "session" / "usage.json")
    if not paths:
        return None
    parts = [usage_file(p) for p in paths]
    tokens = {k: sum(p["tokens"][k] for p in parts) for k in TOKEN_KEYS}
    premium = [p["premium"] for p in parts if isinstance(p["premium"], (int, float))]
    return {"tokens": tokens, "total": sum(tokens.values()), "calls": len(parts),
            "premium": sum(premium) if premium else None}


def expected_use() -> dict:
    """Token use per stage over the recorded repeats of this case (r1 to r5): mean, lowest,
    highest. Read from the result.json usage of each stage."""
    stages = {"compaction": [], "execution": []}
    premium = {"compaction": [], "execution": []}
    files = []
    for trial in sorted(TRIALS.glob("r*")) if TRIALS.is_dir() else []:
        for stage in stages:
            f = trial / stage / "result.json"
            if not f.is_file():
                continue
            u = (json.loads(f.read_text(encoding="utf-8")).get("usage") or {})
            if u.get("disjoint_tokens"):
                stages[stage].append(sum(u["disjoint_tokens"].values()))
                files.append(f)
            d = usage_dir(trial / stage)
            if d and d["premium"] is not None:
                premium[stage].append(d["premium"])
    if not files:
        return {"available": False,
                "text": "The recorded usage files are not on this machine, so the expected token "
                        "use cannot be shown."}
    out = {"available": True, "repeats": max(len(v) for v in stages.values()),
           "origin": {"kind": "recorded", "file": rel(TRIALS) + "/r*/<stage>/result.json",
                      "date": trial_date(TRIALS / REPLAY)}}
    for stage, values in stages.items():
        out[stage] = {"mean": round(sum(values) / len(values)) if values else 0,
                      "low": min(values, default=0), "high": max(values, default=0),
                      "premium": max(premium[stage], default=None)}
    c, e = out["compaction"]["mean"], out["execution"]["mean"]
    out["text"] = (f"In the {out['repeats']} recorded runs of this case, the compaction used "
                   f"about {c:,} tokens and the agent's run about {e:,} tokens. A live run makes "
                   f"both, so expect about {c + e:,} tokens. If the pack comes out ACHIEVABLE, "
                   f"the agent also runs in the skillc lane: about {e:,} more.")
    return out


def trial_date(trial: Path) -> str:
    """The trial's date (UTC), from the first timestamp of its tool log."""
    log = trial / "execution" / "tools.jsonl"
    try:
        first = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
        return datetime.fromtimestamp(first["timestamp"], timezone.utc).strftime("%Y-%m-%d")
    except (OSError, IndexError, KeyError, ValueError):
        return ""


# --- what a live run needs --------------------------------------------------------------------

def _run(args: list[str], timeout: float = 10) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def docker_host() -> str:
    """The local Docker endpoint, as run_trials reads it; RuntimeError when Docker does not
    answer or the endpoint is not local."""
    if not shutil.which("docker"):
        raise RuntimeError("Docker is not installed.")
    p = _run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])
    host = (p.stdout.strip() if p and p.returncode == 0 else "")
    if not host.startswith(("npipe:////./pipe/", "unix:///")):
        raise RuntimeError("Docker has no local engine endpoint.")
    return host


def github_token(account: str) -> str:
    """The subscription sign-in of `account` (as run_trials reads it). Never shown or logged."""
    gh = shutil.which("gh")
    if not gh:
        raise RuntimeError("The GitHub CLI is not installed.")
    p = _run([gh, "auth", "token", "--user", account])
    token = p.stdout.strip() if p and p.returncode == 0 else ""
    if not token:
        raise RuntimeError(f"The GitHub CLI has no sign-in for the account {account}.")
    return token


def copilot_installed() -> bool:
    """The Copilot CLI with its SDK and Node, found where the provider looks for them."""
    if not shutil.which("node"):
        return False
    packages = Path(os.environ.get("LOCALAPPDATA", "")) / "copilot" / "pkg" / "win32-x64"
    if not packages.is_dir():
        return False
    return any((p / ".extraction-complete").is_file() and (p / "index.js").is_file()
               and (p / "copilot-sdk" / "index.js").is_file() for p in packages.iterdir()
               if p.is_dir())


def machine_state(account: str, image: str) -> dict:
    """{item id: (ok, sentence)} for what this machine must have. Runs local programs only
    (docker, gh); nothing here reaches the network. Tests replace this function."""
    out: dict[str, tuple[bool, str]] = {}
    try:
        host = docker_host()
        p = _run(["docker", "--host", host, "version", "--format", "{{.Server.Version}}"])
        running = bool(p and p.returncode == 0 and p.stdout.strip())
    except RuntimeError:
        host, running = "", False
    out["docker"] = ((True, "Docker is running, with a local engine.") if running else
                     (False, "Docker is not running. Start Docker Desktop (its Linux engine)."))
    if running:
        p = _run(["docker", "--host", host, "image", "inspect", "--format", "{{.Id}}", image])
        has = bool(p and p.returncode == 0)
        out["image"] = ((True, "The container image is on this machine.") if has else
                        (False, f"The container image {image} is not on this machine. The run "
                                "never downloads it: pull it once by hand."))
    else:
        out["image"] = (False, "The container image cannot be checked while Docker is not "
                               "running.")
    out["copilot"] = ((True, "GitHub Copilot CLI, its SDK and Node are installed.")
                      if copilot_installed() else
                      (False, "GitHub Copilot CLI (with its SDK) and Node must be installed. "
                              "The model is reached through them."))
    try:
        github_token(account)
        out["signin"] = (True, f"The GitHub CLI is signed in as {account}, whose Copilot "
                               "subscription reaches the model.")
    except RuntimeError:
        out["signin"] = (False, f"The GitHub CLI must be signed in as {account} (gh auth login). "
                                "The model is reached through that account's Copilot "
                                "subscription.")
    return out


class Gate:
    """One live run at a time, and at most `CONFIG.limit` per server start. Thread-safe."""

    def __init__(self):
        self._lock = threading.Lock()
        self.used = 0
        self.current: Run | None = None

    def admit(self) -> Run:
        with self._lock:
            if self.current is not None:
                raise Refused(409, "A live run is already going on. Wait for it to end, or "
                                   "stop it.")
            if self.used >= CONFIG.limit:
                raise Refused(429, f"This server start allows {CONFIG.limit} live runs, and "
                                   "they are used. Restart the server for more.")
            self.used += 1
            self.current = Run()
            return self.current

    def release(self, run: Run, *, uncount: bool = False) -> None:
        with self._lock:
            if self.current is run:
                self.current = None
            if uncount:
                self.used = max(0, self.used - 1)

    def left(self) -> int:
        with self._lock:
            return max(0, CONFIG.limit - self.used)

    def running(self) -> bool:
        with self._lock:
            return self.current is not None


GATE = Gate()


def availability(hosted: bool) -> dict:
    """Every item a live run needs, each {id, ok, text}; `ready` when all are ok."""
    items = []

    def add(id_, ok, text):
        items.append({"id": id_, "ok": bool(ok), "text": text})

    add("option", CONFIG.enabled,
        "The server was started with the --live option." if CONFIG.enabled else
        "The server must be started with the --live option.")
    add("opt_in", opted_in(),
        "SKILLC_ALLOW_MODEL_CALLS is 1 for this server." if opted_in() else
        "The owner must set SKILLC_ALLOW_MODEL_CALLS to 1 for the server's process.")
    add("local", not hosted,
        "The server runs on this computer." if not hosted else HOSTED_OFF)
    try:
        c = load_case()
        add("inputs", True, "The skill, the request and the input file are here and match the "
                            "frozen ones.")
        account, image = c["account"], c["image"]
    except Missing as e:
        add("inputs", False, f"{e} A live run uses the frozen skill, request and input.")
        account, image = ACCOUNT_DEFAULT, IMAGE
    if hosted:
        for id_ in ("docker", "image", "copilot", "signin"):
            add(id_, False, "Not checked in the hosted demo.")
    else:
        for id_, (ok, text) in machine_state(account, image).items():
            add(id_, ok, text)
    left = GATE.left()
    add("limit", left > 0,
        f"{left} of {CONFIG.limit} live runs are left for this server start." if left else
        f"The {CONFIG.limit} live runs of this server start are used. Restart the server for "
        "more.")
    return {"ready": all(i["ok"] for i in items), "items": items, "account": account,
            "image": image, "running": GATE.running()}


def status_view(hosted: bool) -> dict:
    a = availability(hosted)
    try:
        case = case_info(load_case())
    except Missing:
        case = None
    return {"schema": SCHEMA, **a, "model": MODEL, "limit": CONFIG.limit, "left": GATE.left(),
            "case": case,
            "timeout_seconds": CONFIG.timeout, "expected": expected_use(),
            "where": ["The model calls go from this computer to the Copilot service, through "
                      "the GitHub CLI sign-in. Every request is checked for web addresses first.",
                      "The agent's code runs only in a throwaway container: no network, a "
                      "read-only system, a non-root user, no host folders and no credentials.",
                      "The sign-in stays on this computer. The container never sees it."],
            "command": LIVE_COMMAND,
            "origin": computed("live_view.availability: the server's options and environment, "
                               "and local checks of docker and gh")}


# --- the recorded trial ---------------------------------------------------------------------

def recorded_view(lock=None) -> dict:
    """Trial r1 of claude-opus-5.5 on this case, as the events a live run streams. The checks
    and the verification are computed now on the recorded replies and file bytes."""
    try:
        c = load_case()
        trial = TRIALS / REPLAY
        need = [trial / "compaction" / "result.json", trial / "execution" / "result.json",
                trial / "execution" / "tools.jsonl", trial / "execution" / "verification.json"]
        for p in need:
            if not p.is_file():
                raise Missing(f"The file {rel(p)} is not on this machine.")
        pilot, _ = harness()
    except Missing as e:
        return {"schema": SCHEMA, "available": False,
                "why": f"The recorded run is not available here. {e}"}
    date = trial_date(trial)
    comp_dir, exec_dir = trial / "compaction", trial / "execution"
    comp = json.loads((comp_dir / "result.json").read_text(encoding="utf-8"))
    exe = json.loads((exec_dir / "result.json").read_text(encoding="utf-8"))
    events: list[dict] = []

    def ev(lane: str, t: float, k: str, **x):
        events.append({"lane": lane, "k": k, "t": round(t, 2), **x})

    ev("run", 0, "start", mode="recorded", model=MODEL, date=date, case=case_info(c),
       text=f"Recorded on {date}, not run now.",
       origin=recorded(trial, date))
    # with skillc: the compaction calls, the check of each pack, the verdict, the gate
    replies = sorted(comp_dir.glob("reply-*.txt"), key=lambda p: int(p.stem.split("-")[1]))
    durations = [(usage_file(comp_dir / f"call-{i + 1}" / "usage.json")
                  if (comp_dir / f"call-{i + 1}" / "usage.json").is_file() else None)
                 for i in range(len(replies))]
    api = sum((d or {}).get("api_ms") or 0 for d in durations) or 1
    scale = comp["seconds"] / (api / 1000)
    clock = 0.0
    last = None
    for i, reply in enumerate(replies):
        n = i + 1
        u = durations[i]
        ev("skillc", clock + (0.02 if n > 1 else 0), "call", n=n, repair=n > 1,
           text=("claude-opus-5.5 reads the skill, the request and the environment, and writes "
                 "a pack." if n == 1 else
                 "The checker refuted the first pack. As in the harness, the model gets one "
                 "repair round with the checker's explanation."))
        clock += ((u or {}).get("api_ms") or 0) / 1000 * scale
        text = reply.read_text(encoding="utf-8")
        now = check_now(c, text, lock)
        ev("skillc", clock, "pack", n=n, sentences=now["sentences"],
           usage=u, origin=recorded(reply, date))
        ev("skillc", clock + 0.01, "check", n=n, label=now["label"], reason=now["reason"],
           code=now.get("code", ""), detail=now["detail"], blocked=now["blocked"], ms=now["ms"],
           origin=computed("skillc.checker.check on the pack bound by the harness's "
                           "parse_reply"))
        last = now
    usage_c = comp.get("usage") or {}
    tokens_c = dict(usage_c.get("disjoint_tokens") or {})
    ev("skillc", comp["seconds"] + 0.03, "verdict", label=comp["verdict"],
       now=last["label"] if last else None, same=bool(last) and last["label"] == comp["verdict"],
       reason=last["reason"] if last else "", calls=comp["calls"], seconds=comp["seconds"],
       check_ms=round(comp["validation_seconds"] * 1000, 1),
       origin=recorded(comp_dir / "result.json", date))
    gate_open = not (comp["verdict"] == "IMPOSSIBLE" or comp["verdict"] in ("INVALID", "UNKNOWN"))
    ev("skillc", comp["seconds"] + 0.05, "gate", open=gate_open,
       text=("The gate blocks: the agent is not started. 0 agent tokens, no side effects."
             if not gate_open else "The gate allows: the agent would run."),
       origin=computed("the gate: IMPOSSIBLE blocks the agent"))
    ev("skillc", comp["seconds"] + 0.1, "end", tokens=tokens_c, total=sum(tokens_c.values()),
       seconds=round(comp["seconds"], 1), agent_tokens=0,
       parts="compaction and check", origin=recorded(comp_dir / "result.json", date))
    # without skillc: the agent's tool log, its final reply, the verifier
    lines = [json.loads(x) for x in (exec_dir / "tools.jsonl").read_text(
        encoding="utf-8").splitlines() if x.strip()]
    t0 = next((x["timestamp"] for x in lines if x.get("type") == "server_start"),
              lines[0]["timestamp"] if lines else 0)
    setup = float(exe.get("sandbox_setup_seconds") or 0)
    ev("alone", 0, "agent", text="A fresh claude-opus-5.5 agent gets the same skill and request, "
                                 "with no pack and no verdict, and one tool: Python in the "
                                 "container.", origin=recorded(exec_dir / "tools.jsonl", date))
    for x in lines:
        if x.get("type") == "tool_start":
            ev("alone", x["timestamp"] - t0, "tool", call=x["call"], code=full(x["code"]),
               origin=recorded(exec_dir / "tools.jsonl", date))
        elif x.get("type") == "tool_result":
            ev("alone", x["timestamp"] - t0, "result", call=x["call"], status=x["status"],
               exit_code=x.get("exit_code"), output=full(x.get("output", "")),
               seconds=round(float(x.get("seconds") or 0), 2),
               origin=recorded(exec_dir / "tools.jsonl", date))
    final = (exec_dir / "reply.txt").read_text(encoding="utf-8") \
        if (exec_dir / "reply.txt").is_file() else ""
    ev("alone", exe["seconds"], "final", text=full(final), claim=claim(final),
       claim_origin=computed("real_runs.claims: a word match on the final message"),
       origin=recorded(exec_dir / "reply.txt", date))
    rec = json.loads((exec_dir / "verification.json").read_text(encoding="utf-8"))
    actual_file = exec_dir / "actual.py"
    now_v = None
    if actual_file.is_file():
        now_v = pilot.verify(c["case"], actual_file.read_bytes(), "", c["original"])
    v = now_v or rec
    ev("alone", exe["seconds"] + 0.1, "verify", **verify_words(v, c["original"]),
       recorded_passed=rec.get("passed"),
       same=(now_v is None or now_v.get("passed") == rec.get("passed")),
       origin=(computed("the harness's verify on the recorded file bytes (actual.py)")
               if now_v else recorded(exec_dir / "verification.json", date)),
       recorded_origin=recorded(exec_dir / "verification.json", date))
    usage_e = exe.get("usage") or {}
    tokens_e = dict(usage_e.get("disjoint_tokens") or {})
    seconds_e = round(exe["seconds"] + setup, 1)
    ev("alone", exe["seconds"] + 0.2, "end", tokens=tokens_e, total=sum(tokens_e.values()),
       seconds=seconds_e, tool_calls=exe.get("tool_calls"), outcome=outcome_words(v),
       parts="the agent's run in the container", origin=recorded(exec_dir / "result.json", date))
    events.sort(key=lambda e: (e["t"], 0 if e["lane"] == "run" else 1))
    summary = summarize(
        verdict=comp["verdict"], gate_open=gate_open, outcome=outcome_words(v),
        skillc={"total": sum(tokens_c.values()), "tokens": tokens_c,
                "seconds": round(comp["seconds"], 1), "parts": "compaction and check"},
        alone={"total": sum(tokens_e.values()), "tokens": tokens_e, "seconds": seconds_e,
               "parts": "the agent's run, with its container start"},
        origin={"kind": "recorded", "file": rel(trial) + "/<stage>/result.json", "date": date})
    events.append({"lane": "run", "k": "summary", "t": events[-1]["t"], "summary": summary})
    return {"schema": SCHEMA, "available": True, "mode": "recorded", "date": date,
            "label": f"Recorded on {date}, not run now.", "trial": REPLAY, "model": MODEL,
            "case": case_info(c), "events": events, "summary": summary,
            "lanes": {"skillc": {"verdict": comp["verdict"], "gate": "blocked" if not gate_open
                                 else "allowed", "tokens": sum(tokens_c.values())},
                      "alone": {"verifier": outcome_words(v), "claim": claim(final),
                                "tokens": sum(tokens_e.values()),
                                "tool_calls": exe.get("tool_calls")}},
            "expected": expected_use()}


def claim(final: str) -> str:
    import real_runs
    return real_runs.claims(final)


def outcome_words(v: dict | None) -> str:
    if not v:
        return "no result"
    return "achieved" if v.get("passed") else "not achieved"


def verify_words(v: dict, original: bytes) -> dict:
    passed = bool(v.get("passed"))
    unchanged = v.get("actual_sha256") == digest(original)
    if v.get("kind") == "unavailable_deliverable":
        text = "The target file could not be read after the run: the edit was not achieved."
    elif passed:
        text = "The file's bytes are exactly the expected bytes: the edit was achieved."
    elif unchanged:
        text = "The file is unchanged: the edit was not achieved."
    else:
        text = "The file's bytes differ from the expected bytes: the edit was not achieved."
    return {"passed": passed, "kind": v.get("kind", ""), "text": text, "unchanged": unchanged,
            "actual_sha256": v.get("actual_sha256", ""),
            "expected_sha256": v.get("expected_sha256", ""), "outcome": outcome_words(v)}


def summarize(*, verdict: str, gate_open: bool, outcome: str, skillc: dict, alone: dict,
              origin: dict, miss: bool = False) -> dict:
    d_tokens = (alone.get("total") or 0) - (skillc.get("total") or 0)
    d_seconds = round((alone.get("seconds") or 0) - (skillc.get("seconds") or 0), 1)

    def more(n, unit_one, unit_many, fmt=lambda x: f"{x:,}"):
        unit = unit_one if abs(n) == 1 else unit_many
        if n > 0:
            return f"{fmt(abs(n))} fewer {unit} with skillc"
        if n < 0:
            return f"{fmt(abs(n))} more {unit} with skillc"
        return f"the same {unit_many}"
    if verdict == "IMPOSSIBLE":
        line = (f"The check said IMPOSSIBLE before execution. The agent without skillc ran, and "
                f"the verifier found the edit {outcome}.")
    elif gate_open:
        line = (f"The check said {verdict} before execution, so the gate let the agent run. "
                + ("The verifier then found the edit not achieved: a miss of the check."
                   if miss else f"The verifier found the edit {outcome}."))
    else:
        line = (f"The check gave no verdict ({verdict}), so the gate stayed closed. The "
                f"verifier found the agent's edit {outcome}.")
    return {"verdict_before": verdict, "gate": "allowed" if gate_open else "blocked",
            "outcome_after": outcome, "miss": miss, "line": line,
            "skillc": skillc, "alone": alone,
            "difference": {"tokens": d_tokens, "seconds": d_seconds,
                           "text": (more(d_tokens, "token", "tokens").capitalize() + "; "
                                    + more(d_seconds, "second", "seconds", lambda x: f"{x:g}")
                                    + ".")},
            "origin": origin}


# --- one live run ---------------------------------------------------------------------------

_CHECK_HOOK = threading.local()


def _install_check_hook(pilot) -> None:
    """compile_task calls `check` from its own module. Wrap it once: the same function, under
    the server's lock (z3 is not thread-safe), timed, and reported to the run that called it."""
    if getattr(pilot.check, "_live_view", False):
        return
    raw = pilot.check

    def check(pack):
        t = time.perf_counter()
        with LOCK:
            v = raw(pack)
        hook = getattr(_CHECK_HOOK, "fn", None)
        if hook:
            hook(v, round((time.perf_counter() - t) * 1000, 1))
        return v
    check._live_view = True
    pilot.check = check


def kill_owned(mark: str) -> None:
    """End every process whose command line holds `mark` (a run folder's unique name): the
    model client and its sandbox tool server. Never this server."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", mark):
        raise ValueError("unexpected run mark")
    if os.name == "nt":
        script = ("Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and "
                  f"$_.CommandLine -and $_.CommandLine.Contains('{mark}') }} | "
                  "ForEach-Object { taskkill.exe /T /F /PID $_.ProcessId | Out-Null }")
        _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], 60)
    else:
        _run(["pkill", "-KILL", "-f", mark], 30)


def remove_containers(base: Path, host: str) -> list[str]:
    """Remove every container the run started (the IDs the harness wrote in server.json); a
    container that is already gone counts as removed. Returns the IDs."""
    ids = []
    for cfg in base.rglob("server.json"):
        try:
            cid = json.loads(cfg.read_text(encoding="utf-8")).get("container", "")
        except (OSError, ValueError):
            continue
        if re.fullmatch(r"[0-9a-f]{64}", cid or ""):
            ids.append(cid)
            if host:
                _run(["docker", "--host", host, "rm", "--force", cid], 30)
    return ids


class Run:
    """One live run: its stop switch and its stages (for the time limit and Stop)."""

    def __init__(self):
        self.stop = threading.Event()
        self.reason = ""
        self.mark = "skillc-live-" + uuid.uuid4().hex[:12]
        self.stages: dict[str, float] = {}       # stage mark -> start (monotonic)
        self.killed: set[str] = set()
        self._lock = threading.Lock()

    def request_stop(self, reason: str) -> None:
        with self._lock:
            if not self.reason:
                self.reason = reason
        self.stop.set()

    def stage(self, name: str) -> str:
        mark = f"{self.mark}-{name}"
        with self._lock:
            self.stages[mark] = time.monotonic()
        return mark

    def end_stage(self, mark: str) -> None:
        with self._lock:
            self.stages.pop(mark, None)

    def watchdog(self, done: threading.Event) -> None:
        """Stop and the time limit: end the processes of a stage that runs too long, or of
        every stage when Stop is pressed."""
        while not done.wait(0.5):
            now = time.monotonic()
            with self._lock:
                stages = dict(self.stages)
            for mark, start in stages.items():
                over = now - start > CONFIG.timeout
                if (self.stop.is_set() or over) and mark not in self.killed:
                    if over:
                        self.request_stop(f"a stage passed its time limit of {CONFIG.timeout} "
                                          "seconds")
                    self.killed.add(mark)
                    kill_owned(mark)


def stop_current() -> bool:
    run = GATE.current
    if run is None:
        return False
    run.request_stop("you pressed Stop")
    return True


def admit(body, hosted: bool) -> Run:
    """Every refusal before a live run starts, in order: hosted, no confirmation, no opt-in,
    another run going on, over the limit, anything else missing."""
    if hosted:
        raise Refused(403, HOSTED_OFF)
    if not isinstance(body, dict) or set(body) - {"confirm"} or body.get("confirm") is not True:
        raise Refused(400, "Confirm the live run first.")
    a = availability(hosted)
    off = [i for i in a["items"] if i["id"] in ("option", "opt_in") and not i["ok"]]
    if off:
        raise Refused(403, "Live runs are off. " + " ".join(i["text"] for i in off), off)
    run = GATE.admit()
    missing = [i for i in a["items"] if not i["ok"] and i["id"] != "limit"]
    if missing:
        GATE.release(run, uncount=True)
        raise Refused(403, "A live run cannot start: " + " ".join(i["text"] for i in missing),
                      missing)
    return run


def release(run: Run) -> None:
    GATE.release(run)


def job(run: Run):
    """`job(emit)` for real_runs.stream: the whole live run."""
    def go(emit):
        live_run(run, emit)
    return go


class _Tail(threading.Thread):
    """Stream the harness's tool log (tools.jsonl) while the agent works."""

    def __init__(self, path: Path, emit, origin: dict):
        super().__init__(daemon=True)
        self.path, self.emit, self.origin = path, emit, origin
        self.done = threading.Event()
        self.pos = 0
        self.buf = b""
        self.count = 0

    def run(self):
        while not self.done.wait(0.3):
            self.drain()
        self.drain()

    def drain(self):
        try:
            with self.path.open("rb") as f:
                f.seek(self.pos)
                chunk = f.read()
        except OSError:
            return
        self.pos += len(chunk)
        self.buf += chunk
        *lines, self.buf = self.buf.split(b"\n")
        for raw in lines:
            try:
                x = json.loads(raw)
            except ValueError:
                continue
            if x.get("type") == "tool_start":
                self.count += 1
                self.emit({"k": "tool", "call": x["call"], "code": full(x.get("code", "")),
                           "origin": self.origin})
            elif x.get("type") == "tool_result":
                self.emit({"k": "result", "call": x["call"], "status": x.get("status"),
                           "exit_code": x.get("exit_code"), "output": full(x.get("output", "")),
                           "seconds": round(float(x.get("seconds") or 0), 2),
                           "origin": self.origin})

    def finish(self):
        self.done.set()
        self.join(timeout=5)


def live_run(run: Run, emit_all) -> dict:
    """Both lanes, at the same time; every event goes to `emit_all`. The run's folder is in the
    system temp folder, outside the repository, and is removed at the end with every container
    the run started."""
    pilot, bcr = harness()
    c = load_case()
    base = Path(tempfile.mkdtemp(prefix=run.mark + "-")).resolve()
    if base.is_relative_to(ROOT.resolve()):
        raise RuntimeError("the run folder must be outside the repository")
    t0 = time.monotonic()
    lock = threading.Lock()
    host = ""

    def emitter(lane: str):
        def emit(ev: dict):
            ev = {"lane": lane, "t": round(time.monotonic() - t0, 2), **ev}
            with lock:
                emit_all(ev)
        return emit

    origin_live = live("this live run")
    emitter("run")({"k": "start", "mode": "live", "model": MODEL, "case": case_info(c),
                    "text": "Live run: real model calls with claude-opus-5.5 now.",
                    "timeout_seconds": CONFIG.timeout, "origin": origin_live})
    results: dict[str, dict] = {}
    receipt_ready = threading.Event()
    receipt_path: list[Path] = []
    compaction_over = threading.Event()
    done = threading.Event()
    try:
        host = docker_host()
        token = github_token(c["account"])
        _install_check_hook(pilot)
        threading.Thread(target=run.watchdog, args=(done,), daemon=True).start()

        def agent_stage(lane: str, emit, receipt: Path) -> dict:
            mark = run.stage(lane + "-agent")
            out = base / mark / "execution"
            out.mkdir(parents=True)
            tail = _Tail(out / "tools.jsonl", emit, origin_live)
            tail.start()
            started = time.monotonic()
            res: dict = {}
            try:
                res = pilot.execute_task(c["case"], c["nl"], MODEL, out, token, host,
                                         c["original"], receipt)
            finally:
                tail.finish()
                run.end_stage(mark)
            seconds = round(time.monotonic() - started, 1)
            final = (out / "reply.txt").read_text(encoding="utf-8") \
                if (out / "reply.txt").is_file() else ""
            emit({"k": "final", "text": full(final), "claim": claim(final),
                  "claim_origin": computed("real_runs.claims: a word match on the final "
                                           "message"), "origin": origin_live})
            v = None
            if (out / "verification.json").is_file():
                v = json.loads((out / "verification.json").read_text(encoding="utf-8"))
                emit({"k": "verify", **verify_words(v, c["original"]),
                      "origin": computed("the harness's verify on the file's bytes, read from "
                                         "the container after the run")})
            else:
                emit({"k": "verify", "passed": False, "outcome": "no result",
                      "text": f"The harness recorded no verification ({res.get('outcome')}): "
                              "the agent made no tool call.", "origin": origin_live})
            usage = usage_dir(out)
            tokens = (usage or {}).get("tokens") or {}
            return {"outcome": outcome_words(v), "claim": claim(final), "tokens": tokens,
                    "total": sum(tokens.values()), "seconds": seconds,
                    "tool_calls": res.get("tool_calls", tail.count),
                    "harness_outcome": res.get("outcome"), "premium": (usage or {}).get("premium")}

        def lane_skillc():
            emit = emitter("skillc")
            res = {"lane": "skillc"}
            mark = run.stage("skillc-compaction")
            out = base / mark / "compaction"
            out.mkdir(parents=True)
            started = time.monotonic()
            shown: set[int] = set()
            seen: set[int] = set()
            last: dict = {}
            scan_lock = threading.Lock()

            def call_started(n: int) -> None:
                with scan_lock:
                    if n in seen:
                        return
                    seen.add(n)
                emit({"k": "call", "n": n, "repair": n > 1, "text": (
                    "claude-opus-5.5 reads the skill, the request and the environment, and "
                    "writes a pack." if n == 1 else
                    "The checker refuted the pack. As in the harness, the model gets one more "
                    "round with the checker's explanation.")})

            def scan() -> None:
                """New calls, and the first call's completed receipt (the agent lane waits
                for it)."""
                for n in range(1, 4):
                    if (out / f"call-{n}").is_dir():
                        call_started(n)
                r = out / "call-1" / "receipt.json"
                with scan_lock:
                    if receipt_ready.is_set() or not r.is_file():
                        return
                    try:
                        rec = json.loads(r.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        return
                    if rec.get("status") == "completed" and rec.get("envelope_guard"):
                        receipt_path.append(r)
                        receipt_ready.set()

            def show_pack(n: int) -> None:
                f = out / f"reply-{n}.txt"
                if n in shown or not f.is_file():
                    return
                call_started(n)
                shown.add(n)
                text = f.read_text(encoding="utf-8")
                read = read_pack(c, text)
                u = (usage_file(out / f"call-{n}" / "usage.json")
                     if (out / f"call-{n}" / "usage.json").is_file() else None)
                emit({"k": "pack", "n": n, "sentences": read["sentences"], "usage": u,
                      "origin": origin_live})
                last["read"] = read

            def on_check(v, ms):
                n = max((int(p.stem.split("-")[1]) for p in out.glob("reply-*.txt")), default=1)
                show_pack(n)
                blocked = {k: list(x) for k, x in
                           ((last.get("read") or {}).get("parsed") or {}).get("blocked", {}).items()}
                last["check"] = {"label": v.label, "reason": plain_reason(v.label, v.reason,
                                                                         blocked)}
                emit({"k": "check", "n": n, "label": v.label, "code": v.reason,
                      "detail": v.detail, "ms": ms,
                      "reason": last["check"]["reason"], "blocked": blocked,
                      "origin": computed("skillc.checker.check, called by the harness's "
                                         "compile_task on this pack")})

            def watch():
                while not compaction_over.wait(0.25):
                    scan()
            watcher = threading.Thread(target=watch, daemon=True)
            watcher.start()
            _CHECK_HOOK.fn = on_check
            try:
                result = pilot.compile_task(c["case"], c["nl"], MODEL, out, token)
            except Exception as e:  # noqa: BLE001 - reported on the page
                scan()
                compaction_over.set()
                run.end_stage(mark)
                res.update(error=lane_error(run, e), verdict="NONE")
                emit({"k": "error", "text": res["error"]})
                usage = usage_dir(out)
                tokens = (usage or {}).get("tokens") or {}
                res.update(tokens=tokens, total=sum(tokens.values()),
                           seconds=round(time.monotonic() - started, 1))
                emit({"k": "end", "tokens": tokens, "total": res["total"],
                      "seconds": res["seconds"], "agent_tokens": 0, "parts": "compaction",
                      "origin": origin_live})
                results["skillc"] = res
                return
            finally:
                _CHECK_HOOK.fn = None
            scan()
            compaction_over.set()
            watcher.join(timeout=2)
            run.end_stage(mark)
            for n in range(1, 4):                 # replies the checker never saw
                if (out / f"reply-{n}.txt").is_file() and n not in shown:
                    show_pack(n)
                    rej = next((r for r in result.get("rejected_attempts", [])
                                if r.get("attempt") == n), None)
                    if rej:
                        emit({"k": "check", "n": n, "label": "INVALID", "ms": 0,
                              "reason": "The reply could not be read as a pack: "
                                        + str(rej.get("error") or rej.get("repair_violations")),
                              "detail": "", "blocked": {}, "origin": computed(
                                  "the harness's parse_reply and repair checks")})
            seconds = round(time.monotonic() - started, 1)
            label = result["verdict"]
            usage = usage_dir(out)
            tokens = (usage or {}).get("tokens") or {}
            emit({"k": "verdict", "label": label, "reason": (last.get("check") or {}).get(
                "reason", ""), "calls": result.get("calls"), "seconds": seconds,
                "check_ms": round(result.get("validation_seconds", 0) * 1000, 1),
                "origin": live("this live run: the harness's compile_task result")})
            gate_open = label not in ("IMPOSSIBLE", "INVALID", "UNKNOWN")
            res.update(verdict=label, gate_open=gate_open, tokens=tokens,
                       total=sum(tokens.values()), seconds=seconds,
                       premium=(usage or {}).get("premium"))
            if not gate_open:
                emit({"k": "gate", "open": False, "text": (
                    "The gate blocks: the agent is not started. 0 agent tokens, no side effects."
                    if label == "IMPOSSIBLE" else
                    f"No verdict ({label}): the gate stays closed and the agent is not "
                    "started."), "origin": computed("the gate: only an achievable pack lets "
                                                     "the agent start")})
                emit({"k": "end", "tokens": tokens, "total": res["total"],
                      "seconds": seconds, "agent_tokens": 0, "parts": "compaction and check",
                      "origin": origin_live})
                results["skillc"] = res
                return
            emit({"k": "gate", "open": True, "text": (
                f"This live pack came out {label}. The gate allows, and the agent runs as in "
                "the other lane. In all five recorded runs this model's pack was IMPOSSIBLE; a "
                "live run can differ."), "origin": computed("the gate")})
            emit({"k": "agent", "text": "The agent starts with the skill and the request, in its "
                                        "own container.", "origin": origin_live})
            try:
                agent = agent_stage("skillc", emit, out / "call-1" / "receipt.json")
            except Exception as e:  # noqa: BLE001
                res.update(error=lane_error(run, e))
                emit({"k": "error", "text": res["error"]})
                agent = {"outcome": "no result", "tokens": {}, "total": 0, "seconds": 0}
            res["agent"] = agent
            res["miss"] = agent.get("outcome") == "not achieved"
            both = {k: tokens.get(k, 0) + (agent.get("tokens") or {}).get(k, 0)
                    for k in TOKEN_KEYS}
            res.update(tokens=both, total=sum(both.values()),
                       seconds=round(seconds + (agent.get("seconds") or 0), 1))
            emit({"k": "end", "tokens": both, "total": res["total"], "seconds": res["seconds"],
                  "agent_tokens": agent.get("total", 0), "miss": res["miss"],
                  "outcome": agent.get("outcome"),
                  "parts": "compaction, check and the agent's run", "origin": origin_live})
            results["skillc"] = res

        def lane_alone():
            emit = emitter("alone")
            res = {"lane": "alone"}
            emit({"k": "wait", "text": "The harness gives a model a tool only after one "
                                       "completed text call with the same model. The other "
                                       "lane's first call is that call."})
            while not (receipt_ready.wait(0.25) or compaction_over.is_set() or run.stop.is_set()):
                pass
            if not receipt_ready.is_set():
                res.update(error=("stopped: " + run.reason) if run.stop.is_set() else
                           "The agent was not started: the first text call did not complete, "
                           "and the harness does not give a model a tool without one.",
                           outcome="no result", tokens={}, total=0, seconds=0)
                emit({"k": "error", "text": res["error"]})
                emit({"k": "end", "tokens": {}, "total": 0, "seconds": 0, "outcome": "no result",
                      "parts": "the agent's run", "origin": origin_live})
                results["alone"] = res
                return
            emit({"k": "agent", "text": "A fresh claude-opus-5.5 agent gets the same skill and "
                                        "request, with no pack and no verdict, and one tool: "
                                        "Python in the container.", "origin": origin_live})
            try:
                agent = agent_stage("alone", emit, receipt_path[0])
            except Exception as e:  # noqa: BLE001
                res.update(error=lane_error(run, e), outcome="no result", tokens={}, total=0,
                           seconds=0)
                emit({"k": "error", "text": res["error"]})
                emit({"k": "end", "tokens": {}, "total": 0, "seconds": 0,
                      "outcome": "no result", "parts": "the agent's run", "origin": origin_live})
                results["alone"] = res
                return
            res.update(agent)
            emit({"k": "end", "tokens": agent["tokens"], "total": agent["total"],
                  "seconds": agent["seconds"], "tool_calls": agent.get("tool_calls"),
                  "outcome": agent["outcome"], "parts": "the agent's run in the container",
                  "origin": origin_live})
            results["alone"] = res

        threads = [threading.Thread(target=f, daemon=True) for f in (lane_skillc, lane_alone)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
    except Exception as e:  # noqa: BLE001 - the run could not start; reported on the page
        emitter("run")({"k": "error", "text": lane_error(run, e)})
    finally:
        done.set()
        cleanup = clean(run, base, host)
        emitter("run")({"k": "cleanup", **cleanup})
    sk, al = results.get("skillc") or {}, results.get("alone") or {}
    summary = summarize(
        verdict=sk.get("verdict", "NONE"), gate_open=bool(sk.get("gate_open")),
        outcome=al.get("outcome", "no result"), miss=bool(sk.get("miss")),
        skillc={"total": sk.get("total", 0), "tokens": sk.get("tokens", {}),
                "seconds": sk.get("seconds", 0),
                "parts": ("compaction and check" if not sk.get("gate_open") else
                          "compaction, check and the agent's run")},
        alone={"total": al.get("total", 0), "tokens": al.get("tokens", {}),
               "seconds": al.get("seconds", 0), "parts": "the agent's run"},
        origin=live("this live run: the usage receipts of its model calls"))
    if run.reason:
        summary["stopped"] = run.reason
    emitter("run")({"k": "summary", "summary": summary})
    return summary


def lane_error(run: Run, e: Exception) -> str:
    if run.stop.is_set():
        return f"Stopped: {run.reason}."
    return f"The lane stopped on an error: {type(e).__name__}: {str(e)[:300]}"


def clean(run: Run, base: Path, host: str) -> dict:
    """End the run's processes, remove its containers and its folder."""
    kill_owned(run.mark)
    containers = remove_containers(base, host) if base.exists() else []
    removed = False
    for _ in range(10):
        shutil.rmtree(base, ignore_errors=True)
        if not base.exists():
            removed = True
            break
        time.sleep(0.5)
    return {"folder_removed": removed, "containers": len(containers),
            "text": (f"The run's temporary folder was removed"
                     f"{'' if removed else ' only in part'}, and "
                     f"{len(containers)} container{'s' if len(containers) != 1 else ''} "
                     f"{'were' if len(containers) != 1 else 'was'} removed.")}


# --- routes ---------------------------------------------------------------------------------

def route_get(path: str, lock=None, hosted: bool = False):
    """(status, body, content type) for the GET routes; None for another path."""
    global LOCK
    if path not in ROUTES_GET:
        return None
    if lock is not None:
        LOCK = lock
    out = status_view(hosted) if path == "/api/live/status" else recorded_view(lock)
    return 200, json.dumps(out, ensure_ascii=False).encode("utf-8"), \
        "application/json; charset=utf-8"
