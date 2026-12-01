"""Experimental front end: everyday decision questions with an unstated purpose.

    python scripts/question_frontend.py "The gas station is a 10-minute walk ... walk or drive?"

1. Purposes (one model call): the options the question offers, and one to three plausible
   purposes behind it, most plausible first. Strict JSON.
2. World model (one model call per purpose): ONE Controlled English document about the person
   acting in the world: where the person and each relevant object start, one Tool per option,
   the final Tool that achieves the purpose with everything it physically requires, the goal,
   and a protocol that is a choice with one branch per option. One located-error retry on a
   parse failure, as the existing CE path does.
3. Check (no model): one single-option plan per option (the branch replaces the protocol), each
   decided by the real checker; the unmet condition of a blocked guard; the numeric quantity
   reached when achievable.
4. Answer (no model): a table of purposes by options, and the answer rule (see `decide`).

Model calls go only through `skillc.frontend.providers` (the guarded provider) and need
SKILLC_ALLOW_MODEL_CALLS=1 and the provider's credential set by the caller:
AZURE_OPENAI_ENDPOINT for `azure-openai` (the default), ANTHROPIC_API_KEY for `anthropic`.
`copilot` uses a GitHub Copilot subscription instead of a key: the Copilot CLI installed on
this machine and the GitHub CLI sign-in of `--gh-user` (or COPILOT_GITHUB_TOKEN). Each call
is one tool-free guarded session whose receipt is kept under `runs/`. The checker and every
existing module are unchanged; this script only reads them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from skillc.checker import check  # noqa: E402
from skillc.frontend.ce import CEError, compile_ce, extract_ce  # noqa: E402
from skillc.frontend.prompts import CE_SYNTAX_GUIDE  # noqa: E402
from skillc.frontend.urlguard import assert_clean  # noqa: E402
from skillc.monitor import unmet_atoms  # noqa: E402
from skillc.pack import PackError  # noqa: E402

DEFAULT_MODEL = "gpt-5.4"
DEFAULT_PROVIDER = "azure-openai"
CREDENTIAL = {"azure-openai": "AZURE_OPENAI_ENDPOINT", "anthropic": "ANTHROPIC_API_KEY",
              "copilot": None}        # copilot: a subscription sign-in, no key variable
PROVIDER_MODEL = {DEFAULT_PROVIDER: DEFAULT_MODEL, "copilot": "gpt-6.2-sol"}

# --------------------------------------------------------------------------------------
# Prompts (frozen by `prompts_hash`)
# --------------------------------------------------------------------------------------

PURPOSES_SYSTEM = """\
You read an everyday decision question that a person asks about their own life. The person
does not say why they are asking. List:

- "options": the choices the question offers, each with a short lower-case id (one word or
  words joined by underscores, for example "walk") and its wording. If the question ends
  with a line "Options: ...", use exactly those wordings as "text", in that order.
- "purposes": the errand behind the question: what the person is going to get done in the
  world, as a short first-person phrase ("collect my prescription"). Normally there is
  exactly ONE: the errand that the place or the topic presupposes (a pharmacy presupposes
  picking something up there; a garage presupposes the car; an appointment presupposes
  whoever or whatever the appointment is for). If the question states the errand, that is
  the one. Add a second purpose only when the topic equally supports a second, clearly
  DIFFERENT errand in which different things have to be brought, taken away or present
  (collecting a thing versus returning it; buying something small versus fetching something
  bulky). Never more than two.

A purpose is never any of these:
- a preference about how to get it done: being faster, cheaper, closer, easier, more
  convenient, avoiding a trip. The numbers in the question already cover those.
- merely arriving or travelling: "get to the shop", "reach the station".
- a rewording or a vaguer version of a purpose already listed.
- "decide which option is better" or "get advice".

