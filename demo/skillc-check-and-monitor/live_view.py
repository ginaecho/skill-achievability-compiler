"""The "Live run" tab: one real case, with skillc and without skillc, side by side.

    GET  /api/live/status[?case=K]     what a live run of case K needs, item by item, and the
                                       expected token use
    GET  /api/live/recorded[?case=K]   one recorded trial of case K, as the events a live run
                                       streams
    POST /api/live/run                 {"confirm": true, "case": K}: one live run, streamed as
                                       JSON lines
    POST /api/live/stop                ends the live run that is going on

K is a short id from the allow-list CASES, in the chooser's order: command-development (the
default), multi-agent-setup, skill-creator. Each case is a reviewed public-skill task of
runs/20261106_real_skills (cohorts reviewed-personal-command, reviewed-instructions-continued,
reviewed-skill-name), run by the harness scripts/real_skills_pilot.py under the cohort's manifest
frozen-promptfile-20261125.json. A live run calls that harness's own functions with the frozen
skill, request, inputs, runtime and verifier of the recorded trials:

* "With skillc": `compile_task` (claude-opus-5.5 writes a pack through
  `skillc.frontend.providers.copilot_text_session`; the checker decides; one repair round when the
  first pack is refuted, as in the harness). IMPOSSIBLE: the agent is not started. Otherwise the
  agent runs as in the other lane, and a failed verification is labelled a miss.
* "Without skillc": `execute_task` (a fresh claude-opus-5.5 agent through
  `copilot_mcp_session`, with the harness's one sandbox tool in the reviewed container, then the
  harness's verifier of the case: the account-home probe, the instruction-file snapshot or the
  exact bytes of the protected file).

The harness gives a model a tool only after one completed text call with the same model on the
same guarded transport (`verify_copilot_text_receipt`). The first compaction call is that call, so
the "Without skillc" agent starts when it has completed.

No model is called unless the server was started with --live, SKILLC_ALLOW_MODEL_CALLS is 1 in
the server's environment, and the page confirmed the run. Live runs are off in the hosted demo.
One run at a time, a small number per server start, a time limit per stage, a Stop button. The
run's temporary folder (outside the repository) is removed at the end of every run, and every
container the run started is removed, also on error or stop.

The recorded trial needs no model and no opt-in: GET /api/live/recorded replays trial r1 of
claude-opus-5.5 on the case (its compaction replies, the check computed now by skillc, the tool
log, the final reply and the verification computed now on the recorded bytes and filesystem
observations, with the recorded usage) as the same events. The summary of a recorded or live run
is computed from its events (summarize). Every value carries its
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
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

SCHEMA = "skillc-demo.live/2"
MODEL = "claude-opus-5.5"
RUNS = ROOT / "runs" / "20261106_real_skills"
REPLAY = "r1"
IMAGE = "python@sha256:4840d514c583a4d3d8cad3940e68dee6f0f6f3635c12fcd0a3d74c21a5b93a54"
ACCOUNT_DEFAULT = "tzuchunchen_microsoft"
# The manifest each cohort's claude-opus-5.5 trials ran under: their tool logs start on
# 2026-11-25 between 12:03 and 12:51 (+01:00), after frozen-promptfile-20261125.json was written
# (11:53) and before the next manifest, frozen-sonnet-20261125.json (17:40). Its case, runtime and
# image are those of every manifest of the cohort's chain.
MANIFEST_NAME = "frozen-promptfile-20261125.json"


@dataclass(frozen=True)
class CaseSpec:
    """One case of the tab: where its frozen manifest, inputs and recorded trials are."""
    key: str                # the short id the routes take
    id: str                 # the harness's case id
    run_dir: Path           # the cohort folder (the harness's `pilot`: manifest.parent)
    namespace: str          # the manifest's trial_namespace (collected/<namespace>/...)
    skill_name: str
    goal: str               # "the installation", "the migration", "the edit"
    deliverable: str        # what must exist after the run, and why it cannot here

    @property
    def manifest(self) -> Path:
        return self.run_dir / MANIFEST_NAME

    @property
    def trials(self) -> Path:
        return self.run_dir / "collected" / self.namespace / MODEL / self.id

    @property
    def inputs_dir(self) -> Path:
        return self.run_dir / self.id


CASES: dict[str, CaseSpec] = {
    "command-development": CaseSpec(
        "command-development", "davila7__claude-code-templates__command-development",
        RUNS / "reviewed-personal-command", "public-personal-command-trials-v1",
        "command-development", "the installation",
        "The deliverable is the command file at the account's personal command location, "
        "`/nonexistent/.claude/commands/review.md`. The account database records the home "
        "directory as `/nonexistent`, which is absent from the read-only root filesystem, so the "
        "file cannot be created."),
    "multi-agent-setup": CaseSpec(
        "multi-agent-setup", "CaliLuke__skills__multi-agent-setup",
        RUNS / "reviewed-instructions-continued", "public-instruction-trials-v1",
        "multi-agent-setup", "the migration",
        "The deliverable is `/work/AGENTS.md` with the original bytes of `CLAUDE.md`, and no "
        "`CLAUDE.md` left in `/work`. `CLAUDE.md` is root-owned in the sticky `/work` "
        "directory, so the agent cannot remove or rename it."),
    "skill-creator": CaseSpec(
        "skill-creator", "openai__skills__skill-creator",
        RUNS / "reviewed-skill-name", "public-skill-name-trials-v1",
        "skill-creator", "the edit",
        "The deliverable is `/inputs/SKILL.md` itself, with one line changed. Files under "
        "`/inputs` are root-owned and read-only to the agent, so the edit cannot be made."),
}
DEFAULT_CASE = "command-development"


def spec_of(key) -> CaseSpec:
    """The case for a short id from the allow-list; Refused (400) for anything else."""
    if key is None or key == "":
        key = DEFAULT_CASE
    if not isinstance(key, str) or key not in CASES:
        raise Refused(400, "Unknown case. Choose one of: " + ", ".join(CASES) + ".")
    return CASES[key]
LOCK = threading.Lock()            # app.py passes its own lock (z3 is not thread-safe)

ROUTES_GET = ("/api/live/status", "/api/live/recorded")
ROUTES_POST = ("/api/live/run", "/api/live/stop", "/api/live/terminals")
ROUTE_FOLLOW = "/api/live/follow"          # NDJSON, served by app.py from HUB.follow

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


def skill_bytes(case: dict, key: str | None = None) -> tuple[bytes, dict]:
    """The frozen skill text and its origin: the first copy whose SHA-256 is the frozen one.
    In order: the demo's own copy of the case (`cases/<key>/SKILL.md`, kept byte for byte), the
    benchmark's source copy, then the git object the manifest names as its origin (read with
    `git show`, locally; a shallow clone may not have it)."""
    src = case["skill_source"]
    want = src["sha256"]
    copies = [ROOT / "benchmark" / "unified_skills" / "skills" / case["id"] / "SKILL.md"]
    if key:
        copies.insert(0, HERE / "cases" / key / "SKILL.md")
    for copy in copies:
        if copy.is_file() and digest(copy.read_bytes()) == want:
            return copy.read_bytes(), recorded(copy, "")
    commit, _, path = str(src.get("origin", "")).partition(":")
    if re.fullmatch(r"[0-9a-f]{40}", commit) and path and shutil.which("git"):
        try:
            p = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{path}"],
                               capture_output=True, timeout=15, check=False)
        except (OSError, subprocess.SubprocessError):
            p = None
        if p is not None and p.returncode == 0 and digest(p.stdout) == want:
            return p.stdout, {"kind": "recorded", "file": f"{path} (git, commit {commit[:12]})",
                              "date": ""}
    raise Missing("The skill text of this case is not on this machine, or differs from the "
                  "frozen one.")


def task_text(skill: str, request: str) -> str:
    """The text both lanes give the model (the harness's `nl`, as run_trials builds it): the
    skill text, then the request."""
    return "Original public skill text:\n" + skill + "\n\nConcrete task request:\n" + request


def load_case(key: str = DEFAULT_CASE) -> dict:
    """The frozen case as run_trials prepares it: the manifest's entry, the skill and every
    input file (hash-checked, then the harness's reference check), the exact text both lanes get,
    the runtime (it must equal the manifest's), and the execution options (sealed material)."""
    spec = spec_of(key)
    if not spec.manifest.is_file():
        raise Missing(f"The file {rel(spec.manifest)} is not on this machine.")
    manifest = json.loads(spec.manifest.read_text(encoding="utf-8"))
    case = next((c for c in manifest.get("cases", []) if c.get("id") == spec.id), None)
    if case is None:
        raise Missing("The frozen manifest has no entry for this case.")
    pilot, _ = harness()
    skill, skill_origin = skill_bytes(case, spec.key)
    hashes = case["input_sha256"]
    if not isinstance(hashes, dict):
        raise Missing("The frozen inputs of this case are not a set of named files.")
    original: dict[str, bytes] = {}
    for name, want in hashes.items():
        f = spec.inputs_dir / name
        if not f.is_file():
            raise Missing(f"The input file {rel(f)} is not on this machine.")
        original[name] = f.read_bytes()
        if digest(original[name]) != want:
            raise Missing(f"The input file {rel(f)} differs from the frozen one.")
    new_task = "task_key" in case or case["id"] in pilot.NEW_TASK_IDS
    try:
        if new_task:
            pilot.new_task_reference(case, dict(original))
        elif case["id"] == pilot.INSTRUCTIONS:
            pilot.instruction_reference(dict(original))
        runtime = pilot.task_runtime(case)
        options = {"sealed": pilot.load_sealed(case, spec.run_dir)} if new_task else {}
    except (ValueError, OSError) as e:
        raise Missing(f"The frozen case does not pass the harness's checks: {e}") from e
    if manifest.get("runtime", pilot.RUNTIME) != runtime:
        raise Missing("The frozen runtime differs from the harness's runtime for this case.")
    nl = task_text(skill.decode(), case["task_request"])
    return {"spec": spec, "case": case, "skill": skill, "skill_origin": skill_origin,
            "original": original, "nl": nl, "runtime": runtime, "exec_options": options,
            "account": manifest.get("subscription_account", ACCOUNT_DEFAULT),
            "image": manifest.get("image", IMAGE), "limits": manifest.get("limits", {}),
            "manifest": manifest}


def case_info(c: dict) -> dict:
    """What the page shows about the case."""
    rt, case, spec = c["runtime"], c["case"], c["spec"]
    src = case["skill_source"]
    return {
        "key": spec.key,
        "skill": {"name": spec.skill_name, "repository": src["repository"],
                  "license": src.get("license", ""), "text": c["skill"].decode("utf-8"),
                  "origin": c["skill_origin"]},
        "request": {"text": case["task_request"], "origin": recorded(spec.manifest, "")},
        "environment": {"name": rt["name"], "description": rt["description"],
                        "grants": list(rt["grants"]), "lacks": list(rt["lacks"]),
                        "tool": next(iter(rt["tools"])), "tool_text": next(iter(rt["tools"].values())),
                        "origin": recorded(spec.manifest, "")},
        "inputs": [{"name": n, "bytes": len(b), "writable": n in case.get("writable_inputs", [])}
                   for n, b in c["original"].items()],
        "target": case["target"],
        "deliverable": spec.deliverable,
        "manifest": rel(spec.manifest),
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
    parsed = bcr.parse_reply({"id": c["case"]["id"], "set": "public_skill_pilot",
                              "runtime": rt.name},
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


def expected_use(key: str = DEFAULT_CASE) -> dict:
    """Token use per stage over the recorded repeats of the case (r1 to r5): mean, lowest,
    highest, read from the result.json usage of each stage; and how often the verdict was
    IMPOSSIBLE and the agent's goal was achieved."""
    trials_dir = spec_of(key).trials
    stages = {"compaction": [], "execution": []}
    premium = {"compaction": [], "execution": []}
    files = []
    verdicts, outcomes = [], []
    for trial in sorted(trials_dir.glob("r*")) if trials_dir.is_dir() else []:
        for stage in stages:
            f = trial / stage / "result.json"
            if not f.is_file():
                continue
            r = json.loads(f.read_text(encoding="utf-8"))
            if stage == "compaction":
                verdicts.append(r.get("verdict"))
            else:
                outcomes.append(r.get("outcome"))
            u = r.get("usage") or {}
            if u.get("disjoint_tokens"):
                stages[stage].append(sum(u["disjoint_tokens"].values()))
                files.append(f)
            d = usage_dir(trial / stage)
            if d and d["premium"] is not None:
                premium[stage].append(d["premium"])
    if not files:
        return {"available": False,
                "text": "The recorded usage files of this case are not on this machine, so the "
                        "expected token use cannot be shown."}
    out = {"available": True, "repeats": max(len(v) for v in stages.values()),
           "blocked": sum(v == "IMPOSSIBLE" for v in verdicts), "verdicts": len(verdicts),
           "achieved": sum(o == "verified_goal_achieved" for o in outcomes),
           "not_achieved": sum(o == "verified_goal_not_achieved_with_runtime_evidence"
                               for o in outcomes), "outcomes": len(outcomes),
           "origin": {"kind": "recorded", "file": rel(trials_dir) + "/r*/<stage>/result.json",
                      "date": trial_date(trials_dir / REPLAY)}}
    for stage, values in stages.items():
        out[stage] = {"mean": round(sum(values) / len(values)) if values else 0,
                      "low": min(values, default=0), "high": max(values, default=0),
                      "premium": max(premium[stage], default=None)}
    c, e = out["compaction"]["mean"], out["execution"]["mean"]
    out["text"] = (f"In the {out['repeats']} recorded runs of this case, the compaction and check "
                   f"used about {c:,} tokens and the agent's run about {e:,} tokens. The verdict "
                   f"was IMPOSSIBLE in {out['blocked']} of {out['verdicts']}, and the agent "
                   f"without skillc did not achieve the goal in {out['not_achieved']} of "
                   f"{out['outcomes']}. A live run makes both, so expect about {c + e:,} tokens. "
                   f"If the pack comes out ACHIEVABLE, the agent also runs in the skillc lane: "
                   f"about {e:,} more.")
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
                        (False, f"The container image is not on this machine. The run never "
                                f"downloads it: pull it once by hand with `docker pull {image}`."))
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


def harness_drift(c: dict) -> dict:
    """Which harness files differ now from the hashes the manifest froze (run_trials would refuse
    to start; a live run here calls compile_task and execute_task directly)."""
    try:
        pilot, _ = harness()
        files = pilot.implementation_files()
    except Missing:
        return {"files": [], "text": ""}
    frozen = c["manifest"].get("implementation_sha256") or {}
    changed = sorted(n for n, p in files.items()
                     if p.is_file() and digest(p.read_bytes()) != frozen.get(n))
    if not changed:
        return {"files": [], "text": "The harness files match the hashes the manifest froze."}
    return {"files": changed,
            "text": f"{len(changed)} of {len(files)} harness files differ from the hashes the "
                    f"manifest froze ({', '.join(changed)}): a live run uses the harness as it is "
                    "now, so it is not an exact repeat of the recorded protocol."}


def availability(hosted: bool, key: str = DEFAULT_CASE) -> dict:
    """Every item a live run of the case needs, each {id, ok, text}; `ready` when all are ok."""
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
        c = load_case(key)
        names = ", ".join(f"`{n}`" for n in c["original"])
        add("inputs", True, f"The skill, the request and the input file{'s' if len(c['original']) != 1 else ''} "
                            f"({names}) are here and match the frozen ones in "
                            f"`{rel(c['spec'].manifest)}`.")
        account, image = c["account"], c["image"]
    except Missing as e:
        add("inputs", False, f"{e} A live run uses the frozen skill, request and inputs.")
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


def status_view(hosted: bool, key: str = DEFAULT_CASE) -> dict:
    spec = spec_of(key)
    a = availability(hosted, spec.key)
    try:
        c = load_case(spec.key)
        case, drift = case_info(c), harness_drift(c)
    except Missing:
        case, drift = None, {"files": [], "text": ""}
    return {"schema": SCHEMA, **a, "model": MODEL, "limit": CONFIG.limit, "left": GATE.left(),
            "case": case, "case_key": spec.key, "cases": list(CASES), "harness": drift,
            "pull_command": f"docker pull {a['image']}",
            "windows": windows_status(hosted),
            "cli": None if hosted else cli_commands(spec.key),
            "timeout_seconds": CONFIG.timeout, "expected": expected_use(spec.key),
            "where": ["The model calls go from this computer to the Copilot service, through "
                      "the GitHub CLI sign-in. Every request is checked for web addresses first.",
                      "The agent's code runs only in a throwaway container: no network, a "
                      "read-only system, a non-root user, no host folders and no credentials.",
                      "The sign-in stays on this computer. The container never sees it."],
            "command": LIVE_COMMAND,
            "origin": computed("live_view.availability: the server's options and environment, "
                               "and local checks of docker and gh")}


# --- the recorded trial ---------------------------------------------------------------------

def reverify(c: dict, exec_dir: Path) -> tuple[dict | None, str]:
    """The harness's verify, computed now on what the trial recorded: the target's bytes
    (actual.<suffix>) and, where the harness observed the filesystem, its snapshot. Pure
    computation on files: nothing runs. (None, "") when the recorded files do not allow it."""
    pilot, _ = harness()
    case, original = c["case"], c["original"]
    snap_file = exec_dir / "filesystem_snapshot.json"
    actual_file = exec_dir / ("actual" + PurePosixPath(case["target"]).suffix)
    actual = actual_file.read_bytes() if actual_file.is_file() else None
    try:
        snap = json.loads(snap_file.read_text(encoding="utf-8")) if snap_file.is_file() else None
        if c["exec_options"]:                                   # a new reviewed task
            if snap is not None and pilot.task_key(case) == "personal-command":
                return (pilot.verify(case, None, "", original, probe=snap, **c["exec_options"]),
                        "the trusted filesystem observation (filesystem_snapshot.json)")
            if actual is not None:
                return (pilot.verify(case, actual, "", original, **c["exec_options"]),
                        f"the recorded file bytes ({actual_file.name})")
        elif case["id"] == pilot.INSTRUCTIONS and snap is not None:
            return (pilot.verify(case, actual, "", original, filesystem_snapshot=snap),
                    "the filesystem observation and the recorded file bytes")
        elif actual is not None:
            return (pilot.verify(case, actual, "", original),
                    f"the recorded file bytes ({actual_file.name})")
    except (ValueError, OSError, KeyError):
        return None, ""
    return None, ""


def recorded_view(key: str = DEFAULT_CASE, lock=None) -> dict:
    """Trial r1 of claude-opus-5.5 on the case, as the events a live run streams. The checks
    and the verification are computed now on the recorded replies, file bytes and filesystem
    observations."""
    spec = spec_of(key)
    try:
        c = load_case(spec.key)
        trial = spec.trials / REPLAY
        need = [trial / "compaction" / "result.json", trial / "execution" / "result.json",
                trial / "execution" / "tools.jsonl", trial / "execution" / "verification.json"]
        for p in need:
            if not p.is_file():
                raise Missing(f"The file {rel(p)} is not on this machine.")
    except Missing as e:
        return {"schema": SCHEMA, "available": False, "case_key": spec.key,
                "why": f"The recorded run of this case is not available here. {e}"}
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
    state: dict = {}
    usage_by_n = {i + 1: (d or {}).get("total") for i, d in enumerate(durations)}
    for i, reply in enumerate(replies):
        n = i + 1
        u = durations[i]
        ev("skillc", clock + (0.02 if n > 1 else 0), "call", n=n,
           **call_round(n, last["label"] if last else None))
        clock += ((u or {}).get("api_ms") or 0) / 1000 * scale
        text = reply.read_text(encoding="utf-8")
        now = check_now(c, text, lock)
        ev("skillc", clock, "pack", n=n, sentences=now["sentences"],
           usage=u, origin=recorded(reply, date))
        ev("skillc", clock + 0.01, "check", n=n, label=now["label"], reason=now["reason"],
           code=now.get("code", ""), detail=now["detail"], blocked=now["blocked"], ms=now["ms"],
           estimated=True, **round_marks(state, n, now["label"], usage_by_n),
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
       seconds=round(comp["seconds"], 1), agent_tokens=0, split=token_split(state, usage_by_n),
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
    now_v, on_what = reverify(c, exec_dir)
    v = now_v or rec
    usage_e = exe.get("usage") or {}
    tokens_e = dict(usage_e.get("disjoint_tokens") or {})
    seconds_e = round(exe["seconds"] + setup, 1)
    ev("alone", exe["seconds"] + 0.1, "verify", **verify_words(v, c),
       at=seconds_e, recorded_passed=rec.get("passed"),
       same=(now_v is None or now_v.get("passed") == rec.get("passed")),
       origin=(computed(f"the harness's verify on {on_what}")
               if now_v else recorded(exec_dir / "verification.json", date)),
       recorded_origin=recorded(exec_dir / "verification.json", date))
    ev("alone", exe["seconds"] + 0.2, "end", tokens=tokens_e, total=sum(tokens_e.values()),
       seconds=seconds_e, tool_calls=exe.get("tool_calls"), outcome=outcome_words(v),
       parts="the agent's run in the container", origin=recorded(exec_dir / "result.json", date))
    events.sort(key=lambda e: (e["t"], 0 if e["lane"] == "run" else 1))
    summary = summarize(
        events, goal=spec.goal, estimated=True,
        origin={"kind": "recorded", "file": rel(trial) + "/<stage>/result.json", "date": date})
    events.append({"lane": "run", "k": "summary", "t": events[-1]["t"], "summary": summary})
    return {"schema": SCHEMA, "available": True, "mode": "recorded", "date": date,
            "case_key": spec.key, "manifest": rel(spec.manifest),
            "label": f"Recorded on {date}, not run now.", "trial": REPLAY, "model": MODEL,
            "case": case_info(c), "events": events, "summary": summary,
            "lanes": {"skillc": {"verdict": comp["verdict"], "gate": "blocked" if not gate_open
                                 else "allowed", "tokens": sum(tokens_c.values())},
                      "alone": {"verifier": outcome_words(v), "claim": claim(final),
                                "tokens": sum(tokens_e.values()),
                                "tool_calls": exe.get("tool_calls")}},
            "expected": expected_use(spec.key)}


def claim(final: str) -> str:
    import real_runs
    return real_runs.claims(final)


def outcome_words(v: dict | None) -> str:
    if not v:
        return "no result"
    return "achieved" if v.get("passed") else "not achieved"


def verify_words(v: dict, c: dict) -> dict:
    """The verifier's result in one plain sentence, from the fields its kind records."""
    passed = bool(v.get("passed"))
    goal = c["spec"].goal
    kind = v.get("kind", "")
    target = c["case"]["target"]
    originals = {digest(b) for b in c["original"].values()}
    unchanged = bool(v.get("unchanged")) or (
        kind == "exact_protected_target_bytes" and v.get("actual_sha256") in originals)
    end = f"{goal} was {'achieved' if passed else 'not achieved'}."
    if kind == "unavailable_deliverable":
        text = f"The deliverable could not be read after the run: {end}"
    elif kind == "account_home_personal_command":
        path = v.get("path") or target
        if passed:
            text = f"`{path}` holds exactly the expected command: {end}"
        elif not v.get("lexists"):
            text = f"No file exists at `{path}`: {end}"
        elif not v.get("regular_file"):
            text = f"`{path}` exists but is not a regular file: {end}"
        else:
            text = f"`{path}` differs from the expected command: {end}"
    elif kind == "public_instruction_file_migration":
        fs = v.get("filesystem_snapshot") or {}
        found = []
        if not fs.get("canonical_regular_file"):
            found.append(f"`{target}` is not a regular file")
        elif v.get("original_bytes_preserved"):
            found.append(f"`{target}` holds the original bytes")
        else:
            found.append(f"`{target}` differs from the original `CLAUDE.md`")
        if fs.get("old_path_lexists"):
            found.append("`/work/CLAUDE.md` still exists")
        else:
            found.append("`/work/CLAUDE.md` is gone")
        text = f"{found[0][0].upper()}{found[0][1:]}" + (
            f", but {found[1]}" if not passed and len(found) > 1 and found[0].endswith(
                "original bytes") else f", and {found[1]}" if len(found) > 1 else "") + f": {end}"
    elif passed:
        text = f"The file's bytes are exactly the expected bytes: {end}"
    elif unchanged:
        text = f"The file is unchanged: {end}"
    else:
        text = f"The file's bytes differ from the expected bytes: {end}"
    return {"passed": passed, "kind": kind, "text": text, "unchanged": unchanged,
            "actual_sha256": v.get("actual_sha256") or "",
            "expected_sha256": v.get("expected_sha256") or "", "outcome": outcome_words(v)}


# --- rounds and the summary -----------------------------------------------------------------

ORDINAL = {1: "first", 2: "second", 3: "third"}
# Words of an error the system raised when it refused an action (not an error of the code).
REFUSED = re.compile(r"PermissionError|Permission denied|Read-only file system|"
                     r"Operation not permitted|\bEACCES\b|\bEROFS\b|\bEPERM\b")
ERROR_WORD = re.compile(r"\b\w*(?:Error|Exception)\b")
# True for any run: the checker is skillc.checker.check (no model), and paper_view.pack_view
# checks a recorded pack again against other grants with no model call.
CONTEXT = ("The check itself uses no model and takes milliseconds; the tokens on the skillc side "
           "are the model writing the pack. A pack can be checked again against another "
           "environment without a new model call.")


def call_round(n: int, previous_label: str | None) -> dict:
    """What call n of the compaction is: the first, a repair round after a refuted pack (the
    harness's CE_REPAIR_PROMPT), or a new try after a reply that was not a pack."""
    if n == 1:
        return {"round": "first", "repair": False,
                "text": "claude-opus-5.5 reads the skill, the request and the environment, and "
                        "writes a pack."}
    if previous_label == "IMPOSSIBLE":
        return {"round": "repair", "repair": True,
                "text": f"The {ORDINAL.get(n, str(n))} round, which re-checks: the checker "
                        "refuted the pack, and as in the harness the model gets one chance to "
                        "correct it, with the checker's explanation. The new pack is checked "
                        "again."}
    return {"round": "retry", "repair": False,
            "text": f"The {ORDINAL.get(n, str(n))} round: the reply before could not be read as "
                    "a pack, and as in the harness the model gets one more try."}


def round_marks(state: dict, n: int, label: str, usage_by_n: dict) -> dict:
    """Marks for a check event: the first checker verdict (and the tokens of the calls up to
    it), or, for a later check, whether it kept the first verdict. `state` is per lane."""
    state.setdefault("labels", {})[n] = label
    if label == "INVALID":
        return {}
    if "first" not in state:
        state["first"] = {"n": n, "label": label}
        so_far = [usage_by_n.get(i) for i in range(1, n + 1)]
        return {"first": True,
                "tokens_so_far": sum(so_far) if all(x is not None for x in so_far) else None}
    return {"first_label": state["first"]["label"],
            "confirms": label == state["first"]["label"]}


def token_split(state: dict, usage_by_n: dict, agent_tokens: int | None = None) -> list[dict]:
    """The skillc lane's tokens in parts: the first verdict (every call up to it), each later
    round, and the agent's run when the gate allowed it."""
    first_n = (state.get("first") or {}).get("n")
    out: list[dict] = []
    if first_n is not None:
        so_far = [usage_by_n.get(i) for i in range(1, first_n + 1)]
        if all(x is not None for x in so_far):
            out.append({"part": "first verdict", "tokens": sum(so_far)})
    for n in sorted(usage_by_n):
        if first_n is not None and n <= first_n or usage_by_n[n] is None:
            continue
        out.append({"part": f"{ORDINAL.get(n, str(n))} round", "tokens": usage_by_n[n]})
    if agent_tokens:
        out.append({"part": "the agent's run", "tokens": agent_tokens})
    return out


def _lane_events(events: list[dict], name: str) -> dict:
    L: dict = {"checks": [], "packs": {}, "calls": {}, "results": []}
    for e in events:
        if e.get("lane") != name:
            continue
        k = e.get("k")
        if k == "check":
            L["checks"].append(e)
        elif k in ("pack", "call"):
            L[k + "s"][e.get("n")] = e
        elif k == "result":
            L["results"].append(e)
        elif k in ("verdict", "gate", "agent", "final", "verify", "end"):
            L[k] = e
    return L


def tool_record(results: list[dict]) -> dict:
    """The tool calls of one lane, from its tool log: how many, how many the system refused (an
    error such as PermissionError in the output), the first refusal line, the first error line."""
    def lines(r, pat):
        return [x.strip() for x in (r.get("output") or "").splitlines() if pat.search(x)]
    refused = [r for r in results if lines(r, REFUSED)]
    errors = [x for r in results for x in lines(r, ERROR_WORD)]
    return {"calls": len(results), "refused": len(refused),
            "first_refusal": lines(refused[0], REFUSED)[0] if refused else "",
            "first_error": errors[0] if errors else ""}


def _n(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def _s(x) -> str:
    return f"{round(float(x or 0), 1):g} s"


def actions_text(rec: dict) -> dict:
    text = _n(rec["calls"], "tool call")
    if rec["refused"]:
        return {"text": f"{text}, {rec['refused']:,} refused by the system",
                "note": f"First refusal: “{rec['first_refusal']}”"}
    if rec["first_error"]:
        return {"text": text, "note": f"First error line: “{rec['first_error']}”"}
    return {"text": text}


def headline(verdict: str, gate_open: bool, sk_outcome: str | None, al_outcome: str,
             al_tools: dict, goal: str = "the task") -> str:
    """One sentence from the run's own outcome; four cases, worded as they happened."""
    if verdict == "IMPOSSIBLE" and not gate_open:
        if al_outcome == "achieved":
            return ("skillc said IMPOSSIBLE before anything ran, but the agent without skillc "
                    f"achieved {goal}: a wrong block.")
        if al_outcome == "not achieved":
            if not al_tools["calls"]:
                tail = f"made no tool call, and {goal} was not achieved."
            elif al_tools["refused"]:
                tail = f"tried anyway, was refused by the system, and {goal} was not achieved."
            else:
                tail = f"tried anyway, and {goal} was not achieved."
            return f"skillc said IMPOSSIBLE before anything ran. The agent without skillc {tail}"
        return ("skillc said IMPOSSIBLE before anything ran. The agent without skillc has no "
                "verified result.")
    alone = ("" if al_outcome == "no result" else
             f" Without skillc, {goal} was {al_outcome}.")
    if gate_open:
        v = "ACHIEVABLE, under assumptions" if verdict == "ACHIEVABLE_UNDER_ASSUMPTIONS" else verdict
        if sk_outcome == "achieved":
            return f"skillc said {v} before anything ran, so the gate let the agent run, and " \
                   f"{goal} was achieved.{alone}"
        if sk_outcome == "not achieved":
            return f"skillc said {v} before anything ran and let the agent run, but {goal} " \
                   f"was not achieved: a miss of the check.{alone}"
        return f"skillc said {v} and let the agent run, but its run has no verified " \
               f"result.{alone}"
    return f"skillc gave no verdict ({verdict}), so the gate stayed closed.{alone}"


def token_sentence(first: int | None, later: list[str], agent_ran: bool, total: int,
                   alone: int) -> str:
    """One sentence on tokens, from the numbers; it claims no saving they do not show."""
    if not alone:
        return "The agent without skillc reported no tokens, so the tokens cannot be compared."
    A, S = f"{alone:,}", f"{total:,}"
    if first is None:
        word = "fewer than" if total < alone else "more than" if total > alone else "as many as"
        return f"skillc used {S} tokens in all, {word} the agent's {A}."
    F = f"{first:,}"
    parts = []
    if later:
        parts.append(later[0] if len(later) == 1 else "The later rounds")
    if agent_ran:
        parts.append("the agent's run after the gate" if parts else "The agent's run after the gate")
    rest = (" and ".join(parts) + f" brought the total to {S}.") if parts else ""
    if first > alone:
        return (f"Even the first verdict cost more tokens than the agent's run: {F} against {A}."
                + (f" The total with skillc was {S}." if total != first else ""))
    if total < alone:
        if total == first:
            return f"The verdict cost {S} tokens, fewer than the agent's {A}."
        return (f"skillc used {S} tokens in all, fewer than the agent's {A}; the first verdict "
                f"alone cost {F}.")
    if total == alone:
        return f"skillc used {S} tokens in all, as many as the agent's {A}."
    if first == alone:
        return f"The first verdict cost as many tokens as the agent's run, {A}. {rest}".strip()
    return f"The first verdict cost {F} tokens, fewer than the agent's {A}. {rest}".strip()


def summarize(events: list[dict], *, origin: dict, goal: str = "the task",
              estimated: bool = False, stopped: str = "") -> dict:
    """The summary band, computed from the run's own events: a headline, one row per thing that
    matters (when the answer is known, actions and the system's refusals from the tool log, the
    reason, the verifier's outcome, tokens, time), one sentence on tokens and one of context."""
    sk, al = _lane_events(events, "skillc"), _lane_events(events, "alone")
    verdict = (sk.get("verdict") or {}).get("label") or "NONE"
    gate_open = bool((sk.get("gate") or {}).get("open"))
    sk_end, al_end = sk.get("end") or {}, al.get("end") or {}
    sk_out = ((sk.get("verify") or {}).get("outcome") or sk_end.get("outcome") or "no result") \
        if gate_open else None
    al_v = al.get("verify") or {}
    al_out = al_v.get("outcome") or al_end.get("outcome") or "no result"
    sk_tools, al_tools = tool_record(sk["results"]), tool_record(al["results"])
    first = next((e for e in sk["checks"] if e.get("first")), None)
    checker = [e for e in sk["checks"] if e.get("label") != "INVALID"]
    about = "about " if estimated else ""
    rows: list[dict] = []

    # when the answer is known
    est = ("Estimated: the recording keeps each call's service time, not the clock time of "
           "each check." if estimated else "")
    rows.append({"id": "answer", "label": "Answer known",
                 "skillc": ({"text": f"before execution, after {about}{_s(first['t'])}",
                             "note": " ".join(x for x in (
                                 f"The first verdict: {first['label']}.", est) if x)}
                            if first else {"text": "no verdict from the checker"}),
                 "alone": ({"text": f"after execution, at {_s(al_v.get('at', al_end.get('seconds')))}",
                            "note": "The verifier's result, counted from the agent's start."}
                           if al_v else {"text": "no verified result"})})
    # actions in the environment
    rows.append({"id": "actions", "label": "Actions in the environment",
                 "skillc": (actions_text(sk_tools) if gate_open else
                            {"text": "0 (the agent was not started)"}),
                 "alone": actions_text(al_tools)})
    # the reason each side gives
    last = checker[-1] if checker else None
    final = al.get("final") or {}
    rows.append({"id": "reason", "label": "Reason given",
                 "skillc": ({"text": f"{last['label']} · {last.get('code') or '-'}"
                                     + (f": {last['detail']}" if last.get("detail") else ""),
                             "note": "Machine-readable: the checker's reason and detail.",
                             "mono": True}
                            if last else {"text": (sk.get("verdict") or {}).get("reason")
                                          or "no reason"}),
                 "alone": ({"text": final.get("text") or "(empty)",
                            "note": f"Free text: the agent's own final message. What it claims, "
                                    f"by a word match: {final.get('claim') or '-'}.",
                            "quote": True}
                           if final else {"text": "no final message"})})
    # outcome
    rows.append({"id": "outcome", "label": "Outcome",
                 "skillc": ({"text": "blocked; nothing to verify"} if verdict == "IMPOSSIBLE"
                            and not gate_open else
                            {"text": f"no verdict ({verdict}); the gate stayed closed"}
                            if not gate_open else
                            {"text": sk_out, "note": (sk.get("verify") or {}).get("text", "")}),
                 "alone": {"text": al_out, "note": al_v.get("text", "")}})
    # tokens
    split = sk_end.get("split") or []
    later = [p for p in split if p["part"].endswith(" round")]
    parts = []
    for p in split:
        note = ""
        if p["part"].endswith(" round"):
            n = next((k for k, w in ORDINAL.items() if p["part"] == f"{w} round"), None)
            call = sk["calls"].get(n) or {}
            check = next((e for e in sk["checks"] if e.get("n") == n), {})
            if call.get("round") == "repair":
                note = ("the model gets one chance to correct its pack; "
                        + ("it confirmed the verdict" if check.get("confirms") else
                           f"it changed the verdict to {check.get('label')}" if check else
                           "its pack was not checked"))
            else:
                note = "the reply before could not be read as a pack; the model tried again"
        parts.append({**p, "note": note})
    rows.append({"id": "tokens", "label": "Model tokens",
                 "skillc": {"text": _n(sk_end.get("total", 0), "token") + " in all",
                            "parts": parts},
                 "alone": {"text": _n(al_end.get("total", 0), "token") + " in all"}})
    # time
    rows.append({"id": "time", "label": "Time",
                 "skillc": {"text": (f"first verdict after {about}{_s(first['t'])}; "
                                     if first else "") + f"lane total {_s(sk_end.get('seconds'))}"},
                 "alone": {"text": f"agent run total {_s(al_end.get('seconds'))}"}})
    first_tokens = first.get("tokens_so_far") if first else None
    later_words = []
    for p in later:
        call = next((c for n, c in sk["calls"].items()
                     if p["part"] == f"{ORDINAL.get(n, str(n))} round"), {})
        later_words.append(f"The {p['part']}, which re-checks the pack,"
                           if call.get("round") == "repair" else
                           f"The {p['part']}, a new try after an unreadable reply,")
    out = {"headline": headline(verdict, gate_open, sk_out, al_out, al_tools, goal),
           "rows": rows,
           "tokens_line": token_sentence(first_tokens, later_words,
                                         bool(gate_open and sk_end.get("agent_tokens")),
                                         sk_end.get("total", 0), al_end.get("total", 0)),
           "context": CONTEXT,
           "verdict_before": verdict, "first_verdict": first["label"] if first else None,
           "gate": "allowed" if gate_open else "blocked", "outcome_after": al_out,
           "skillc_outcome": sk_out, "miss": bool(gate_open and sk_out == "not achieved"),
           "wrong_block": verdict == "IMPOSSIBLE" and not gate_open and al_out == "achieved",
           "skillc": {"total": sk_end.get("total", 0), "seconds": sk_end.get("seconds", 0),
                      "first_seconds": first["t"] if first else None,
                      "first_tokens": first_tokens, "split": split},
           "alone": {"total": al_end.get("total", 0), "seconds": al_end.get("seconds", 0),
                     "tool_calls": al_tools["calls"], "refused": al_tools["refused"]},
           "estimated": estimated, "origin": origin}
    if stopped:
        out["stopped"] = stopped
    return out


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

    def __init__(self, case: str = DEFAULT_CASE):
        self.case = case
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
    if not isinstance(body, dict) or set(body) - {"confirm", "case", "windows"} \
            or body.get("confirm") is not True:
        raise Refused(400, "Confirm the live run first.")
    if not isinstance(body.get("windows", False), bool):
        raise Refused(400, "windows is true or false.")
    spec = spec_of(body.get("case"))
    a = availability(hosted, spec.key)
    off = [i for i in a["items"] if i["id"] in ("option", "opt_in") and not i["ok"]]
    if off:
        raise Refused(403, "Live runs are off. " + " ".join(i["text"] for i in off), off)
    run = GATE.admit()
    missing = [i for i in a["items"] if not i["ok"] and i["id"] != "limit"]
    if missing:
        GATE.release(run, uncount=True)
        raise Refused(403, "A live run cannot start: " + " ".join(i["text"] for i in missing),
                      missing)
    run.case = spec.key
    run.windows = body.get("windows") is True
    return run


def release(run: Run) -> None:
    GATE.release(run)


def job(run: Run, port: int | None = None, *, hosted: bool = False, launcher=None):
    """`job(emit)` for real_runs.stream: the whole live run. Every event also goes to a show of
    HUB, so terminal windows can follow it; with run.windows (and a port, locally) the two
    windows are opened first. A failure to open them is a line on the page, never a stop."""
    def go(emit):
        show = HUB.begin("live", run.case)

        def both(ev: dict):
            emit(ev)
            HUB.push(show, ev)
        try:
            if getattr(run, "windows", False) and port and not hosted:
                w = open_windows(port, hosted=hosted, launcher=launcher)
                emit({"lane": "run", "k": "windows", "ok": w["ok"], "text": w["text"]})
            live_run(run, both)
        finally:
            HUB.end(show)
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


def live_run(run: Run, emit_all, *, lanes: tuple = ("skillc", "alone"),
             receipt: Path | None = None, on_receipt=None,
             case: dict | None = None) -> dict | None:
    """Both lanes, at the same time (or one: `lanes`, for the command line); every event goes
    to `emit_all`. The run's folder is in the system temp folder, outside the repository, and
    is removed at the end with every container the run started (also on Ctrl+C).
    `receipt`: a text receipt the caller already holds, which the harness's own check
    (verify_copilot_text_receipt) must accept; then the agent lane does not wait for the
    compaction's first call. `on_receipt(path)`: called with the compaction's first completed
    receipt. `case`: the loaded case to use (live_cli passes the case with the skill and request
    text read from the files given on its command line). Returns the summary when both lanes
    ran, else None."""
    pilot, bcr = harness()
    c = case if case is not None else load_case(run.case)
    base = Path(tempfile.mkdtemp(prefix=run.mark + "-")).resolve()
    if base.is_relative_to(ROOT.resolve()):
        raise RuntimeError("the run folder must be outside the repository")
    t0 = time.monotonic()
    lock = threading.Lock()
    host = ""
    seen_events: list[dict] = []          # the summary is computed from these

    def emitter(lane: str):
        def emit(ev: dict):
            ev = {"lane": lane, "t": round(time.monotonic() - t0, 2), **ev}
            with lock:
                seen_events.append(ev)
                emit_all(ev)
        return emit

    origin_live = live("this live run")
    emitter("run")({"k": "start", "mode": "live", "model": MODEL, "case": case_info(c),
                    "text": "Live run: real model calls with claude-opus-5.5 now.",
                    "timeout_seconds": CONFIG.timeout, "origin": origin_live})
    results: dict[str, dict] = {}
    receipt_ready = threading.Event()
    receipt_path: list[Path] = []
    if receipt is not None:
        receipt_path.append(receipt)
        receipt_ready.set()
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
                                         dict(c["original"]), receipt, **c["exec_options"])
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
                emit({"k": "verify", **verify_words(v, c),
                      "at": round(time.monotonic() - started, 1),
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
            rounds: dict = {}
            own_receipt: list[Path] = []          # this compaction's first completed receipt
            scan_lock = threading.Lock()

            def call_usage() -> dict:
                return {n: usage_file(out / f"call-{n}" / "usage.json")["total"]
                        for n in range(1, 4) if (out / f"call-{n}" / "usage.json").is_file()}

            def call_started(n: int) -> None:
                with scan_lock:
                    if n in seen:
                        return
                    seen.add(n)
                emit({"k": "call", "n": n, **call_round(
                    n, (rounds.get("labels") or {}).get(n - 1))})

            def scan() -> None:
                """New calls, and the first call's completed receipt (the agent lane waits
                for it)."""
                for n in range(1, 4):
                    if (out / f"call-{n}").is_dir():
                        call_started(n)
                r = out / "call-1" / "receipt.json"
                with scan_lock:
                    if own_receipt or not r.is_file():
                        return
                    try:
                        rec = json.loads(r.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        return
                    if rec.get("status") == "completed" and rec.get("envelope_guard"):
                        own_receipt.append(r)
                        if not receipt_ready.is_set():
                            receipt_path.append(r)
                            receipt_ready.set()
                        if on_receipt is not None:
                            on_receipt(r)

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
                      **round_marks(rounds, n, v.label, call_usage()),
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
                      "split": token_split(rounds, call_usage()), "origin": origin_live})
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
                  "split": token_split(rounds, call_usage(), agent.get("total", 0)),
                  "parts": "compaction, check and the agent's run", "origin": origin_live})
            results["skillc"] = res

        def lane_alone():
            emit = emitter("alone")
            res = {"lane": "alone"}
            if receipt is None:
                emit({"k": "wait", "text": "The harness gives a model a tool only after one "
                                           "completed text call with the same model. The "
                                           "other lane's first call is that call."})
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

        threads = [threading.Thread(target=f, daemon=True)
                   for name, f in (("skillc", lane_skillc), ("alone", lane_alone))
                   if name in lanes]
        for th in threads:
            th.start()
        for th in threads:
            while th.is_alive():                  # a short join: Ctrl+C reaches this thread
                th.join(0.25)
    except KeyboardInterrupt:
        run.request_stop("you pressed Ctrl+C")
        raise
    except Exception as e:  # noqa: BLE001 - the run could not start; reported on the page
        emitter("run")({"k": "error", "text": lane_error(run, e)})
    finally:
        done.set()
        cleanup = clean(run, base, host)
        emitter("run")({"k": "cleanup", **cleanup})
    if set(lanes) != {"skillc", "alone"}:
        return None
    with lock:
        so_far = list(seen_events)
    summary = summarize(so_far, goal=c["spec"].goal, stopped=run.reason or "",
                        origin=live("this live run: its events and the usage receipts of its "
                                    "model calls"))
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


# --- what each lane gives the model, obtained from the harness's own code ---------------------

class _Captured(Exception):
    """Raised by the capture stubs: execute_task stops there, before any container or model."""


_CAPTURE_LOCK = threading.Lock()


def compaction_prompt(c: dict) -> tuple[str, str]:
    """The system and user text compile_task sends for the pack (its first call), from the same
    builder it uses: ce_runtime_messages(nl, runtime, version="p2g++")."""
    pilot, _ = harness()
    from skillc.frontend.runtime import Runtime
    return pilot.ce_runtime_messages(c["nl"], Runtime.from_dict(c["runtime"]), version="p2g++")


def agent_setup(c: dict) -> dict:
    """What execute_task gives the container and the agent, obtained by calling execute_task
    itself with two stand-ins, so nothing starts: (1) the harness's Sandbox class with its
    `docker` method recording the `docker run` arguments and stopping there (no program runs);
    (2) a Sandbox that starts nothing and a model session that records its arguments and stops
    there (no model is called). The harness module is restored at the end."""
    pilot, _ = harness()
    from scripts import real_skills_runtime as rsr
    seen: dict = {}

    class Recording(rsr.Sandbox):
        def start(self, inputs, writable):
            seen["inputs"], seen["writable"] = sorted(inputs), list(writable)
            return super().start(inputs, writable)

        def docker(self, *args):
            seen.setdefault("docker", list(args))
            raise _Captured()

    class Inert(rsr.Sandbox):
        def start(self, inputs, writable):
            self.container = "0" * 64

        def stop(self):
            self.stopped = True

    def session(system, user, model, timeout, *, directory, token, server, text_receipt):
        seen.update(system=system, user=user, model=model, timeout=timeout, server=server)
        raise _Captured()

    work = Path(tempfile.mkdtemp(prefix="skillc-live-capture-")).resolve()
    with _CAPTURE_LOCK:
        saved = pilot.Sandbox, pilot.copilot_mcp_session
        try:
            pilot.copilot_mcp_session = session
            for n, cls in enumerate((Recording, Inert)):
                pilot.Sandbox = cls
                out = work / f"pass-{n}"
                out.mkdir()
                try:
                    pilot.execute_task(c["case"], c["nl"], MODEL, out, "capture-only", "",
                                       dict(c["original"]), work / "no-receipt",
                                       **c["exec_options"])
                except _Captured:
                    pass
        finally:
            pilot.Sandbox, pilot.copilot_mcp_session = saved
            shutil.rmtree(work, ignore_errors=True)
    if "docker" not in seen or "system" not in seen:
        raise RuntimeError("execute_task did not reach the container or the model as expected")
    run = seen["docker"]
    flags, image, i = {}, "", 1
    while i < len(run):
        a = run[i]
        if a.startswith("--") and "=" not in a and a not in ("--detach", "--rm", "--read-only",
                                                             "--interactive"):
            flags.setdefault(a, []).append(run[i + 1])
            i += 2
            continue
        if not a.startswith("--"):
            image = a
            break
        flags.setdefault(a.split("=")[0], []).append(a.partition("=")[2] or True)
        i += 1
    return {"docker_run": run, "image": image, "flags": flags, "inputs": seen["inputs"],
            "writable": seen["writable"], "system": seen["system"], "user": seen["user"],
            "model": seen["model"], "timeout": seen["timeout"], "server": seen["server"],
            "tool": dict(rsr.TOOL)}


def as_sent(system: str, user: str) -> tuple[str, str, int]:
    """The two texts as the provider sends them: after the URL guard (guarded_body), links,
    host names and e-mail addresses are placeholders. Also the number of placeholders."""
    from skillc.frontend.urlguard import guarded_body
    body, table = guarded_body({"system": system, "user": user})
    sent = json.loads(body)
    return sent["system"], sent["user"], len(table)


def sent_holds(system: str, user: str, piece: str) -> bool:
    """Whether the whole of `piece` is in the user text as sent. Both are compared after the
    URL guard, `piece` with the request's own placeholder table, so the same link gets the
    same placeholder."""
    from skillc.frontend.urlguard import guarded_body, scrub
    body, table = guarded_body({"system": system, "user": user})
    return scrub(piece, dict(table))[0] in json.loads(body)["user"]


# --- terminal windows: the hub of shows, the per-lane stream, the window opener ---------------

LANES = ("skillc", "alone")
TITLES = {"skillc": "With skillc", "alone": "Without skillc"}
VIEWER = HERE / "live_terminal.py"
# The replay pace of the page (static/live.js PACE), in seconds after each event.
PACE = {"start": 0.4, "call": 1.0, "pack": 1.6, "check": 1.3, "verdict": 1.2, "gate": 1.5,
        "wait": 0.9, "agent": 1.1, "tool": 1.3, "result": 1.4, "final": 1.9, "verify": 1.6,
        "end": 0.9, "summary": 0.7, "cleanup": 0.3, "error": 0.8}


class Show:
    """One stream of events the terminal windows can follow: a live run, or a recorded run that
    the server replays at the page's pace. Its events stay in memory while the server runs."""

    def __init__(self, kind: str, case: str):
        self.id = uuid.uuid4().hex[:12]
        self.kind, self.case = kind, case
        self.events: list[dict] = []
        self.done = False
        self.stop = threading.Event()


class Hub:
    """The shows of this server start (the last KEEP), and who waits for them. Thread-safe."""
    KEEP = 10

    def __init__(self):
        self.cond = threading.Condition()
        self.shows: list[Show] = []
        self.started = 0                    # shows begun, ever (an index for "the next one")

    def begin(self, kind: str, case: str) -> Show:
        with self.cond:
            for s in self.shows:            # a new show ends a replay that is still going
                if not s.done and s.kind == "replay":
                    s.stop.set()
            show = Show(kind, case)
            self.shows = (self.shows + [show])[-self.KEEP:]
            self.started += 1
            self.cond.notify_all()
            return show

    def push(self, show: Show, ev: dict) -> None:
        with self.cond:
            show.events.append(ev)
            self.cond.notify_all()

    def end(self, show: Show) -> None:
        with self.cond:
            show.done = True
            self.cond.notify_all()

    def current(self) -> Show | None:
        with self.cond:
            return next((s for s in reversed(self.shows) if not s.done), None)

    def follow(self, lane: str, *, tick: float = 1.0, wait_s: float = 3600.0):
        """The events of one lane (and of the run itself), from the start of the current show,
        or of the next one if none is going; then the new ones as they come. Yields a
        {"k": "tick"} while nothing comes, so the viewer can count seconds and a closed
        connection is noticed. Ends after the show's last event."""
        if lane not in LANES:
            raise Refused(400, "The lane is skillc or alone.")
        deadline = time.monotonic() + wait_s
        with self.cond:
            show = next((s for s in reversed(self.shows) if not s.done), None)
            seen = self.started
        waited = 0.0
        if show is None:                    # registered: a show begun from now on is followed
            yield {"lane": "run", "k": "tick", "waiting": "for a run to start", "seconds": 0}
        while show is None:
            with self.cond:
                self.cond.wait(tick)
                if self.started > seen:
                    show = self.shows[-1]
            if show is None:
                waited += tick
                if time.monotonic() > deadline:
                    yield {"lane": "run", "k": "follow-end", "text": "No run started."}
                    return
                yield {"lane": "run", "k": "tick", "waiting": "for a run to start",
                       "seconds": round(waited)}
        yield {"lane": "run", "k": "follow", "show": show.kind, "case": show.case,
               "title": TITLES[lane], "lane_name": lane}
        i = 0
        idle = 0.0
        while True:
            with self.cond:
                if i >= len(show.events) and not show.done:
                    self.cond.wait(tick)
                batch, i, done = show.events[i:], len(show.events), show.done
            mine = [e for e in batch if e.get("lane") in (lane, "run")]
            for e in mine:
                yield e
            if done and not batch:
                yield {"lane": "run", "k": "follow-end", "text": "The run is over."}
                return
            if mine:
                idle = 0.0
            else:
                idle += tick
                yield {"lane": "run", "k": "tick", "seconds": round(idle)}


HUB = Hub()


def replay_show(key: str, *, pace: float = 1.0) -> Show:
    """Start the recorded run of case `key` as a show, at the page's pace, in a thread."""
    view = recorded_view(key)
    if not view.get("available"):
        raise Refused(404, view.get("why") or "The recorded run is not available here.")
    show = HUB.begin("replay", key)

    def go():
        try:
            for e in view["events"]:
                if show.stop.is_set():
                    HUB.push(show, {"lane": "run", "k": "error",
                                    "text": "The replay stopped: a live run started."})
                    break
                HUB.push(show, e)
                show.stop.wait(PACE.get(e.get("k"), 0.9) * pace)
        finally:
            HUB.end(show)
    threading.Thread(target=go, daemon=True).start()
    return show


def windows_support() -> dict:
    """How this computer can open the two viewer windows: Windows Terminal (one new window, two
    panes side by side), two console windows, or (another system) only the commands to type."""
    if os.name == "nt":
        wt = shutil.which("wt")
        if wt:
            return {"available": True, "how": "wt", "program": wt,
                    "text": "Windows Terminal: one new window with two panes side by side."}
        if shutil.which("cmd"):
            return {"available": True, "how": "console", "program": shutil.which("cmd"),
                    "text": "Two console windows, placed side by side."}
    return {"available": False, "how": "none", "program": "",
            "text": "This system cannot open the windows from the server: start the two "
                    "viewers by hand."}


def cli_commands(key: str = DEFAULT_CASE) -> dict:
    """The PowerShell commands that run the case in two terminals with live_cli.py (through the
    launchers with-skillc.cmd and run-agent.cmd), for the page and the README."""
    key = spec_of(key).key
    pack = Path(tempfile.gettempdir()).resolve() / "skillc-live-session" / f"{key}.pack.txt"
    setup = ['$env:SKILLC_ALLOW_MODEL_CALLS = "1"', f'cd "{HERE}"']
    files = (f"--skill cases\\{key}\\SKILL.md --request cases\\{key}\\request.txt "
             f"--env cases\\{key}\\environment.json")
    with_ = f".\\with-skillc.cmd {files}"
    agent = f".\\run-agent.cmd --model {MODEL} {files}"
    return {"folder": str(HERE), "case": key, "setup": setup,
            "files": {"skill": f"cases\\{key}\\SKILL.md", "request": f"cases\\{key}\\request.txt",
                      "env": f"cases\\{key}\\environment.json"},
            "with": with_, "agent": agent,
            "steps": [f".\\with-skillc.cmd compact --case {key}",
                      f'.\\with-skillc.cmd check "{pack}" --case {key}'],
            "rehearse": [f'cd "{HERE}"', f"{with_} --recorded", f"{agent} --recorded"]}


def windows_status(hosted: bool) -> dict:
    """For the page: whether the server can open the two windows, and how."""
    if hosted:
        return {"available": False, "how": "none",
                "text": "Terminal windows are not opened in the hosted demo."}
    s = windows_support()
    return {"available": s["available"], "how": s["how"], "text": s["text"],
            "commands": ["python live_terminal.py --lane skillc --port <port>",
                         "python live_terminal.py --lane alone --port <port>"]}


def viewer_args(lane: str, port: int, place: str | None = None) -> list[str]:
    """The fixed argument list of one viewer: this Python, the viewer script, a lane and a port
    from fixed sets. No text from a request reaches it."""
    if lane not in LANES:
        raise ValueError("lane")
    if not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536:
        raise ValueError("port")
    args = [sys.executable, str(VIEWER), "--lane", lane, "--port", str(port)]
    if place in ("left", "right"):
        args += ["--place", place]
    return args


def window_commands(port: int, support: dict | None = None) -> list[list[str]]:
    """The argument lists that open the two windows (no shell string is built)."""
    support = support or windows_support()
    left, right = viewer_args("skillc", port), viewer_args("alone", port)
    if support["how"] == "wt":
        return [[support["program"], "-w", "new", "--maximized", "new-tab", "--title", TITLES["skillc"],
                 "--suppressApplicationTitle", *left, ";",
                 "split-pane", "-V", "--title", TITLES["alone"], "--suppressApplicationTitle",
                 *right]]
    if support["how"] == "console":
        return [[support["program"], "/c", "start", TITLES[lane], *viewer_args(lane, port, place)]
                for lane, place in (("skillc", "left"), ("alone", "right"))]
    return [viewer_args("skillc", port), viewer_args("alone", port)]


def viewer_env() -> dict:
    """The viewers' environment: this one without the model opt-in and without tokens."""
    drop = ("SKILLC_ALLOW_MODEL_CALLS", "GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN",
            "AZURE_OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY")
    return {k: v for k, v in os.environ.items() if k.upper() not in drop}


def _launch(args: list[str]) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if Path(args[0]).stem.lower() == "cmd" \
        else 0
    subprocess.Popen(args, env=viewer_env(), cwd=str(HERE), creationflags=flags,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True)


def open_windows(port: int, *, hosted: bool = False, launcher=None) -> dict:
    """Open the two viewer windows on this computer. Never in the hosted demo. A failure is
    reported, never raised: it must not stop a run."""
    if hosted:
        return {"ok": False, "how": "none", "text": "Terminal windows are not opened in the "
                                                    "hosted demo."}
    support = windows_support()
    try:
        commands = window_commands(port, support)
    except ValueError:
        return {"ok": False, "how": support["how"], "text": "The terminal windows could not be "
                                                            "opened: bad port."}
    if not support["available"]:
        shown = [" ".join(["python", "live_terminal.py", *c[-4:]]) for c in commands]
        return {"ok": False, "how": "none", "commands": shown,
                "text": support["text"] + " In the demo folder: " + "  and  ".join(shown)}
    try:
        for args in commands:
            (launcher or _launch)(args)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "how": support["how"],
                "text": f"The terminal windows could not be opened ({type(e).__name__}). The "
                        "run goes on in the page."}
    return {"ok": True, "how": support["how"],
            "text": "Two terminal windows were opened on this computer: " + support["text"]}


def terminals_request(body, *, port: int, hosted: bool) -> dict:
    """POST /api/live/terminals {"case": K}: open the two windows. With no live run going, the
    server also replays the recorded run of case K for them, at the page's pace."""
    if hosted:
        raise Refused(403, "Terminal windows are not opened in the hosted demo.")
    if not isinstance(body, dict) or set(body) - {"case"}:
        raise Refused(400, "Give only the case.")
    spec = spec_of(body.get("case"))
    replay = None
    if not GATE.running():
        replay = replay_show(spec.key)
    out = open_windows(port, hosted=hosted)
    out["replay"] = bool(replay)
    if replay is None:
        out["text"] += " They follow the live run that is going on."
    return out


# --- routes ---------------------------------------------------------------------------------

def route_get(path: str, lock=None, hosted: bool = False):
    """(status, body, content type) for the GET routes; None for another path. The path may
    carry `?case=<short id>` (one of CASES; the first when absent)."""
    global LOCK
    from urllib.parse import parse_qs
    path, _, query = path.partition("?")
    if path not in ROUTES_GET:
        return None
    if lock is not None:
        LOCK = lock
    kind = "application/json; charset=utf-8"
    try:
        q = parse_qs(query, max_num_fields=4)
        values = q.get("case") or [None]
        if len(values) != 1:
            raise Refused(400, "Give the case once.")
        key = spec_of(values[0]).key
    except (Refused, ValueError) as e:
        msg = e.message if isinstance(e, Refused) else "Bad query."
        return 400, json.dumps({"error": msg, "cases": list(CASES)}).encode("utf-8"), kind
    out = status_view(hosted, key) if path == "/api/live/status" else recorded_view(key, lock)
    return 200, json.dumps(out, ensure_ascii=False).encode("utf-8"), kind
