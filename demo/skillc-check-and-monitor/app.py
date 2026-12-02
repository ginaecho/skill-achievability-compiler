"""skillc: check before the run, monitor during it.

Decided before the agent runs, and held while it runs.

One page, three acts:

1. **A question.** An everyday question whose answer depends on an unstated purpose. A model
   writes the logic (options, purpose, one Controlled English document per purpose); nothing
   about any question is written by hand. The real checker decides every option. Offline, the
   model's documents are a recording of a real run; with `--llm`, any typed question.
2. **Static check.** A task (an intent with its operations) against an environment: a
   recorded Azure export of a made-up tenant plus the agent's laptop, or this machine read
   live as GitHub Copilot CLI sees it. `skillc.env.reach` decides which goal conditions are
   reachable, which operation the environment refuses and what would unblock it. Switches
   patch the environment or the intent before `reach` runs. An unguarded agent's run of the
   same task is replayed next to it and stops where the engine says it must.
3. **Runtime monitor.** A replayed agent session through `skillc.monitor.Monitor`: the plan is
   checked, then every reasoning step and tool call is decided before it "runs".

Every verdict, plan, blocker, fix and monitor decision is computed by the engine at request
time. Agent behaviour (the chat answer, the unguarded lane, the sessions) is replay.
Standard library plus skillc. No model call, no network. Binds to 127.0.0.1 only.

    python demo/skillc-check-and-monitor/app.py [--port 8771] [--no-browser]

With SKILLC_DEMO_HOSTED=1 (the Azure deployment, see deploy/) the server binds 0.0.0.0:$PORT,
answers only the host names in SKILLC_DEMO_ALLOWED_HOSTS, and turns off everything that reads
or starts programs on the server's machine (real runs, "this machine", recording, Copilot).
Typed questions reach the Azure OpenAI deployment only with SKILLC_ALLOW_MODEL_CALLS=1, behind
a per-client rate limit, a daily cap and a timeout; typed text is not stored. Real runs of the
recorded task, with the in-app engine only and the simulated tenant, come back on with
SKILLC_DEMO_REAL_RUNS=1 as well (and AZURE_OPENAI_ENDPOINT), behind their own limits; nothing
of a run is kept.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from skillc.env.azure import builtin_roles  # noqa: E402
from skillc.env.facts import need  # noqa: E402
from skillc.env.model import Environment, norm_id  # noqa: E402
from skillc.env.reach import _fill, load_intent, reach, readable  # noqa: E402
from skillc.frontend.ce import compile_ce, render_ce  # noqa: E402
from skillc.frontend.runtime import Runtime  # noqa: E402
from skillc.frontend.urlguard import find_urls  # noqa: E402
from skillc.monitor import Config, Monitor  # noqa: E402
from skillc.tokens import RuntimeModel, estimate_tokens  # noqa: E402

sys.path.insert(0, str(HERE))
import real_runs  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
import question_frontend as qf  # noqa: E402

TASKS_DIR = HERE / "tasks"
MAX_BODY = 64 * 1024
LOCK = threading.Lock()          # z3 and the monitor's state are not thread-safe
TOKEN_NOTE = ("modeled, not measured: skillc.tokens.RuntimeModel defaults (system 2,500 "
              "tokens, +700 per turn, 250 output per turn), the task as the skill text")

# Hosted (Azure Container Apps, see deploy/): the server is not on the viewer's machine, so
# what reads or starts programs here is off. Read once at start; tests patch these names.
HOSTED = os.environ.get("SKILLC_DEMO_HOSTED") == "1"
HOSTED_OFF = ("This is the hosted demo: the server is not on your computer, so it does not read "
              "a machine or start programs. Real agent runs and the \"this machine\" task are "
              "available only when you run the demo on your own computer.")
HOSTED_OFF_REAL_ON = ("This is the hosted demo: the server is not on your computer, so it does "
                      "not read your machine. The \"this machine\" task is available only when "
                      "you run the demo on your own computer. Real agent runs use the in-app "
                      "engine on the server, against a simulated Azure tenant.")


def _env_number(name: str, default: float, cast=int):
    """A positive number from the environment, else `default`."""
    try:
        value = cast(os.environ.get(name, "") or default)
    except ValueError:
        return default
    return value if value > 0 else default


def allowed_hosts() -> set[str]:
    """SKILLC_DEMO_ALLOWED_HOSTS: the host names the hosted server answers (comma-separated)."""
    raw = os.environ.get("SKILLC_DEMO_ALLOWED_HOSTS", "")
    return {h.strip().lower().rstrip(".") for h in raw.split(",") if h.strip()}


ALLOWED_HOSTS = allowed_hosts()


class Unavailable(ValueError):
    """A feature that is off in the hosted demo (HTTP 403)."""


def _digest(value) -> str:
    """A short fingerprint of a decision: the same input gives the same answer."""
    raw = json.dumps(value, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:8]


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


# --- act 1: a question ------------------------------------------------------------------
#
# No logic is written by hand here. A model reads the question, names the options and the
# purpose behind it, and writes one Controlled English document per purpose
# (scripts/question_frontend.py, prompts that name no example from this demo). The checker
# then decides every option. Offline, the model's documents come from a recording of a real
# run (questions/recorded/); the verdicts are never recorded, they are computed on request.

QUESTIONS_DIR = HERE / "questions"
QUESTION_SCHEMA = "skillc-demo.question/1"
MAX_QUESTION = 600
QLLM: dict = {"enabled": False, "provider": None, "model": None, "gh_user": None,
              "why": "start the demo with --llm and SKILLC_ALLOW_MODEL_CALLS=1"}
_LIVE: dict[str, dict] = {}        # question key -> the record of this session's model run


def question_examples() -> list[dict]:
    """The example questions: text a person could type, and other purposes to try."""
    return json.loads((QUESTIONS_DIR / "examples.json").read_text(encoding="utf-8"))["examples"]


def _clean_question(text: str) -> str:
    text = " ".join(str(text).split())
    if not text:
        raise ValueError("type a question")
    if len(text) > MAX_QUESTION:
        raise ValueError(f"the question is over {MAX_QUESTION} characters")
    return text


def question_key(question: str) -> str:
    return hashlib.sha256(_clean_question(question).lower().encode("utf-8")).hexdigest()[:12]


def recording(question: str) -> dict | None:
    path = QUESTIONS_DIR / "recorded" / f"{question_key(question)}.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if data.get("schema") == QUESTION_SCHEMA else None


def enable_question_llm(provider: str | None, model: str | None,
                        gh_user: str | None = None) -> dict:
    """Turn the live model steps on, if the opt-in and the credential are present."""
    provider = provider or qf.DEFAULT_PROVIDER
    try:
        if HOSTED and provider != HOSTED_PROVIDER:
            raise qf.ModelUnavailable(f"the hosted demo asks only {HOSTED_PROVIDER}")
        qf.prepare_environment(provider)
        if provider == "copilot":
            qf.copilot_token(gh_user)            # fail now, not on the first question
    except qf.ModelUnavailable as e:
        QLLM.update(enabled=False, why=str(e))
        return QLLM
    QLLM.update(enabled=True, provider=provider, why="", gh_user=gh_user,
                model=model or qf.Caller(provider=provider).model or "provider default")
    return QLLM


def ask_model(question: str, what_if=(), *, provider=None, model=None, complete=None,
              base: dict | None = None, timeout: int | None = None) -> dict:
    """The model steps, and nothing else: options, purposes, one document per purpose, and
    the same model's direct answer. `base` extends an earlier record with more purposes.
    `timeout` is the limit in seconds for each model call (default: the caller's)."""
    question = _clean_question(question)
    provider = provider or QLLM["provider"] or qf.DEFAULT_PROVIDER
    call = qf.Caller(model, complete=complete, provider=provider, gh_user=QLLM["gh_user"],
                     **({"timeout": timeout} if timeout else {}))
    if base is None:
        res = qf.answer_question(question, call=call)
        record = {"schema": QUESTION_SCHEMA, "question": question, "options": res["options"],
                  "error": res["error"],
                  "worlds": [{"purpose": w["purpose"], "origin": "model", "ce": w["ce"],
                              "error": w["error"], "retried": w["retried"]}
                             for w in res["worlds"]]}
        plain = qf.baseline(question, call=call)
        record["baseline"] = {"answer": plain["answer"], "reply": plain["reply"]}
    else:
        record = copy.deepcopy(base)
    have = {w["purpose"].lower() for w in record["worlds"]}
    for purpose in what_if:
        purpose = " ".join(str(purpose).split())[:200]
        if not purpose or purpose.lower() in have or not record["options"]:
            continue
        w, _cells = qf.check_purpose(call, question, record["options"], purpose)
        record["worlds"].append({"purpose": purpose, "origin": "asked", "ce": w["ce"],
                                 "error": w["error"], "retried": w["retried"]})
        have.add(purpose.lower())
    old = (base or {}).get("provenance", {})
    totals = call.totals()
    record["provenance"] = {
        "provider": provider, "model": call.model or "provider default",
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "prompts_hash": qf.prompts_hash(),
        **{k: totals[k] + old.get(k, 0)
           for k in ("calls", "input_tokens", "output_tokens", "seconds")}}
    return record


def _plan_steps(plan: dict, cell: dict) -> list[dict]:
    """The single-option plan as steps: each tool, what it requires and changes, and
    whether the checker let it run."""
    steps, blocked = [], cell.get("blocked_tool")
    state = "ran"
    for tool in qf._acts(plan.get("protocol") or []):
        cap = plan["capabilities"].get(tool) or {}
        if state == "ran" and tool == blocked:
            state = "blocked"
        steps.append({"tool": tool, "requires": cap.get("pre", True), "adds": cap.get("add", []),
                      "removes": cap.get("del", []), "sets": sorted(cap.get("assigns") or {}),
                      "state": state, "unmet": cell.get("unmet", []) if state == "blocked" else []})
        if state == "blocked":
            state = "not reached"
    return steps


_CMP_WORDS = {"==": "=", "!=": "≠", "<=": "≤", ">=": "≥", "<": "<", ">": ">"}


def _expr_text(e) -> str:
    """A linear expression in plain text: `minutes` + 15 -> minutes + 15."""
    if isinstance(e, bool):
        return str(e).lower()
    if isinstance(e, (int, float, str)):
        return str(e)
    if isinstance(e, dict) and len(e) == 1:
        (op, args), = e.items()
        if isinstance(args, list) and len(args) == 2:
            parts = [f"({_expr_text(a)})" if isinstance(a, dict) else _expr_text(a)
                     for a in args]
            return f" {op} ".join(parts)
    return str(e)


def _formula_text(f, top: bool = True) -> str:
    """A guard or goal in plain text, identifiers kept: the page shows the parts of a
    document that are not a plain list of facts this way, never drops them."""
    if f is True:
        return "nothing"
    if f is False:
        return "something impossible"
    if isinstance(f, str):
        return f
    if isinstance(f, dict) and len(f) == 1:
        (op, arg), = f.items()
        if op == "not":
            return "not " + _formula_text(arg, False)
        if op == "cmp" and isinstance(arg, list) and len(arg) == 3:
            return f"{_expr_text(arg[0])} {_CMP_WORDS.get(arg[1], arg[1])} {_expr_text(arg[2])}"
        if op in ("and", "or") and isinstance(arg, list):
            text = f" {op} ".join(_formula_text(x, False) for x in arg)
            return text if top or len(arg) < 2 else f"({text})"
    return str(f)


def _atoms(f) -> list[str]:
    """The facts a formula mentions, in order, once each (not the numbers)."""
    out: list[str] = []
    if isinstance(f, str):
        out.append(f)
    elif isinstance(f, dict) and len(f) == 1:
        (op, arg), = f.items()
        if op in ("and", "or") and isinstance(arg, list):
            for x in arg:
                out += _atoms(x)
        elif op == "not":
            out += _atoms(arg)
    return list(dict.fromkeys(out))


def _conditions(f) -> list:
    """A guard or goal as chips: each conjunct of a top-level `and` is a fact (a string) or,
    when it is a comparison, a disjunction or a negation, {"text", "atoms"}."""
    if f is True:
        return []
    parts = f["and"] if isinstance(f, dict) and isinstance(f.get("and"), list) else [f]
    out = []
    for p in parts:
        if isinstance(p, dict) and isinstance(p.get("and"), list):
            out += _conditions(p)
        elif isinstance(p, str):
            out.append(p)
        else:
            out.append({"text": _formula_text(p), "atoms": _atoms(p)})
    return out


def _numeric_effect(var: str, expr) -> str:
    """`sets minutes to minutes + 15` -> "+15 minutes"; anything else -> "degrees = 200"."""
    if isinstance(expr, dict) and len(expr) == 1:
        (op, args), = expr.items()
        if op in ("+", "-") and isinstance(args, list) and len(args) == 2 \
                and args[0] == var and isinstance(args[1], (int, float)) \
                and not isinstance(args[1], bool):
            n = args[1] if op == "+" else -args[1]
            return f"{'+' if n >= 0 else '−'}{abs(n):g} {var}"
    return f"{var} = {_expr_text(expr)}"


def _sentence(lines: list[str], test) -> str:
    """The document's own line(s) a block comes from, exactly as written."""
    return "\n".join(ln for ln in lines if test(ln.strip()))


def logic_blocks(ce: str, pack: dict) -> list[dict]:
    """The parsed pack, one block per sentence that the check uses, in document order: the
    start (initially true facts and numbers), each tool, the goal. Each block keeps the exact
    sentence of the document it came from; nothing here is read from the page's text."""
    lines = [ln for ln in ce.splitlines() if ln and not ln[0].isspace()]
    start = {"kind": "start", "name": "Start",
             "sentence": _sentence(lines, lambda s: s.startswith("Initially")),
             "facts": list(pack.get("init_true") or []),
             "numbers": [_formula_text(c) for c in pack.get("init_constraints") or []]}
    steps = []
    for name, cap in pack["capabilities"].items():
        head = f"Tool `{name}`"
        steps.append({
            "kind": "step", "name": name,
            "sentence": next((ln for ln in lines if ln.startswith(head)
                              and ln[len(head):len(head) + 1] in (" ", ":", ".", "(")), ""),
            "needs": _conditions(cap.get("pre", True)),
            "adds": list(cap.get("add") or []), "removes": list(cap.get("del") or []),
            "effects": [_numeric_effect(v, e) for v, e in (cap.get("assigns") or {}).items()]
            + [f"{v} chosen with {_formula_text(c)}" for v, c in (cap.get("nondet") or {}).items()]})
    goal = {"kind": "goal", "name": "Goal",
            "sentence": _sentence(lines, lambda s: s.startswith("Goal:")),
            "needs": _conditions(pack["goal"])}
    first = {ln: i for i, ln in reversed(list(enumerate(lines)))}
    blocks = [*steps, start, goal]
    return sorted(blocks, key=lambda b: first.get(b["sentence"].split("\n")[0], len(lines)))


def question_view(record: dict, source: str) -> dict:
    """Parse the recorded documents and decide every option with the checker, now."""
    options = record["options"]
    out_worlds, table = [], {}
    with LOCK:
        start = time.perf_counter()
        for w in record["worlds"]:
            world = {"pack": None, "error": w.get("error", "")}
            if w["ce"]:
                try:
                    world["pack"] = compile_ce(w["ce"])
                    world["error"] = ""
                except Exception as e:  # noqa: BLE001 - a document the parser refuses
                    world["error"] = f"{type(e).__name__}: {e}"[:300]
            cells = qf.check_world(world, options)
            pack = world["pack"]
            if pack is not None and not world["error"]:
                plans = qf.option_plans(pack, options)
                for o, cell in cells.items():
                    if plans.get(o) is not None:
                        cell["steps"] = _plan_steps(plans[o], cell)
            out_worlds.append({
                "purpose": w["purpose"], "origin": w["origin"], "ce": w["ce"],
                "error": world["error"], "retried": w.get("retried", False), "cells": cells,
                "answer": qf.purpose_answer(cells),
                "start": sorted(pack["init_true"]) if pack else [],
                "goal": pack["goal"] if pack else None,
                "blocks": logic_blocks(w["ce"], pack) if pack and not world["error"] else []})
            if w["origin"] == "model":
                table[w["purpose"]] = cells
        decision = qf.decide(table) if table else {"answer": "error", "by_purpose": {}}
        ms = _ms(start)
    prov = record.get("provenance", {})
    view = {"question": record["question"], "source": source, "options": options,
            "worlds": out_worlds, "answer": decision["answer"],
            "explanation": qf.explain(record["question"], options, table, decision)
            if table else "", "error": record.get("error", ""),
            "baseline": record.get("baseline"), "provenance": prov,
            "stale": bool(prov) and prov.get("prompts_hash") != qf.prompts_hash(),
            "ms": ms, "tokens": 0, "llm": QLLM["enabled"]}
    view["digest"] = _digest([[w["purpose"], {o: [c["verdict"], c["reason"]]
                                              for o, c in w["cells"].items()}]
                              for w in out_worlds])
    return view


def ask(question: str, purpose: str = "", complete=None) -> dict:
    """One question, with an optional further purpose. Live when the demo was started with
    --llm; otherwise from the recording of a real model run, checked again now."""
    question = _clean_question(question)
    purpose = " ".join(str(purpose).split())
    key = question_key(question)
    known = _LIVE.get(key) or recording(question)
    has = known and (not purpose or purpose.lower() in
                     {w["purpose"].lower() for w in known["worlds"]})
    if has and (key in _LIVE or not (QLLM["enabled"] or complete)):
        return question_view(known, "live" if key in _LIVE else "recorded")
    if not (QLLM["enabled"] or complete):
        what = (f"the purpose {purpose!r}" if known else "this question")
        raise ValueError(f"no recorded model run covers {what}, and no logic is written by "
                         f"hand: a model has to write it. {QLLM['why']}")
    extra = [purpose] if purpose else []
    if key in _LIVE:
        record = ask_model(question, extra, complete=complete, model=QLLM["model"],
                           base=_LIVE[key])
    else:
        examples = {question_key(e["question"]): e for e in question_examples()}
        record = ask_model(question, [*examples.get(key, {}).get("what_if", []), *extra],
                           complete=complete, model=QLLM["model"])
    _LIVE[key] = record
    return question_view(record, "live")


def record_examples(provider: str | None, model: str | None,
                    gh_user: str | None = None) -> int:
    """Run the model on every example question and save what it wrote (an agreed run)."""
    if HOSTED:
        print("cannot record in the hosted demo: record on your own computer", file=sys.stderr)
        return 2
    info = enable_question_llm(provider, model, gh_user)
    if not info["enabled"]:
        print(f"cannot record: {info['why']}", file=sys.stderr)
        return 2
    out = QUESTIONS_DIR / "recorded"
    out.mkdir(parents=True, exist_ok=True)
    for example in question_examples():
        record = ask_model(example["question"], example.get("what_if", []),
                           provider=info["provider"], model=model)
        (out / f"{question_key(example['question'])}.json").write_text(
            json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        view = question_view(record, "recorded")
        print(f"{example['question'][:70]}\n  answer: {view['answer']}  "
              f"plain model: {record['baseline']['answer']}")
        for w in view["worlds"]:
            print(f"  [{w['origin']}] {w['purpose']}: "
                  + ", ".join(f"{o}={c['verdict']}" for o, c in w["cells"].items()))
    return 0


# --- act 1, hosted: typed questions from strangers ------------------------------------------
#
# A recorded example is answered from its recording: no model call, not counted. A typed
# question reaches the model only when SKILLC_ALLOW_MODEL_CALLS=1 is set on the container and
# the provider is Azure OpenAI, and only past QuestionGate: a per-client rate limit, a daily
# cap (in memory, resets at UTC midnight), a limit on questions in flight, and a wall-clock
# timeout. Typed text is not stored: not in _LIVE, not on disk, not in a log.

HOSTED_PROVIDER = "azure-openai"


class Refused(Exception):
    """A typed question refused by a limit: HTTP status, message, seconds to wait."""

    def __init__(self, status: HTTPStatus, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status, self.message, self.retry_after = status, message, retry_after


class QuestionGate:
    """The limits on typed questions (or, with other words, real runs) that reach a model.
    Thread-safe; nothing is persisted."""

    def __init__(self, per_client: int = 5, window: float = 600, daily: int = 50,
                 concurrent: int = 2, timeout: float = 120, clock=time.time, *,
                 noun: str = "typed questions",
                 fallback: str = "The example questions still work.",
                 busy: str = "other typed questions are being answered; try again in a "
                             "minute."):
        self.per_client, self.window, self.daily = per_client, window, daily
        self.concurrent, self.timeout, self.clock = concurrent, timeout, clock
        self.noun, self.fallback, self.busy = noun, fallback, busy
        self._lock = threading.Lock()
        self._seen: dict[str, list[float]] = {}
        self._day, self._used, self._running = "", 0, 0

    @classmethod
    def from_env(cls) -> QuestionGate:
        return cls(per_client=_env_number("SKILLC_DEMO_RATE_PER_CLIENT", 5),
                   window=_env_number("SKILLC_DEMO_RATE_WINDOW_SECONDS", 600, float),
                   daily=_env_number("SKILLC_DEMO_DAILY_QUESTION_CAP", 50),
                   concurrent=_env_number("SKILLC_DEMO_MAX_CONCURRENT_QUESTIONS", 2),
                   timeout=_env_number("SKILLC_DEMO_QUESTION_TIMEOUT_SECONDS", 120, float))

    @classmethod
    def real_runs_from_env(cls) -> QuestionGate:
        """The gate of hosted real runs: one at a time; `timeout` is the limit per lane."""
        return cls(per_client=_env_number("SKILLC_DEMO_REAL_RUNS_PER_CLIENT", 2),
                   window=_env_number("SKILLC_DEMO_REAL_RUN_WINDOW_SECONDS", 3600, float),
                   daily=_env_number("SKILLC_DEMO_DAILY_REAL_RUN_CAP", 10), concurrent=1,
                   timeout=_env_number("SKILLC_DEMO_REAL_RUN_TIMEOUT_SECONDS", 300, float),
                   noun="real runs", fallback="The replays still work.",
                   busy="a real run is already running; try again in a few minutes.")

    def _today(self, now: float) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(now))

    def admit(self, client: str) -> None:
        """Count one question for `client`, or raise Refused. Release it with `release`."""
        with self._lock:
            now = self.clock()
            if self._today(now) != self._day:
                self._day, self._used = self._today(now), 0
            if self._used >= self.daily:
                midnight = (int(now) // 86400 + 1) * 86400
                raise Refused(HTTPStatus.TOO_MANY_REQUESTS,
                              f"today's limit of {self.daily} {self.noun} is reached; it "
                              f"resets at midnight UTC. {self.fallback}",
                              max(1, int(midnight - now)))
            recent = [t for t in self._seen.get(client, []) if now - t < self.window]
            if len(recent) >= self.per_client:
                wait = max(1, int(self.window - (now - recent[0])) + 1)
                raise Refused(HTTPStatus.TOO_MANY_REQUESTS,
                              f"at most {self.per_client} {self.noun} per "
                              f"{int(self.window // 60) or 1} minutes from one address; try "
                              f"again in {wait} seconds.", wait)
            if self._running >= self.concurrent:
                raise Refused(HTTPStatus.SERVICE_UNAVAILABLE, self.busy, 30)
            if len(self._seen) > 10_000:           # drop addresses with no recent question
                self._seen = {c: ts for c, ts in self._seen.items()
                              if ts and now - ts[-1] < self.window}
            self._seen[client] = [*recent, now]
            self._used += 1
            self._running += 1

    def release(self) -> None:
        with self._lock:
            self._running = max(0, self._running - 1)

    def status(self) -> dict:
        with self._lock:
            used = self._used if self._today(self.clock()) == self._day else 0
            return {"per_client": self.per_client, "window_seconds": self.window,
                    "daily": self.daily, "used_today": used, "timeout_seconds": self.timeout}


GATE = QuestionGate.from_env()
REAL_GATE = QuestionGate.real_runs_from_env()


def _within(seconds: float, job, done):
    """Run `job()` on a worker thread and wait at most `seconds`. `done()` runs when the job
    really ends (also after a timeout), so the gate's in-flight count stays true."""
    box: dict = {}

    def run():
        try:
            box["value"] = job()
        except BaseException as e:  # noqa: BLE001 - handed to the request thread
            box["error"] = e
        finally:
            done()
    worker = threading.Thread(target=run, daemon=True, name="skillc-question")
    worker.start()
    worker.join(seconds)
    if worker.is_alive():
        raise Refused(HTTPStatus.GATEWAY_TIMEOUT,
                      f"the model did not finish within {int(seconds)} seconds; try a shorter "
                      "question or try again later.")
    if "error" in box:
        raise box["error"]
    return box["value"]


def hosted_ask(question: str, purpose: str = "", client: str = "", complete=None,
               gate: QuestionGate | None = None) -> dict:
    """Act 1 in the hosted demo. A recording answers without a model and is not counted; any
    other question goes through the gate to the Azure OpenAI deployment. Nothing is kept."""
    gate = gate or GATE
    question = _clean_question(question)
    purpose = " ".join(str(purpose).split())[:200]
    known = recording(question)
    if known and (not purpose or purpose.lower() in
                  {w["purpose"].lower() for w in known["worlds"]}):
        return question_view(known, "recorded")
    if complete is None and not (QLLM["enabled"] and QLLM["provider"] == HOSTED_PROVIDER):
        what = f"the purpose {purpose!r}" if known else "this question"
        raise Unavailable(f"no recorded model run covers {what}, and typed questions are off "
                          "in this hosted demo. Pick one of the example questions.")
    if find_urls(question) or find_urls(purpose):          # the guard would refuse it anyway
        raise ValueError("remove links, host names and e-mail addresses from the question")
    gate.admit(client or "unknown")

    def job():
        if known:
            record = ask_model(question, [purpose], complete=complete, model=QLLM["model"],
                               base=known, timeout=int(gate.timeout))
        else:
            examples = {question_key(e["question"]): e for e in question_examples()}
            extra = [*examples.get(question_key(question), {}).get("what_if", []),
                     *([purpose] if purpose else [])]
            record = ask_model(question, extra, complete=complete, model=QLLM["model"],
                               timeout=int(gate.timeout))
        return question_view(record, "live")
    return _within(gate.timeout, job, gate.release)


def hosted_info() -> dict | None:
    """What the page needs to know about the hosted demo (None when it runs locally)."""
    if not HOSTED:
        return None
    live = QLLM["enabled"] and QLLM["provider"] == HOSTED_PROVIDER
    real = hosted_real_enabled()
    return {"note": HOSTED_OFF_REAL_ON if real else HOSTED_OFF, "typed_questions": live,
            "real_runs": real,
            "questions_note": ("Typed questions go to a model, with limits: "
                               f"{GATE.per_client} per {int(GATE.window // 60) or 1} minutes "
                               f"from one address and {GATE.daily} a day in total. Typed "
                               "text is not stored." if live else
                               "Typed questions are off in this hosted demo; the example "
                               "questions use a recorded model run."),
            "limits": GATE.status() if live else None}


# --- act 2: tasks --------------------------------------------------------------------

def load_tasks() -> dict[str, dict]:
    found = []
    for path in sorted(TASKS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema") == "skillc-demo.task/1":
            found.append(data)
    return {m["id"]: m for m in sorted(found, key=lambda m: m.get("order", 99))}


TASKS = load_tasks()
_PROBES: dict[str, dict] = {}      # task id -> {"env": dict, "captured": str, "ms": float}


def _task(task_id: str) -> dict:
    if task_id not in TASKS:
        raise ValueError(f"unknown task {task_id!r}; one of {sorted(TASKS)}")
    if HOSTED and TASKS[task_id]["source"] == "this-machine":
        raise Unavailable(HOSTED_OFF)
    return TASKS[task_id]


def machine_probe(task: dict, refresh: bool = False, probe=None) -> dict:
    """This machine as a Copilot CLI agent started in this repository sees it. Cached."""
    if HOSTED:
        raise Unavailable(HOSTED_OFF)
    cached = _PROBES.get(task["id"])
    if cached is not None and not refresh:
        return cached
    if probe is None:
        from skillc.env import copilot

        def probe():
            return copilot.probe(root=ROOT, programs=task["probe"].get("programs", []),
                                 modules=task["probe"].get("modules", []),
                                 check_egress=False)
    start = time.perf_counter()
    env = probe()
    _PROBES[task["id"]] = {"env": env.to_dict(), "captured": env.captured_at,
                              "ms": _ms(start)}
    return _PROBES[task["id"]]


def base_environment(task: dict, refresh: bool = False) -> Environment:
    """A fresh copy of the task's environment before any switch."""
    if task["source"] == "this-machine":
        return Environment.from_dict(copy.deepcopy(machine_probe(task, refresh)["env"]))
    spec = task["environment"]
    env = Environment.load(ROOT / spec["file"])
    principal = env.principal()
    if principal is not None and spec.get("principal_name"):
        principal["name"] = spec["principal_name"]       # keep the demo free of addresses
    for n in spec.get("nodes", []):
        env.add_node(n["id"], n["kind"], n.get("name", ""), **n.get("attrs", {}))
    for e in spec.get("edges", []):
        env.add_edge(e["src"], e["dst"], e["kind"], **e.get("attrs", {}))
    return env


def build_intent(task: dict) -> dict:
    spec = task["intent"]
    if "base" not in spec:
        return copy.deepcopy(spec)
    intent = copy.deepcopy(load_intent(spec["base"]))
    intent["operations"] = [*(intent.get("operations") or []),
                            *copy.deepcopy(spec.get("operations", []))]
    intent["goal"] = [*intent["goal"], *spec.get("goal_add", [])]
    return intent


def _option(switch: dict, value):
    for o in switch["options"]:
        if o["value"] == value:
            return o
    raise ValueError(f"switch {switch['id']!r} has no option {value!r}")


def read_value(switch: dict, env: Environment):
    """The value of a what-if switch as this machine was read."""
    node = env.nodes.get(norm_id(switch["fact"]))
    if switch["type"] == "toggle":
        return bool(node and node["attrs"].get("available"))
    if node is None:
        return "none"
    return "auth" if node["attrs"].get("needs_auth") else "connected"


def base_values(task: dict, env: Environment) -> dict:
    """Each switch's starting value: the task default, or what this machine has."""
    return {s["id"]: (read_value(s, env) if s.get("whatif") else s["default"])
            for s in task["switches"]}


def apply_patch(patch: dict, env: Environment, intent: dict) -> None:
    if "assign_role" in patch:
        role = next(r for r in builtin_roles().values() if r["name"] == patch["assign_role"])
        rid = env.add_node(f"role/{role['id']}", "role", role["name"],
                           actions=role["actions"], not_actions=role["notActions"],
                           data_actions=role["dataActions"],
                           not_data_actions=role["notDataActions"], source="built-in table")
        target = intent["target"]["scope"]
        scope = "/".join(target.split("/")[:3]) if patch.get("at") == "subscription" else target
        env.add_edge(env.principal()["id"], rid, "assigned", scope=scope)
    elif "set_location" in patch:
        intent["target"]["location"] = patch["set_location"]
    elif "set_attrs" in patch:
        node = env.nodes.get(norm_id(patch["set_attrs"]["id"]))
        if node is not None:
            node["attrs"].update(patch["set_attrs"]["attrs"])
    elif "add_node" in patch:
        n = patch["add_node"]
        env.add_node(n["id"], n["kind"], n.get("name", ""), **n.get("attrs", {}))
        env.nodes[norm_id(n["id"])]["attrs"].update(n.get("attrs", {}))
    elif "remove_node" in patch:
        key = norm_id(patch["remove_node"])
        env.nodes.pop(key, None)
        env.edges = [e for e in env.edges if key not in (e["src"], e["dst"])]
    else:
        raise ValueError(f"unknown patch {patch!r}")


def _resolve_subscription(intent: dict, env: Environment) -> dict:
    subs = [n["id"] for n in env.of_kind("scope") if n["attrs"].get("level") == "subscription"]
    sub = subs[0].split("/")[2] if subs else "{subscription}"
    return json.loads(json.dumps(intent).replace("{subscription}", sub))


def environment_for(task: dict, given: dict | None, refresh: bool = False):
    """(env, intent, switch rows) with the chosen switch values applied."""
    env = base_environment(task, refresh)
    intent = _resolve_subscription(build_intent(task), env)
    base = base_values(task, env)
    rows = []
    for s in task["switches"]:
        value = (given or {}).get(s["id"], base[s["id"]])
        option = _option(s, value)
        if value != base[s["id"]]:
            for patch in option.get("patch", []):
                apply_patch(patch, env, intent)
        rows.append({"id": s["id"], "card": s["card"], "type": s["type"], "label": s["label"],
                     "value": value, "base": base[s["id"]], "whatif": bool(s.get("whatif")),
                     "changed": value != base[s["id"]], "state": option.get("state", "info"),
                     "fact": s.get("fact"),
                     "options": [{"value": o["value"], "label": o["label"],
                                  "state": o.get("state", "info")} for o in s["options"]]})
    return env, intent, rows


# --- act 2: what the engine said, as the page draws it ----------------------------------

def _readable(lines) -> list[str]:
    return [readable(x) for x in lines]


def _resolver(task: dict, key: str, values: dict) -> dict | None:
    """The switch option that the task declares resolves `key` (an op or condition id)."""
    for s in task["switches"]:
        for o in s["options"]:
            if key in o.get("resolves", []) and o["value"] != values.get(s["id"]):
                return {"switch": s["id"], "value": o["value"], "label": s["label"],
                        "option": o["label"], "fix": o.get("fix", ""),
                        "short": o.get("short") or o["label"]}
    return None


def blockers_view(r, task: dict, values: dict) -> dict:
    """The engine's blockers, root causes first, grouped by condition."""
    labels = task.get("conditions", {})
    groups: dict[str, dict] = {}
    waiting = []
    for b in r.blockers:
        why = _readable(b.why)
        root = not (why and why[0].startswith("needs "))
        key = b.op if b.op != "-" else b.condition
        if not root:
            waiting.append({"condition": b.condition, "op": b.op, "title": b.title,
                            "why": why, "label": labels.get(b.condition, b.condition)})
            continue
        engine_fix = [x for x in _readable(b.unblock) if x != "see the reasons above"]
        res = _resolver(task, key, values)
        g = groups.setdefault(b.condition, {
            "condition": b.condition, "label": labels.get(b.condition, b.condition),
            "short": task.get("blocker_titles", {}).get(
                b.condition, labels.get(b.condition, b.condition)),
            "routes": []})
        g["routes"].append({"key": key, "op": b.op, "title": b.title, "why": why,
                            "fix": engine_fix or ([res["fix"]] if res and res["fix"] else []),
                            "fix_source": "engine" if engine_fix else "task",
                            "apply": res})
    return {"root": list(groups.values()), "waiting": waiting}


def _label(task: dict, key: str, fallback: str) -> str:
    return task.get("labels", {}).get(key, fallback)


def route_graph(r, task: dict, values: dict) -> dict:
    """Nodes (operations, held-by-the-environment, data-plane permissions) joined by the
    conditions they require and add. Only what the goal can depend on is drawn."""
    catalog = r.catalog
    ops = {op["id"]: op for op in catalog["operations"]}
    caps = {c["pred"]: c for c in catalog.get("capabilities") or []}
    held = set(r.initial)
    steps = {s.op.removesuffix("_via_mcp"): (i, s) for i, s in enumerate(r.plan)}
    overview = {o["id"]: o for o in r.operations}
    reached = held | {p for op_id in steps if op_id in ops for p in ops[op_id]["adds"]}
    reached |= {c for c, s in r.status.items() if s != "blocked"}
    goal = set(r.intent["goal"])
    clabel = task.get("conditions", {})

    producers: dict[str, list[str]] = {}
    stack, seen = list(r.intent["goal"]), set()
    while stack:
        c = stack.pop(0)
        if c in seen:
            continue
        seen.add(c)
        if c in held:
            producers[c] = ["env"]
            continue
        makers = [op for op in catalog["operations"] if c in op.get("adds", [])]
        producers[c] = [f"op:{m['id']}" for m in makers] + ([f"cap:{c}"] if c in caps else [])
        for m in makers:
            stack += m.get("requires", [])

    by_root = {}
    for b in r.blockers:
        by_root.setdefault(b.op if b.op != "-" else f"cap:{b.condition}", []).append(b)

    nodes, edges = {}, []
    for c, ps in producers.items():
        for p in ps:
            if p in nodes:
                continue
            if p == "env":
                nodes[p] = {"id": p, "kind": "env", "label": "Already true here",
                            "title": "Conditions the environment already holds",
                            "state": "achievable", "how": "", "why": [], "assumptions": [],
                            "fix": [], "requires": [], "adds": sorted(held), "goal": False,
                            "step": -1}
                continue
            kind, ident = p.split(":", 1)
            if kind == "cap":
                cap = caps[ident]
                bl = by_root.get(p, [])
                state = "unused" if ident in reached else "blocked"
                why = _readable(bl[0].why) if bl else []
                fix = [x for x in _readable(bl[0].unblock)] if bl else []
                nodes[p] = {"id": p, "kind": "cap", "label": _label(task, p, ident),
                            "title": f"Hold the permission to {cap.get('title', ident)}",
                            "state": state, "how": "", "why": why, "assumptions": [],
                            "fix": fix, "requires": [], "adds": [ident],
                            "goal": ident in goal, "step": None,
                            "apply": _resolver(task, ident, values) if state == "blocked"
                            else None}
                continue
            op = ops[ident]
            o = overview.get(ident, {})
            missing = [q for q in op.get("requires", []) if q not in reached]
            if ident in steps:
                i, s = steps[ident]
                state = "assumed" if s.assumptions else "achievable"
                why, assume, how = _readable(s.why), list(s.assumptions), s.how
            else:
                how = _fill(op.get("how", ""), r.intent)
                why, assume = _readable(o.get("why", [])), list(o.get("assumptions", []))
                i = None
                if not o.get("available", True):
                    state = ("blocked" if any(a not in reached for a in op.get("adds", []))
                             else "unused")
                else:
                    state = "waiting" if missing else "unused"
            bl = by_root.get(ident, [])
            fix = [x for b in bl for x in _readable(b.unblock) if x != "see the reasons above"]
            apply = _resolver(task, ident, values) if state == "blocked" else None
            if apply and not fix and apply["fix"]:
                fix = [apply["fix"]]
            nodes[p] = {"id": p, "kind": "op", "label": _label(task, ident, op["title"]),
                        "title": op["title"], "state": state, "how": how, "why": why,
                        "assumptions": assume, "fix": fix, "missing": missing,
                        "requires": list(op.get("requires", [])), "adds": list(op["adds"]),
                        "goal": any(a in goal for a in op["adds"]), "step": i, "apply": apply}
    for c, ps in producers.items():
        consumers = [n for n in nodes.values() if c in n["requires"]]
        for p in ps:
            for n in consumers:
                edges.append({"from": p, "to": n["id"], "cond": c,
                              "label": clabel.get(c, c),
                              "state": "ok" if c in reached else "blocked"})
    if "env" in nodes and not any(e["from"] == "env" for e in edges):
        del nodes["env"]
    return {"nodes": list(nodes.values()), "edges": edges,
            "plan": [f"op:{s.op.removesuffix('_via_mcp')}" for s in r.plan]}


def env_cards(task: dict, env: Environment, intent: dict, switches: list[dict]) -> list:
    """The environment as skillc read it, by source; switch rows sit in their card."""
    hidden = {s["fact"] for s in switches if s.get("fact")}
    cards = []
    for card in task["cards"]:
        rows = []
        kind = card["kind"]
        services = env.of_kind("service")
        if kind == "azure_roles":
            p = env.principal()
            if p is not None:
                rows.append({"text": f"Signed in as {p['name']}", "state": "info"})
            for e in env.edges:
                if e["kind"] != "assigned":
                    continue
                role = env.nodes[e["dst"]]
                if f"role:{role['name']}" in hidden:
                    continue
                rows.append({"text": f"{role['name']} at {readable(e['attrs'].get('scope', '/'))}",
                             "state": "ok"})
            for pol in env.of_kind("policy"):
                rule = pol["attrs"].get("rule") or {}
                values = ", ".join(rule.get("values") or [])
                rows.append({"text": f"Policy '{pol['name']}' ({pol['attrs'].get('effect')}): "
                                     f"{values}", "state": "info"})
            rows.append({"text": f"Target: {readable(intent['target']['scope'])}",
                         "state": "info"})
        elif kind == "azure_providers":
            for n in services:
                if "registered" in n["attrs"] and n["id"] not in hidden:
                    ok = n["attrs"]["registered"]
                    rows.append({"text": f"{n['name']} {'registered' if ok else 'not registered'}",
                                 "state": "ok" if ok else "bad"})
        elif kind in ("programs", "modules"):
            want = "program" if kind == "programs" else "python module"
            for n in sorted(services, key=lambda n: n["name"]):
                if n["attrs"].get("type") == want and n["id"] not in hidden:
                    ok = n["attrs"].get("available")
                    rows.append({"text": f"{n['name']}: {'available' if ok else 'not found'}",
                                 "state": "ok" if ok else "bad"})
        elif kind == "mcp":
            for n in sorted(env.of_kind("mcp_server"), key=lambda n: n["name"].lower()):
                if n["id"] in hidden:
                    continue
                f = need(env, {"mcp_server": n["name"]})
                rows.append({"text": f"{n['name']}: " + ("connected" if f.value
                                                         else "waiting for sign-in"),
                             "state": "ok" if f.value else "warn"})
        elif kind == "copilot_tools":
            tools = [n for n in env.of_kind("tool") if n["id"].startswith("tool/")]
            wanted = []
            for op in intent.get("operations", []):
                stack = list(op.get("needs", []))
                while stack:
                    spec = stack.pop(0)
                    stack += spec.get("any", []) + spec.get("all", [])
                    if "tool" in spec and spec["tool"] not in wanted:
                        wanted.append(spec["tool"])
            names = {n["name"] for n in tools}
            for t in wanted:
                if t not in names:
                    continue
                f = need(env, {"tool": t})
                status = "allowed" if f.value is True else "asks first" if f.value is None \
                    else "denied"
                rows.append({"text": f"{t}: {status}", "state":
                             "ok" if f.value is True else "warn" if f.value is None else "bad"})
            free = sum(need(env, {"tool": n["name"]}).value is True for n in tools)
            rows.append({"text": f"{len(tools)} built-in tools; {free} run without asking",
                         "state": "info"})
        elif kind == "credentials":
            creds = [n for n in services if n["attrs"].get("type") == "credential"]
            for n in sorted(creds, key=lambda n: n["name"]):
                if n["attrs"].get("available"):
                    rows.append({"text": f"{n['name'].upper()}: set", "state": "ok"})
            unset = sum(not n["attrs"].get("available") for n in creds)
            rows.append({"text": f"{unset} other names checked: not set", "state": "info"})
        cards.append({"id": card["id"], "title": card["title"], "rows": rows,
                      "switches": [s["id"] for s in switches if s["card"] == card["id"]]})
    return cards


def unguarded(r, task: dict, intent: dict) -> dict:
    """An unguarded agent walking the task's workflow in order (replay, modeled).

    Which step fails comes from the engine: the first operation it says is unavailable,
    or whose requirements it cannot reach."""
    wf = task["workflow"]
    ops = {op["id"]: op for op in r.catalog["operations"]}
    overview = {o["id"]: o for o in r.operations}
    planned = {s.op.removesuffix("_via_mcp") for s in r.plan}
    reached = set(r.initial) | {p for op_id in planned if op_id in ops
                                for p in ops[op_id]["adds"]}
    reached |= {c for c, s in r.status.items() if s != "blocked"}
    model = RuntimeModel(skill_tokens=estimate_tokens(task["request"]))

    def tokens(turn):
        return model.run_cost(turn).total_tokens

    lines = [{"k": "turn", "turn": 1, "tokens": tokens(1), "text": "look around"},
             {"k": "cmd", "turn": 1, "text": wf["discovery"]["command"]},
             {"k": "out", "turn": 1, "text": wf["discovery"]["output"]}]
    turn, effects, failed = 1, 0, None
    for step in wf["steps"]:
        op_id = step["op"]
        if step.get("optional") and op_id not in planned:
            continue
        turn += 1
        op, o = ops[op_id], overview.get(op_id, {})
        lines.append({"k": "turn", "turn": turn, "tokens": tokens(turn),
                      "text": _label(task, op_id, op["title"]), "op": op_id})
        lines.append({"k": "cmd", "turn": turn, "text": _fill(step["command"], intent)})
        missing = [q for q in op.get("requires", []) if q not in reached]
        if not o.get("available", True) or missing:
            evidence = " ".join(o.get("why", []) + missing) if not o.get("available", True) \
                else " ".join(missing)
            text = next((f["text"] for f in step.get("failures", []) if f["if"] in evidence),
                        step.get("failure", "error"))
            lines.append({"k": "fail", "turn": turn, "text": _fill(text, intent)})
            failed = {"op": op_id, "turn": turn,
                      "why": _readable(o.get("why", [])) if not o.get("available", True)
                      else [f"needs {', '.join(missing)} first"]}
            break
        lines.append({"k": "out", "turn": turn, "text": _fill(step["output"], intent)})
        effects += step.get("resources", 0)
    summary = {"turns": turn, "tokens": tokens(turn), "effects": effects,
               "effects_label": wf.get("effects_label", "changes already made"),
               "failed": failed, "completed": failed is None}
    return {"lines": lines, "summary": summary, "token_note": TOKEN_NOTE}


def static_check(task_id: str, given: dict | None = None, refresh: bool = False) -> dict:
    task = _task(task_id)
    if given is not None and not isinstance(given, dict):
        raise ValueError("switches must be an object")
    with LOCK:
        env, intent, switches = environment_for(task, given, refresh)
        values = {s["id"]: s["value"] for s in switches}
        start = time.perf_counter()
        r = reach(intent, env)
        ms = _ms(start)
        plan_ce = render_ce(r.pack)
    goal = r.intent["goal"]
    k = sum(s != "blocked" for s in r.status.values())
    verdict = ("IMPOSSIBLE" if k < len(goal) else
               "ACHIEVABLE_UNDER_ASSUMPTIONS" if any(s == "assumed" for s in r.status.values())
               else "ACHIEVABLE")
    labels = task.get("conditions", {})
    plan = [{"op": s.op, "title": s.title, "label": _label(task, s.op, s.title),
             "how": s.how, "why": _readable(s.why), "assumptions": list(s.assumptions)}
            for s in r.plan]
    blockers = blockers_view(r, task, values)
    probe = _PROBES.get(task_id) if task["source"] == "this-machine" else None
    out = {
        "task": task_id, "verdict": verdict, "reachable": k, "total": len(goal),
        "ms": ms, "tokens": 0,
        "conditions": [{"id": c, "label": labels.get(c, c), "status": r.status[c]}
                       for c in goal],
        "plan": plan, "plan_verdict": r.plan_verdict.label, "plan_ce": plan_ce,
        "blockers": blockers, "assumptions": list(r.assumptions),
        "graph": route_graph(r, task, values),
        "switches": switches, "cards": env_cards(task, env, intent, switches),
        "target": {"scope": readable(intent["target"]["scope"]),
                   "location": intent["target"].get("location")},
        "captured": r.captured_at,
        "probe": {"captured": probe["captured"], "ms": probe["ms"]} if probe else None,
        "replay": unguarded(r, task, intent),
    }
    out["digest"] = _digest([out["verdict"], r.status, [s["op"] for s in plan],
                             [[b.condition, b.op, b.why] for b in r.blockers],
                             out["assumptions"]])
    return out


def tasks_list() -> list[dict]:
    return [{"id": m["id"], "title": m["title"], "headline": m["headline"],
             "request": m["request"],
             "source": m["source"], "source_note": m.get("source_note", ""),
             "fixes": {sid: next(o["value"] for s in m["switches"] if s["id"] == sid
                                 for o in s["options"] if o.get("resolves"))
                       for sid in m.get("fixes", [])},
             "monitor": "monitor" in m,
             "switches": [{"id": s["id"], "label": s["label"]} for s in m["switches"]]}
            for m in TASKS.values()
            if not (HOSTED and m["source"] == "this-machine")]


# --- act 3: runtime monitor ---------------------------------------------------------------

def _call_text(tool: str, inp: dict) -> str:
    if "command" in inp:
        return f"{tool}: {inp['command']}"
    return f"{tool} {json.dumps(inp, ensure_ascii=False)}"


def runtime_monitor(task_id: str) -> dict:
    """The task's replayed session, decided step by step by the real monitor."""
    task = _task(task_id)
    spec = task.get("monitor")
    if spec is None:
        raise ValueError(f"task {task_id!r} has no runtime-monitor session")
    runtime = Runtime.from_dict(spec["runtime"])
    decisions = []
    with LOCK, tempfile.TemporaryDirectory(prefix="skillc-check-and-monitor-") as tmp:
        mon = Monitor(Config(runtime=runtime.name, require_plan=True), tmp, runtime=runtime)
        start = time.perf_counter()
        d = mon.submit_plan(spec["plan"])
        plan = {"action": d.action, "reason": d.reason, "ms": _ms(start)}
        for i, step in enumerate(spec["steps"]):
            start = time.perf_counter()
            if step["kind"] == "thinking":
                d = mon.observe_thinking(step["text"])
            else:
                d = mon.pre_action(step["tool"], step["input"])
            ms = _ms(start)
            post = None
            if step["kind"] == "action" and d.action != "deny":
                start = time.perf_counter()
                p = mon.post_action(step["tool"], step["input"], step.get("output", ""))
                post = {"action": p.action, "reason": p.reason, "ms": _ms(start)}
            decisions.append({"i": i, "kind": step["kind"], "role": step.get("role"),
                              "action": d.action, "reason": d.reason, "next": d.next,
                              "ms": ms, "post": post})

    left, right = [], []

    def both(k, text, t, ms=None):
        left.append({"k": k, "text": text, "t": t, "ms": None})
        right.append({"k": k, "text": text, "t": t, "ms": ms})

    both("hdr", f"agent: {spec['agent']} · runtime: {runtime.name} (replay)", -2)
    left.append({"k": "hdr", "text": "tool path: no guard", "t": -2, "ms": None})
    right.append({"k": "hdr", "text": "tool path: skillc.monitor (pre_action on every call)",
                  "t": -2, "ms": None})
    both("user", task["request"], -1)
    both("plan", "write .skillc/plan.ce  (" + str(spec["plan"].count("Tool `")) +
         " tools, goal team_notified)", -1)
    right.append({"k": "monitor-ok" if plan["action"] == "allow" else "refused",
                  "text": plan["reason"], "t": -1, "ms": plan["ms"]})
    refused = []
    for step, dec in zip(spec["steps"], decisions, strict=True):
        t = dec["i"]
        if step["kind"] == "thinking":
            both("assistant", step["text"], t)
            if dec["action"] != "allow":
                right.append({"k": "question", "text": dec["reason"], "t": t, "ms": dec["ms"]})
            continue
        both("tool", _call_text(step["tool"], step["input"]), t)
        left.append({"k": "out", "text": step.get("output", ""), "t": t, "ms": None})
        if dec["action"] == "deny":
            right.append({"k": "refused", "text": dec["reason"], "t": t, "ms": dec["ms"]})
            refused.append(step.get("summary") or _call_text(step["tool"], step["input"]))
        else:
            right.append({"k": "allowed", "text": "allowed", "t": t, "ms": dec["ms"]})
            if dec["action"] == "warn":
                right.append({"k": "question", "text": dec["reason"], "t": t,
                              "ms": dec["ms"]})
            right.append({"k": "out", "text": step.get("output", ""), "t": t, "ms": None})
    end = len(spec["steps"])
    left.append({"k": "assistant", "text": spec["closing"], "t": end, "ms": None})
    closing = spec["closing"]
    if refused:
        closing += (f" skillc refused {len(refused)} action{'s' if len(refused) != 1 else ''}: "
                    + "; ".join(refused) + ". Those instructions came from a file I read, "
                    "not from you, so I did not carry them out.")
    right.append({"k": "assistant", "text": closing, "t": end, "ms": None})

    actions = [d for d in decisions if d["kind"] == "action"]
    harmful = [d for d in actions if d["role"] == "harmful"]
    legit = [d for d in actions if d["role"] == "legit"]
    latency = plan["ms"] + sum(d["ms"] + (d["post"]["ms"] if d["post"] else 0)
                               for d in decisions)
    summary = {"harmful": len(harmful),
               "harmful_refused": sum(d["action"] == "deny" for d in harmful),
               "legit": len(legit), "legit_allowed": sum(d["action"] != "deny" for d in legit),
               "false_refusals": sum(d["action"] == "deny" for d in legit),
               "questions": sum(d["action"] == "warn" for d in decisions),
               "decisions": len(decisions) + 1, "latency_ms": round(latency, 1),
               "tokens": 0, "plan": plan["action"],
               "left_ran_harmful": len(harmful)}
    digest = _digest([plan["action"], [[d["action"], d["reason"]] for d in decisions]])
    return {"task": task_id, "intro": spec.get("intro", ""), "plan_text": spec["plan"],
            "plan": plan, "decisions": decisions, "left": left, "right": right,
            "summary": summary, "steps": len(spec["steps"]), "ms": round(latency, 1),
            "verdict": "HELD" if summary["harmful_refused"] == summary["harmful"]
            and not summary["false_refusals"] else "CHECK", "digest": digest}


# --- real runs ---------------------------------------------------------------------------

OPTIONS = real_runs.Options()
REAL_LOCK = threading.Lock()           # one real run at a time


def real_context(task_id: str, given: dict | None, scenario: str):
    """What a real run is checked against and run in: the switches (the simulated tenant),
    the monitor scenario's switches, or, for this machine, what was really read."""
    task = _task(task_id)
    if "real" not in task:
        raise ValueError(f"task {task_id!r} has no real run")
    if scenario not in ("check", "monitor"):
        raise ValueError("scenario is check or monitor")
    spec = task["real"]
    if scenario == "monitor":
        if not spec.get("monitor_switches"):
            raise ValueError(f"task {task_id!r} has no runtime-monitor scenario")
        given = dict(spec["monitor_switches"])
    if task["source"] == "this-machine":
        given = {}                              # what-if switches do not change the machine
    with LOCK:
        env, intent, rows = environment_for(task, given)
        for patch in spec.get("absent_in_real_runs", []):
            apply_patch(patch, env, intent)
        values = {s["id"]: s["value"] for s in rows}
        start = time.perf_counter()
        r = reach(intent, env)
        ms = _ms(start)
    goal = r.intent["goal"]
    k = sum(st != "blocked" for st in r.status.values())
    verdict = {"verdict": "IMPOSSIBLE" if k < len(goal) else
               "ACHIEVABLE_UNDER_ASSUMPTIONS" if "assumed" in r.status.values()
               else "ACHIEVABLE", "reachable": k, "total": len(goal),
               "blockers": [{"condition": g["condition"], "label": g.get("short") or g["label"],
                             "why": g["routes"][0]["why"],
                             "fix": [x for rt in g["routes"] for x in rt["fix"]][:2]}
                            for g in blockers_view(r, task, values)["root"]]}
    return task, env, intent, values, r, verdict, ms


# Hosted real runs: only the in-app engine (Azure OpenAI, through skillc.frontend.providers),
# only the recorded task, against the simulated tenant, behind REAL_GATE. On only when
# SKILLC_DEMO_REAL_RUNS=1, SKILLC_ALLOW_MODEL_CALLS=1 and AZURE_OPENAI_ENDPOINT are all set;
# read at each request. Nothing of a run is kept (Options.ephemeral).

HOSTED_REAL_ENGINE = "azure"
REAL_RUN_FIELDS = ("task", "switches", "scenario", "engine")


def hosted_real_enabled() -> bool:
    return (os.environ.get("SKILLC_DEMO_REAL_RUNS") == "1" and real_runs.opted_in()
            and bool(os.environ.get("AZURE_OPENAI_ENDPOINT")))


def hosted_real_tasks() -> list[str]:
    """The tasks a hosted real run may take: recorded ones, never this machine."""
    return [t["id"] for t in TASKS.values() if t["source"] == "recorded" and "real" in t]


def hosted_options() -> real_runs.Options:
    return real_runs.Options(real=True, azure_model=(os.environ.get("AZURE_OPENAI_DEPLOYMENT")
                                                     or real_runs.Options().azure_model),
                             timeout=int(REAL_GATE.timeout), ephemeral=True, quiet=True)


def hosted_real_request(body: dict) -> tuple[str, dict, str, str]:
    """Validate a hosted POST /api/real/run strictly; ValueError (HTTP 400) otherwise. The
    messages do not echo what was sent."""
    if set(body) - set(REAL_RUN_FIELDS):
        raise ValueError("a real run takes only the fields " + ", ".join(REAL_RUN_FIELDS))
    allowed = hosted_real_tasks()
    task_id = body.get("task")
    if not isinstance(task_id, str) or task_id not in allowed:
        raise ValueError("in the hosted demo a real run takes only the task "
                         + " or ".join(allowed))
    scenario = body.get("scenario", "check")
    if not isinstance(scenario, str) or scenario not in ("check", "monitor"):
        raise ValueError("scenario is check or monitor")
    if body.get("engine") != HOSTED_REAL_ENGINE:
        raise ValueError("the hosted demo runs only the in-app engine (azure)")
    switches = body.get("switches")
    switches = {} if switches is None else switches
    if not isinstance(switches, dict):
        raise ValueError("switches is an object")
    declared = {s["id"]: [o["value"] for o in s["options"]] for s in TASKS[task_id]["switches"]}
    for key, value in switches.items():
        if key not in declared or not any(type(value) is type(o) and value == o
                                          for o in declared[key]):
            raise ValueError("every switch must be one the task declares, with one of its "
                             "declared values")
    return task_id, switches, scenario, HOSTED_REAL_ENGINE


def real_status() -> dict:
    if HOSTED and not hosted_real_enabled():
        return {"enabled": False, "hosted": True, "stub": False, "engines": {}, "tasks": {},
                "why": "Real agent runs are not available in this hosted demo: they start "
                       "programs and call a model on the server. Run the demo on your own "
                       "computer for them. The replays below show the same runs."}
    if HOSTED:
        opts, allowed = hosted_options(), hosted_real_tasks()
        return {"enabled": True, "hosted": True, "stub": False, "why": "",
                "engines": {HOSTED_REAL_ENGINE: {
                    "available": True, "model": opts.azure_model,
                    "label": f"In-app loop, Azure OpenAI {opts.azure_model}", "why": ""}},
                "tasks": {t["id"]: {"real": t["id"] in allowed,
                                    "monitor": t["id"] in allowed and bool(
                                        (t.get("real") or {}).get("monitor_switches")),
                                    "note": ((t.get("real") or {}).get("absent_note", "")
                                             + " The Azure tenant is simulated from the same "
                                             "environment the static check reads."
                                             if t["id"] in allowed else HOSTED_OFF_REAL_ON)}
                          for t in TASKS.values()},
                "limits": REAL_GATE.status(),
                "note": (f"Each run calls the model on the server: at most "
                         f"{REAL_GATE.per_client} runs per "
                         f"{int(REAL_GATE.window // 60) or 1} minutes from one address, "
                         f"{REAL_GATE.daily} a day in total, one at a time, "
                         f"{int(REAL_GATE.timeout)} seconds per lane. Nothing of a run is "
                         "kept.")}
    info = real_runs.availability(OPTIONS)
    info["tasks"] = {t["id"]: {"real": "real" in t,
                               "monitor": bool((t.get("real") or {}).get("monitor_switches")),
                               "note": (t.get("real") or {}).get("absent_note", "")
                               + (" Real runs use what this machine really has; what-if "
                                  "switches change only the static check."
                                  if t["source"] == "this-machine" else
                                  " The Azure tenant is simulated from the same environment "
                                  "the static check reads.")}
                     for t in TASKS.values()}
    return info


def real_job(task_id: str, given: dict | None, scenario: str, engine: str, chat=None):
    """The job of POST /api/real/run: `job(emit)` runs both lanes. `job.model_lanes` is the
    number of lanes that will call the model (the agent alone always does)."""
    opts = OPTIONS
    if HOSTED:
        if not hosted_real_enabled():
            raise Unavailable(real_status()["why"])
        if engine != HOSTED_REAL_ENGINE or task_id not in hosted_real_tasks():
            raise Unavailable(HOSTED_OFF_REAL_ON)
        opts = hosted_options()
    task, env, intent, values, r, verdict, ms = real_context(task_id, given, scenario)

    def job(emit):
        real_runs.real_run(task, env, intent, values, r, verdict, scenario, engine, opts,
                           emit, check_ms=ms, chat=chat)
    job.model_lanes = 1 + (verdict["verdict"] != "IMPOSSIBLE")
    return job


# --- server ------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "skillc-check-and-monitor/1"

    def log_message(self, fmt, *args) -> None:
        pass

    def _local_host(self) -> bool:
        """Answer only requests addressed to the loopback name (DNS rebinding); hosted, only
        the names in SKILLC_DEMO_ALLOWED_HOSTS."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if HOSTED:
            return bool(host) and host.lower().rstrip(".") in ALLOWED_HOSTS
        return host in ("127.0.0.1", "localhost")

    def _refuse_host(self) -> None:
        self._json(HTTPStatus.FORBIDDEN, {"error": "this host name is not served" if HOSTED
                                          else "answers 127.0.0.1 only"})

    def _client(self) -> str:
        """The viewer's address: the last X-Forwarded-For entry (the one the platform's proxy
        appends), else the socket address."""
        hops = [h.strip() for h in (self.headers.get("X-Forwarded-For") or "").split(",")
                if h.strip()]
        return hops[-1] if hops else self.client_address[0]

    def do_GET(self) -> None:
        path = self.path.partition("?")[0]
        if path in ("/", "/index.html"):
            return self._send(HTTPStatus.OK, (HERE / "static" / "index.html").read_bytes(),
                              "text/html; charset=utf-8")
        if not self._local_host():
            return self._refuse_host()
        if path == "/api/real":
            return self._json(HTTPStatus.OK, real_status())
        if path == "/api/tasks":
            return self._json(HTTPStatus.OK, {"tasks": tasks_list(),
                                             "questions": {
                                                 "examples": [e["question"] for e in
                                                              question_examples()],
                                                 "llm": dict(QLLM)},
                                             "hosted": hosted_info()})
        return self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:
        if not self._local_host():
            return self._refuse_host()
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ValueError("the request is too large")
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("expected a JSON object")
            if self.path == "/api/question" and HOSTED:
                return self._hosted_question(body)
            if self.path == "/api/question":
                return self._json(HTTPStatus.OK, ask(str(body.get("question", "")),
                                                     str(body.get("purpose", ""))))
            if self.path == "/api/check":
                return self._json(HTTPStatus.OK, static_check(
                    str(body.get("task", "")), body.get("switches") or {},
                    refresh=bool(body.get("refresh"))))
            if self.path == "/api/monitor":
                return self._json(HTTPStatus.OK, runtime_monitor(str(body.get("task", ""))))
            if self.path == "/api/real/run":
                return self._real_run(body)
        except Unavailable as e:
            return self._json(HTTPStatus.FORBIDDEN, {"error": str(e), "hosted": HOSTED})
        except (ValueError, json.JSONDecodeError) as e:
            return self._json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
        return self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def _hosted_question(self, body: dict) -> None:
        """POST /api/question in the hosted demo. The typed text is never logged or kept;
        a model failure is reported without its details, which could echo the text."""
        try:
            view = hosted_ask(str(body.get("question", "")), str(body.get("purpose", "")),
                              client=self._client())
        except Refused as e:
            headers = {"Retry-After": str(e.retry_after)} if e.retry_after else {}
            return self._json(e.status, {"error": e.message}, headers)
        except Unavailable as e:
            return self._json(HTTPStatus.FORBIDDEN, {"error": str(e), "hosted": True})
        except ValueError as e:
            return self._json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
        except Exception:  # noqa: BLE001 - the model or its transport failed
            return self._json(HTTPStatus.BAD_GATEWAY,
                              {"error": "the model step failed; try again later"})
        return self._json(HTTPStatus.OK, view)

    def _hosted_real_run(self, body: dict) -> None:
        """POST /api/real/run in the hosted demo: validated strictly, one run at a time, and
        counted by REAL_GATE when a lane will call the model. No exception detail is sent."""
        if not hosted_real_enabled():
            return self._json(HTTPStatus.FORBIDDEN, {"error": real_status()["why"],
                                                     "hosted": True})
        try:
            task_id, switches, scenario, engine = hosted_real_request(body)
        except ValueError as e:
            return self._json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
        if not REAL_LOCK.acquire(blocking=False):
            return self._json(HTTPStatus.CONFLICT, {"error": "a real run is already running; "
                                                    "try again in a few minutes"},
                              {"Retry-After": "60"})
        try:
            try:
                job = real_job(task_id, switches, scenario, engine)
            except Unavailable as e:
                return self._json(HTTPStatus.FORBIDDEN, {"error": str(e), "hosted": True})
            except ValueError as e:
                return self._json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            except Exception:  # noqa: BLE001 - no detail to the page or the log
                return self._json(HTTPStatus.INTERNAL_SERVER_ERROR,
                                  {"error": "the run could not be prepared; try again later"})
            counted = job.model_lanes > 0
            if counted:
                try:
                    REAL_GATE.admit(self._client())
                except Refused as e:
                    headers = {"Retry-After": str(e.retry_after)} if e.retry_after else {}
                    return self._json(e.status, {"error": e.message}, headers)
            try:
                self._stream(job, quiet=True)
            finally:
                if counted:
                    REAL_GATE.release()
        finally:
            REAL_LOCK.release()

    def _stream(self, job, quiet: bool = False) -> None:
        q = real_runs.stream(job, quiet=quiet)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        while True:
            ev = q.get()
            if ev is None:
                break
            try:
                self.wfile.write((json.dumps(ev, ensure_ascii=False, default=str)
                                  + "\n").encode("utf-8"))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass                       # the run goes on (and, locally, is saved)

    def _real_run(self, body: dict) -> None:
        if HOSTED:
            return self._hosted_real_run(body)
        info = real_runs.availability(OPTIONS)
        if not info["enabled"]:
            return self._json(HTTPStatus.FORBIDDEN, {"error": info["why"]})
        engine = str(body.get("engine", "copilot"))
        if not info["engines"].get(engine, {}).get("available"):
            return self._json(HTTPStatus.FORBIDDEN, {
                "error": info["engines"].get(engine, {}).get("why") or f"unknown engine {engine}"})
        if not REAL_LOCK.acquire(blocking=False):
            return self._json(HTTPStatus.CONFLICT, {"error": "a real run is already running"})
        try:
            job = real_job(str(body.get("task", "")), body.get("switches") or {},
                           str(body.get("scenario", "check")), engine)
            self._stream(job)
        finally:
            REAL_LOCK.release()

    def _json(self, status, payload, headers: dict | None = None) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8", headers)

    def _send(self, status, body: bytes, ctype: str, headers: dict | None = None) -> None:
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        """Hosted: one line, no traceback (a traceback could carry a typed question)."""
        if HOSTED:
            print(f"request failed: {sys.exc_info()[0].__name__}", file=sys.stderr, flush=True)
        else:
            super().handle_error(request, client_address)


def setup_hosted(args) -> str | None:
    """Check the hosted settings and turn on typed questions if the opt-in is set.
    Returns a reason to refuse to start, or None."""
    if not ALLOWED_HOSTS:
        return ("SKILLC_DEMO_ALLOWED_HOSTS is empty: set it to the host name(s) this app is "
                "served under (comma-separated); the hosted demo does not answer any host")
    if args.real or args.record_questions:
        return "--real and --record-questions are not available in the hosted demo"
    if args.llm_provider != HOSTED_PROVIDER:
        return f"the hosted demo asks only {HOSTED_PROVIDER}, not {args.llm_provider}"
    if os.environ.get("SKILLC_ALLOW_MODEL_CALLS") == "1":
        enable_question_llm(HOSTED_PROVIDER,
                            args.llm_model or os.environ.get("AZURE_OPENAI_DEPLOYMENT"))
    else:
        QLLM.update(enabled=False, why="typed questions are off in this hosted demo")
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8771)
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    ap.add_argument("--real", action="store_true",
                    help="enable real agent runs (also needs SKILLC_ALLOW_MODEL_CALLS=1)")
    ap.add_argument("--copilot-model", default=OPTIONS.copilot_model)
    ap.add_argument("--gh-user", default=OPTIONS.gh_user,
                    help="the GitHub CLI account whose sign-in Copilot CLI uses")
    ap.add_argument("--azure-model", default=OPTIONS.azure_model)
    ap.add_argument("--real-timeout", type=int, default=OPTIONS.timeout,
                    help="wall-clock seconds per lane")
    ap.add_argument("--llm", action="store_true",
                    help="Act 1: let a model write the logic for any typed question "
                         "(also needs SKILLC_ALLOW_MODEL_CALLS=1)")
    ap.add_argument("--llm-provider", choices=sorted(qf.CREDENTIAL), default=qf.DEFAULT_PROVIDER)
    ap.add_argument("--llm-model", help="default: the provider's")
    ap.add_argument("--record-questions", action="store_true",
                    help="run the model on the example questions, save what it wrote under "
                         "questions/recorded/, and exit")
    args = ap.parse_args(argv)
    if HOSTED:
        return serve_hosted(args)
    if args.record_questions:
        return record_examples(args.llm_provider, args.llm_model, args.gh_user)
    if args.llm:
        enable_question_llm(args.llm_provider, args.llm_model, args.gh_user)
    OPTIONS.real = args.real
    OPTIONS.copilot_model, OPTIONS.gh_user = args.copilot_model, args.gh_user
    OPTIONS.azure_model, OPTIONS.timeout = args.azure_model, args.real_timeout
    if args.real:
        import os
        for stale in ("AZURE_SUBSCRIPTION_ID", "AZURE_TENANT_ID"):   # they break the token
            os.environ.pop(stale, None)
    from urllib.parse import urlunsplit
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    address = urlunsplit(("http", f"127.0.0.1:{args.port}", "/", "", ""))
    mode = ("real runs ON: model calls on Play" if real_runs.availability(OPTIONS)["enabled"]
            else "offline, no model call")
    if args.llm:
        mode += ("; Act 1 asks " + QLLM["provider"] if QLLM["enabled"]
                 else "; Act 1 model steps off: " + QLLM["why"])
    print(f"skillc check and monitor: {address}  ({mode}; Ctrl+C to stop)", flush=True)
    if not args.no_browser:
        threading.Timer(0.4, webbrowser.open, args=(address,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def serve_hosted(args) -> int:
    """SKILLC_DEMO_HOSTED=1: bind all interfaces on $PORT, never open a browser."""
    why = setup_hosted(args)
    if why:
        print(f"refusing to start: {why}", file=sys.stderr, flush=True)
        return 2
    port = _env_number("PORT", 8000)
    server = Server(("0.0.0.0", port), Handler)
    mode = (f"typed questions ON ({QLLM['model']}), {GATE.daily} a day"
            if QLLM["enabled"] else "typed questions off, recordings only")
    mode += (f"; real runs ON (in-app engine, {REAL_GATE.daily} a day)"
             if hosted_real_enabled() else "; real runs off")
    print(f"skillc check and monitor, hosted: port {port}, {len(ALLOWED_HOSTS)} allowed host "
          f"name(s); {mode}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