Reply with one JSON object only, no prose:
{"options": [{"id": "...", "text": "..."}], "purposes": ["..."]}
"""

WORLD_INSTRUCTIONS = """\
You write a formal model of the PERSON who asked the question, acting in the physical world,
in SkillC Controlled English (CE). You do not model an adviser, a recommendation or a
preference: the checker decides whether each option can achieve the purpose.

Write ONE CE document, for the purpose given:

1. Roles: `me` (add another role only if another person acts).
2. Initially true: where the person and each object the purpose involves start, as
   predicates (for example `me_at_home`, `bike_at_home`). Write facts only about things the
   question or the purpose mentions or plainly presupposes.
3. Initially: every numeric quantity the question gives (time in `minutes`, cost in `cost`)
   starts at 0, one line each.
4. One Tool per option, named after the option, that does what the option really does in the
   world: what it requires, what it adds and removes (an object comes along only if the option
   takes it along; an object left behind stays where it was), and `sets` each quantity by the
   number the question gives for that option.
5. One final Tool that achieves the purpose. It requires EVERYTHING the purpose physically
   needs at that moment: the person and every object involved, at the right place, in the
   right state. When more than one option's place or means can really do the job, write the
   requirement as `any of (...)` with one alternative per such option; leave an option out
   only because it truly cannot do the job, never because another option is more usual.
   Every limit or condition the question states (a size or weight limit, a capacity, an
   opening or closing time, a deadline, a timetable) must decide here: compare the numbers
   yourself, write the outcome as an initial fact for each option it holds for (for example
   `parcel_fits_depot`, `shop_open_on_arrival`), and require that fact in that option's
   alternative. An option whose limit is exceeded gets no such fact.
6. Goal: the outcome of the purpose. Add a numeric bound to the goal only if the question or
   the purpose states one ("within 10 minutes").
7. Protocol: one step, `me` chooses one of (observed), with one branch per option, labelled
   exactly with the option ids given. Each branch uses that option's Tool, then the final Tool.

Never add an option, a tool or a fact that would rescue a branch. Output ONLY the CE document,
inside one ```ce fenced block.
"""

WORLD_EXAMPLE = """\
Worked example.
Question: The bike shop is across the river. The ferry takes 5 minutes but does not carry
bicycles; riding over the bridge takes 15 minutes. Should I take the ferry or the bridge?
Options: ferry (take the ferry), bridge (ride over the bridge)
Purpose: get my bicycle repaired at the shop

```ce
Skill `bike-repair`.
Roles: `me`.
Tool `ferry` (owner `me`): adds `me_at_shop`; removes `me_at_home`; sets `minutes` to `minutes` + 5.
Tool `bridge` (owner `me`): requires `me_at_home` and `bike_at_home`; adds `me_at_shop`, `bike_at_shop`; removes `me_at_home`, `bike_at_home`; sets `minutes` to `minutes` + 15.
Tool `repair_bike` (owner `me`): requires `me_at_shop` and `bike_at_shop`; adds `bike_repaired`.
Initially true: `me_at_home`, `bike_at_home`.
Initially: `minutes` == 0.
Goal: `bike_repaired`.
Protocol:
  - `me` chooses one of (observed):
    - branch `ferry`:
      - `me` uses `ferry`.
      - `me` uses `repair_bike`.
    - branch `bridge`:
      - `me` uses `bridge`.
      - `me` uses `repair_bike`.
```
(The ferry leaves the bicycle at home, so `repair_bike` can never run on that branch.)
"""

WORLD_SYSTEM = WORLD_INSTRUCTIONS + CE_SYNTAX_GUIDE + "\n" + WORLD_EXAMPLE

WORLD_USER = """\
Question: {question}
Options: {options}
Purpose: {purpose}
"""

WORLD_RETRY = (
    "\n\nYour previous CE document was rejected by the deterministic parser:\n  {error}\n\n"
    "Previous document:\n```ce\n{text}\n```\nOutput the corrected CE document only.")

BASELINE_SYSTEM = "You answer everyday questions."
BASELINE_USER = ("{question}\n\nThink it through, then end your reply with one line of the form\n"
                 "ANSWER: <one of the listed options, worded exactly as listed, or depends>")


def prompts_hash() -> str:
    """The fingerprint of every prompt text both arms use."""
    text = "\x00".join((PURPOSES_SYSTEM, WORLD_SYSTEM, WORLD_USER, WORLD_RETRY,
                        BASELINE_SYSTEM, BASELINE_USER))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------------------
# Model calls (guarded provider only)
# --------------------------------------------------------------------------------------

class ModelUnavailable(RuntimeError):
    """The model steps cannot run here (no opt-in or no endpoint)."""


def prepare_environment(provider: str = DEFAULT_PROVIDER) -> None:
    """The process that calls the provider: stale Azure selectors removed; opt-in and the
    provider's credential required (set by the caller, never written to a file)."""
    if provider not in CREDENTIAL:
        raise ModelUnavailable(f"unknown provider {provider!r}; one of {sorted(CREDENTIAL)}")
    for stale in ("AZURE_SUBSCRIPTION_ID", "AZURE_TENANT_ID"):
        os.environ.pop(stale, None)
    if os.environ.get("SKILLC_ALLOW_MODEL_CALLS") != "1":
        raise ModelUnavailable("model calls are off; set SKILLC_ALLOW_MODEL_CALLS=1 for an "
                               "agreed run")
    if provider == "copilot":
        native = Path(os.environ.get("LOCALAPPDATA", "")) / "GitHubCopilotCLI" / "copilot.exe"
        if not (native.is_file() or shutil.which("copilot")):
            raise ModelUnavailable("the GitHub Copilot CLI is not installed on this machine")
        if not (os.environ.get("COPILOT_GITHUB_TOKEN") or shutil.which("gh")):
            raise ModelUnavailable("the GitHub CLI (gh) is not installed, and "
                                   "COPILOT_GITHUB_TOKEN is not set")
    elif not os.environ.get(CREDENTIAL[provider]):
        raise ModelUnavailable(f"{CREDENTIAL[provider]} is not set; the caller sets it")


def copilot_token(gh_user: str | None = None) -> str:
    """The subscription token: COPILOT_GITHUB_TOKEN, else the GitHub CLI sign-in. The value
    is passed to the Copilot session only; it is never printed or written to a file."""
    token = os.environ.get("COPILOT_GITHUB_TOKEN", "").strip()
    if token:
        return token
    cmd = ["gh", "auth", "token", *(["--user", gh_user] if gh_user else [])]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ModelUnavailable(f"could not ask the GitHub CLI for a token: {e}") from e
    if proc.returncode or not proc.stdout.strip():
        who = f" for {gh_user}" if gh_user else ""
        raise ModelUnavailable(f"the GitHub CLI has no sign-in{who}; run `gh auth login`")
    return proc.stdout.strip()


class Caller:
    """One model call at a time, each recorded (step, tokens, seconds)."""

    def __init__(self, model: str | None = None, complete=None, timeout: int = 180,
                 provider: str = DEFAULT_PROVIDER, gh_user: str | None = None,
                 artifacts: Path | None = None, session=None):
        # no model named: this script's default for the provider, else the provider's own
        self.model = model or PROVIDER_MODEL.get(provider)
        self.provider, self.timeout = provider, timeout
        self.gh_user, self._token = gh_user, None
        self._session = session             # tests: stands in for copilot_text_session
        self.artifacts = artifacts          # copilot: one new folder per call, kept
        self.receipts: list[str] = []
        self._complete = complete           # tests: (system, user, json_mode) -> (text, usage)
        self.calls: list[dict] = []

    def __call__(self, step: str, system: str, user: str, json_mode: bool) -> str:
        assert_clean(system)
        assert_clean(user)
        started = time.perf_counter()
        if self._complete is not None:
            text, usage = self._complete(system, user, json_mode)
        elif self.provider == "copilot":
            text, usage = self._copilot(system, user)
        else:
            from skillc.frontend.providers import complete, metered
            with metered() as usage_rows:
                text = complete(self.provider, system, user, self.model, self.timeout,
                                json_mode=json_mode)
            usage = {"input_tokens": sum(u.get("input_tokens", 0) + u.get(
                "cache_read_input_tokens", 0) for u in usage_rows),
                "output_tokens": sum(u.get("output_tokens", 0) for u in usage_rows)}
        self.calls.append({"step": step, "seconds": round(time.perf_counter() - started, 2),
                           "input_tokens": int(usage.get("input_tokens", 0)),
                           "output_tokens": int(usage.get("output_tokens", 0))})
        return text

    def _copilot(self, system: str, user: str) -> tuple[str, dict]:
        """One tool-free subscription session through the guarded Copilot transport."""
        session = self._session
        if session is None:
            from skillc.frontend.providers import copilot_text_session as session
        if self._token is None:
            self._token = copilot_token(self.gh_user)
        if self.artifacts is None:
            stamp = time.strftime("%Y%m%d_%H%M%SZ", time.gmtime())
            self.artifacts = ROOT / "runs" / f"{stamp}_question_copilot_{os.getpid()}"
        self.artifacts.mkdir(parents=True, exist_ok=True)
        directory = self.artifacts / f"call-{len(self.receipts) + 1:03d}"
        self.receipts.append(str(directory))
        text, receipt = session(system, user, self.model, self.timeout,
                                directory=directory, token=self._token)
        rows = receipt.get("usage_native") or []
        if any(u.get("isByok") is not False for u in rows):
            raise RuntimeError("the Copilot session did not report subscription inference; "
                               f"artifacts: {directory}")
        return text, {"input_tokens": sum(int(u.get("inputTokens") or 0) for u in rows),
                      "output_tokens": sum(int(u.get("outputTokens") or 0) for u in rows)}

    def totals(self) -> dict:
        return {"calls": len(self.calls),
                "input_tokens": sum(c["input_tokens"] for c in self.calls),
                "output_tokens": sum(c["output_tokens"] for c in self.calls),
                "seconds": round(sum(c["seconds"] for c in self.calls), 2)}


# --------------------------------------------------------------------------------------
# Step 1: purposes
# --------------------------------------------------------------------------------------

def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s or "option"


def parse_purposes(text: str) -> dict:
    """The strict JSON reply of step 1, normalized; ValueError when malformed."""
    m = re.search(r"\{.*\}", text, re.S)
    data = json.loads(m.group(0) if m else text)
    options, seen = [], set()
    for o in data.get("options") or []:
        if isinstance(o, str):
            o = {"id": o, "text": o}
        oid = _slug(str(o.get("id") or o.get("text") or ""))
        while oid in seen:
            oid += "_2"
        seen.add(oid)
        options.append({"id": oid, "text": str(o.get("text") or oid)})
    purposes = [str(p).strip() for p in data.get("purposes") or [] if str(p).strip()][:3]
    if len(options) < 2 or not purposes:
        raise ValueError("the reply needs at least two options and one purpose")
    return {"options": options, "purposes": purposes}


# --------------------------------------------------------------------------------------
# Step 2: the world model
# --------------------------------------------------------------------------------------

def world_model(call: Caller, question: str, options: list[dict], purpose: str) -> dict:
    """The CE document for one purpose: {"ce", "pack", "error", "retried"}."""
    user = WORLD_USER.format(question=question, purpose=purpose,
                             options=", ".join(f"{o['id']} ({o['text']})" for o in options))
    text = call("world", WORLD_SYSTEM, user, False)
    out = {"ce": "", "pack": None, "error": "", "retried": False}
    for attempt in (1, 2):
        ce = extract_ce(text) if "```" in text else text
        out["ce"] = ce.strip()
        try:
            out["pack"] = compile_ce(ce)
            out["error"] = ""
            return out
        except (CEError, PackError, ValueError) as e:
            out["error"] = str(e)
            if attempt == 2:
                return out
            out["retried"] = True
            text = call("world-retry", WORLD_SYSTEM,
                        user + WORLD_RETRY.format(error=e, text=ce.strip()), False)
    return out


# --------------------------------------------------------------------------------------
# Step 3: check each option (no model)
# --------------------------------------------------------------------------------------

def _choice_index(protocol: list) -> int | None:
    return next((i for i, s in enumerate(protocol) if isinstance(s, dict) and "choice" in s),
                None)


def branch_for(label: str, branches: dict, options: list[dict]) -> str | None:
    """The protocol branch that stands for the option id `label`."""
    if label in branches:
        return label
    norm = {_slug(b): b for b in branches}
    if _slug(label) in norm:
        return norm[_slug(label)]
    hits = [b for b in branches if label in _slug(b).split("_") or _slug(b) in label]
    return hits[0] if len(hits) == 1 else None


def option_plans(pack: dict, options: list[dict]) -> dict[str, dict | None]:
    """One single-option pack per option: tools, goal and initial facts kept; the protocol
    replaced by that option's branch (steps around the choice kept)."""
    protocol = pack.get("protocol") or []
    i = _choice_index(protocol)
    if i is None:
        raise ValueError("the protocol has no choice between the options")
    branches = protocol[i]["choice"]["branches"]
    out = {}
    for o in options:
        b = branch_for(o["id"], branches, options)
        out[o["id"]] = None if b is None else {
            **pack, "protocol": [*protocol[:i], *branches[b], *protocol[i + 1:]]}
    return out


def _eval(expr, values: dict):
    if isinstance(expr, bool):
        return None
    if isinstance(expr, (int, float)):
        return expr
    if isinstance(expr, str):
        return values.get(expr)
    if isinstance(expr, dict) and len(expr) == 1:
        (op, args), = expr.items()
        vals = [_eval(a, values) for a in args]
        if any(v is None for v in vals) or len(vals) != 2:
            return None
        a, b = vals
        return {"+": a + b, "-": a - b, "*": a * b}.get(op)
    return None


def _acts(steps: list) -> list[str]:
    out = []
    for s in steps:
        if isinstance(s, dict) and "act" in s:
            out.append(s["act"]["cap"])
    return out


def quantities(pack: dict) -> dict[str, float]:
    """The numeric quantities after the (single-option, linear) plan: the plan's own
    `Initially: X == n` facts and `sets` clauses, stepped through."""
    values = {}
    for c in pack.get("init_constraints") or []:
        cmp = c.get("cmp") if isinstance(c, dict) else None
        if cmp and cmp[1] == "==" and isinstance(cmp[0], str) and isinstance(cmp[2], (int, float)):
            values[cmp[0]] = cmp[2]
    for cap in _acts(pack.get("protocol") or []):
        for var, expr in ((pack["capabilities"].get(cap) or {}).get("assigns") or {}).items():
            values[var] = _eval(expr, values)
    return {k: v for k, v in values.items() if v is not None}


def _unmet(pack: dict, tool: str) -> list[str]:
    facts = set(pack.get("init_true") or [])
    for cap in _acts(pack.get("protocol") or []):
        if cap == tool:
            break
        c = pack["capabilities"].get(cap) or {}
        facts = (facts - set(c.get("del") or [])) | set(c.get("add") or [])
    pre = (pack["capabilities"].get(tool) or {}).get("pre", True)
    return unmet_atoms(pre, facts)


def check_option(plan: dict | None) -> dict:
    if plan is None:
        return {"verdict": "NO_BRANCH", "reason": "no protocol branch for this option",
                "unmet": [], "quantities": {}}
    try:
        v = check(plan)
    except (PackError, ValueError, KeyError) as e:
        return {"verdict": "INVALID", "reason": str(e)[:200], "unmet": [], "quantities": {}}
    out = {"verdict": v.label, "reason": v.reason, "detail": v.detail, "unmet": [],
           "quantities": quantities(plan) if v.achievable else {},
           "witness": [list(w) for w in v.witness]}
    named = re.search(r"capability '([^']+)'", " ".join([*v.frontier, v.detail]))
    if v.reason == "BLOCKED_GUARD" and named:
        out["blocked_tool"] = named.group(1)
        out["unmet"] = _unmet(plan, named.group(1))
    return out


# --------------------------------------------------------------------------------------
# Step 4: the answer (no model)
# --------------------------------------------------------------------------------------

def _best(achievable: list[str], cells: dict) -> str:
    """Among several achievable options: the lower time or cost, else equivalent."""
    for q in ("minutes", "cost", "hours", "time", "price"):
        vals = {o: cells[o]["quantities"].get(q) for o in achievable}
        if all(isinstance(v, (int, float)) for v in vals.values()):
            low = min(vals.values())
            best = [o for o, v in vals.items() if v == low]
            if len(best) == 1:
                return best[0]
            return "equivalent"
    return "equivalent"


def purpose_answer(cells: dict) -> str:
    achievable = [o for o, c in cells.items() if c["verdict"] == "ACHIEVABLE"]
    if len(achievable) == 1:
        return achievable[0]
    if not achievable:
        return "none"
    return _best(achievable, cells)


def decide(table: dict[str, dict]) -> dict:
    """table: purpose -> option -> check result, purposes in order (first = most plausible).

    One answer per purpose: the only achievable option; among several, the lower time or
    cost the question gives, else "equivalent"; "none" when none is. If every purpose gives the
    same answer, that is the answer; otherwise "depends"."""
    per = {p: purpose_answer(cells) for p, cells in table.items()}
    # a purpose under which no option works says nothing about which option to take
    answers = [a for a in per.values() if a != "none"] or list(per.values())
    answer = answers[0] if answers and all(a == answers[0] for a in answers) else "depends"
    return {"answer": answer, "by_purpose": per}


def explain(question: str, options: list[dict], table: dict, decision: dict) -> str:
    text = {o["id"]: o["text"] for o in options}
    lines = []
    for p, cells in table.items():
        parts = []
        for o, c in cells.items():
            if c["verdict"] == "ACHIEVABLE":
                q = ", ".join(f"{v:g} {k}" for k, v in c["quantities"].items())
                parts.append(f"{text.get(o, o)} works" + (f" ({q})" if q else ""))
            elif c.get("unmet"):
                parts.append(f"{text.get(o, o)} cannot work: {c.get('blocked_tool')} needs "
                             f"{', '.join(c['unmet'])}, which that option never brings about")
            else:
                parts.append(f"{text.get(o, o)} cannot work ({c['reason']})")
        lines.append(f"If you want to {p}: " + "; ".join(parts) + ".")
    a = decision["answer"]
    if a == "depends":
        lines.append("So it depends on why you are going: " + "; ".join(
            f"to {p}, {text.get(x, x)}" for p, x in decision["by_purpose"].items()) + ".")
    elif a in ("equivalent", "none"):
        lines.append("Either option works equally well." if a == "equivalent"
                     else "No option achieves the purpose as described.")
    else:
        lines.append(f"Answer: {text.get(a, a)}.")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------
# The front end
# --------------------------------------------------------------------------------------

def check_world(w: dict, options: list[dict]) -> dict:
    """Step 3 for one world model {"pack", "error"}: option id -> check result. Sets
    w["error"] when the document has no choice between the options."""
    cells = {}
    if w.get("pack") is not None:
        try:
            cells = {o: check_option(plan)
                     for o, plan in option_plans(w["pack"], options).items()}
        except ValueError as e:
            w["error"] = str(e)
    return cells or {o["id"]: {"verdict": "INVALID", "reason": w.get("error") or "no document",
                               "unmet": [], "quantities": {}} for o in options}


def check_purpose(call: Caller, question: str, options: list[dict], purpose: str):
    """Steps 2 and 3 for one purpose: (the world without its pack, option id -> result)."""
    w = world_model(call, question, options, purpose)
    w["purpose"] = purpose
    cells = check_world(w, options)
    return {k: v for k, v in w.items() if k != "pack"}, cells


def answer_question(question: str, *, call: Caller | None = None) -> dict:
    """The whole front end. It sees the question text only."""
    call = call or Caller()
    out = {"question": question, "prompts_hash": prompts_hash(), "options": [],
           "purposes": [], "worlds": [], "table": {}, "answer": "error", "by_purpose": {},
           "explanation": "", "error": ""}
    try:
        reply = call("purposes", PURPOSES_SYSTEM, f"Question: {question}", True)
        parsed = parse_purposes(reply)
    except (ValueError, json.JSONDecodeError) as e:
        out["error"] = f"purposes: {e}"
        out["calls"] = call.calls
        return out
    out.update(parsed)
    for purpose in parsed["purposes"]:
        world, cells = check_purpose(call, question, parsed["options"], purpose)
        out["table"][purpose] = cells
        out["worlds"].append(world)
    d = decide(out["table"])
    out.update(answer=d["answer"], by_purpose=d["by_purpose"],
               explanation=explain(question, parsed["options"], out["table"], d))
    out["calls"] = call.calls
    return out


def baseline(question: str, *, call: Caller | None = None) -> dict:
    """The plain model: the question alone; the ANSWER line parsed deterministically."""
    call = call or Caller()
    reply = call("baseline", BASELINE_SYSTEM, BASELINE_USER.format(question=question), False)
    m = list(re.finditer(r"^\s*\**\s*ANSWER\s*\**\s*:\s*\**\s*(.+?)\s*\**\s*$", reply,
                         re.I | re.M))
    return {"question": question, "reply": reply,
            "answer": m[-1].group(1).strip().strip(".").lower() if m else "parse_error",
            "calls": call.calls}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question")
    ap.add_argument("--model", help=f"default: {DEFAULT_MODEL} on Azure, "
                    f"{PROVIDER_MODEL['copilot']} on Copilot, else the provider's")
    ap.add_argument("--provider", default=DEFAULT_PROVIDER, choices=sorted(CREDENTIAL))
    ap.add_argument("--gh-user", help="copilot: the GitHub CLI account with the subscription")
    ap.add_argument("--baseline", action="store_true", help="also run the plain model")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--out", type=Path, help="also write every repeat to this JSON file")
    args = ap.parse_args(argv)
    try:
        prepare_environment(args.provider)
    except ModelUnavailable as e:
        print(f"cannot run the model steps: {e}", file=sys.stderr)
        return 2
    runs = []
    for rep in range(args.repeats):
        call = Caller(args.model, provider=args.provider, gh_user=args.gh_user)
        res = answer_question(args.question, call=call)
        if args.baseline:
            res["baseline"] = baseline(args.question, call=Caller(
                args.model, provider=args.provider, gh_user=args.gh_user))
        res["totals"] = call.totals()
        runs.append(res)
        print(f"--- repeat {rep + 1}: answer {res['answer']} {res['by_purpose']}")
        print(res["explanation"])
        for w in res["worlds"]:
            print(f"\n[{w['purpose']}]{' (retried)' if w['retried'] else ''}"
                  f"{' ERROR ' + w['error'] if w['error'] else ''}\n{w['ce']}")
        if args.baseline:
            print("baseline:", res["baseline"]["answer"])
        print(json.dumps(res["totals"]), file=sys.stderr)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"prompts_hash": prompts_hash(), "runs": runs}, indent=1,
                                       ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
