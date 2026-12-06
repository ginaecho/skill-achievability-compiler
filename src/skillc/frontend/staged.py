"""Staged compaction: the second compaction mode, beside the joint one.

The joint mode (`frontend.llm`, unchanged and still the default) gives the
model the skill text and the request together and gets one pack per pair:

    skill + request --(model)--> CE --> pack --> bind runtime --> checker

The staged mode splits the untrusted step in two, so that the expensive half
is paid once per skill and not once per request:

    skill   --(model, once, cached)--> CE skill pack
    request --(model, small)---------> request piece, in the pack's own names
    skill pack + request piece --(compose, deterministic)--> pack
                               --> bind runtime --> checker

It is the domain / problem split of planning: the skill pack is the domain
(tools with guards and effects, the protocol, every deliverable), the request
piece is the problem (the goal, the facts the request states, the branches it
decides).  The checker, the CE parser and `bind_runtime` are the same code the
joint mode uses; `compose` is the only new deterministic step.

A request piece is a short document (prompt: `prompts.REQUEST_SYSTEM`):

    Request.
    Goal: `site_built` and `report_saved`.      (or: Goal: default.)
    Given: `is_python_project`.                 (or: Given: none.)
    Takes: `python_project`.                    (or: Takes: none.)
    Uses: `build_site`.                         (or: Uses: none.)
    Tool `save_report` (owner `agent`): via `bash`; needs `work_write`; requires `site_built`; adds `report_saved`.
    Not covered: none.                          (or: Not covered: TEXT.)

`Uses` names the pack Tools this request's work needs; the pack's other steps,
unless a used step depends on them, are left out for this request, so a step the skill has for other requests
and this runtime cannot run is not held against it.  A `Tool` line is the
request's own logic block: work it needs that no pack Tool does, with the same
`via` / `needs` / `requires` / `adds` clauses, so that what the request itself
requires of the runtime (a credential, the network, a protected file) reaches
the checker.  Request Tools run after the pack's protocol.

What keeps the split honest:

* Apart from the predicates its own Tools add, the request piece may use only
  names the skill pack declares (`validate_request`).  An invented predicate,
  variable, Tool or branch label is rejected, with one located retry.
* A `Given` fact may not be a predicate some Tool adds, and never an
  environment grant: a request cannot hand itself a deliverable or a resource.
* A request Tool may not replace a pack Tool, and is bound to the runtime by
  the same `bind_runtime` as every pack Tool.
* When the request asks for something the pack has no name for (`Not
  covered`, or a piece that stays invalid), nobody can tell whether the skill
  lacks it or the skill compaction dropped it.  That is never turned into
  IMPOSSIBLE: `on_uncovered="fallback"` (the default) decides that request
  with the joint mode, `"abstain"` returns UNKNOWN / REQUEST_NOT_COVERED.

`decide_request(skill, request, runtime, mode=...)` is the one entry point for
both modes.  Like every model front-end here, nothing is called implicitly:
the caller opts in, and all calls go through `frontend.providers`.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..checker import Verdict, check
from ..formula import atoms, numeric_vars
from ..pack import PackError, assumed_atoms, iter_steps, validate_pack
from . import providers
from .ce import CEError, ParseResult, parse_ce_detailed
from .prompts import (REQUEST_RETRY_PROMPT, ce_runtime_messages, ce_skill_messages,
                      request_messages)
from .providers import metered
from .runtime import bind_runtime

MODES = ("joint", "staged")
ON_UNCOVERED = ("fallback", "abstain")
MODE_ENV = "SKILLC_COMPACTION"
CACHE_SCHEMA = "skillc.skill_pack/1"
NOT_COVERED = "REQUEST_NOT_COVERED"


def resolve_mode(mode: str | None = None) -> str:
    """The compaction mode: the argument, else SKILLC_COMPACTION, else "joint"
    (the original compaction stays the default)."""
    chosen = mode or os.environ.get(MODE_ENV) or "joint"
    if chosen not in MODES:
        raise ValueError(f"unknown compaction mode {chosen!r}: use one of {', '.join(MODES)}")
    return chosen


def join_text(skill: str, request: str | None) -> str:
    """The text the joint mode compacts for a skill and a request: the same
    layout the benchmark harness gives the model."""
    if not request:
        return skill
    return "Original public skill text:\n" + skill + "\n\nConcrete task request:\n" + request


# --------------------------------------------------------------------------
# The request piece
# --------------------------------------------------------------------------

class RequestError(ValueError):
    """A request document that does not parse or uses names the skill pack
    does not declare."""


@dataclass
class RequestPiece:
    goal: Any = None                                  # None: the pack's own Goal
    given: list[str] = field(default_factory=list)    # facts the request states
    takes: list[str] = field(default_factory=list)    # branch labels it decides
    uncovered: str = ""                               # what the pack has no name for
    uses: list[str] | None = None                     # pack Tools it needs (None: not said)
    tools: dict = field(default_factory=dict)         # its own Tools: name -> capability
    bindings: dict = field(default_factory=dict)      # their via / needs

    def to_dict(self) -> dict:
        return asdict(self)


DEFAULT_PIECE = RequestPiece()

_REQUEST_FENCE = re.compile(r"```[ \t]*request[ \t]*\n(.*?)\n?[ \t]*```", re.S | re.I)
_ANY_FENCE = re.compile(r"```[ \t]*[A-Za-z0-9_-]*[ \t]*\n(.*?)\n?[ \t]*```", re.S)
_STATEMENT = re.compile(r"^(Goal|Given|Takes|Uses|Not covered)\s*:\s*(.*)$", re.I)
_KEYS = {"goal": "Goal", "given": "Given", "takes": "Takes", "uses": "Uses",
         "not covered": "Not covered"}
_TOOL = re.compile(r"^Tool\s+`")


def extract_request(reply: str) -> str:
    """The request document in a model reply: the block tagged ``request``,
    else the first fenced block, else the reply itself."""
    m = _REQUEST_FENCE.search(reply) or _ANY_FENCE.search(reply)
    return (m.group(1) if m else reply).strip("\n") + "\n"


def _formula(body: str, line: int) -> Any:
    """`body` ("F.") through the CE formula parser, so a request's formula
    means exactly what the same text means in a pack."""
    try:
        return parse_ce_detailed(f"Skill `request`.\nGoal: {body}\nProtocol: none.\n").pack["goal"]
    except CEError as e:
        raise RequestError(f"line {line}: 'Goal:' is not a formula ({e.message}); "
                           "names go in backticks and the line ends with a period") from e


def _names(body: str, line: int, what: str) -> list[str]:
    try:
        return parse_ce_detailed(
            f"Skill `request`.\nInitially true: {body}\nGoal: true.\nProtocol: none.\n"
        ).pack["init_true"]
    except CEError as e:
        raise RequestError(f"line {line}: '{what}:' takes names in backticks separated by "
                           f"commas and ending with a period, or 'none.' ({e.message})") from e


def _tool(line: str, no: int) -> tuple[str, dict, dict]:
    """One 'Tool `X` ...' line through the CE parser: (name, capability, binding)."""
    try:
        parsed = parse_ce_detailed(f"Skill `request`.\n{line}\nGoal: true.\nProtocol: none.\n")
    except CEError as e:
        raise RequestError(f"line {no}: not a Tool statement ({e.message}); write it as "
                           "the pack writes its Tools") from e
    (name, cap), = parsed.pack["capabilities"].items()
    binding = {k: v for k, v in parsed.bindings.get(name, {}).items() if k != "line"}
    return name, cap, binding


def parse_request(text: str) -> RequestPiece:
    """Parse a request document.  Syntax only: `validate_request` checks the
    names against a skill pack."""
    seen: dict[str, int] = {}
    piece = RequestPiece()
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.rstrip(".").lower() == "request":
            continue
        if _TOOL.match(line):
            name, cap, binding = _tool(line, no)
            if name in piece.tools:
                raise RequestError(f"line {no}: duplicate Tool `{name}`")
            piece.tools[name], piece.bindings[name] = cap, binding
            continue
        m = _STATEMENT.match(line)
        if not m:
            raise RequestError(f"line {no}: expected 'Goal:', 'Given:', 'Takes:', 'Uses:', "
                               f"'Tool' or 'Not covered:', found {line[:60]!r}")
        key, body = _KEYS[m.group(1).lower()], m.group(2).strip()
        if key in seen:
            raise RequestError(f"line {no}: duplicate '{key}:' (first on line {seen[key]})")
        seen[key] = no
        if key == "Goal":
            piece.goal = (None if body.rstrip(".").strip().lower() == "default"
                          else _formula(body, no))
        elif key == "Given":
            piece.given = _names(body, no, key)
        elif key == "Takes":
            piece.takes = _names(body, no, key)
        elif key == "Uses":
            piece.uses = _names(body, no, key)
        else:
            said = body.rstrip(".").strip()
            piece.uncovered = "" if said.lower() == "none" else said
    if "Goal" not in seen:
        raise RequestError("missing 'Goal:' statement (write 'Goal: default.' when the "
                           "request asks for nothing more specific than the pack's Goal)")
    return piece


# --------------------------------------------------------------------------
# What a skill pack offers a request, and the composition
# --------------------------------------------------------------------------

def _choices(steps: list):
    for s in iter_steps(steps):
        if "choice" in s:
            yield s["choice"]


def vocabulary(pack: dict) -> dict[str, set]:
    """The names a request piece may use: every predicate and numeric variable
    the skill pack mentions, the predicates its Tools add, and its branch labels."""
    caps = (pack.get("capabilities") or {}).values()
    formulas = [pack.get("goal"), *(pack.get("init_constraints") or [])]
    added: set = set()
    predicates = set(pack.get("init_true") or []) | assumed_atoms(pack.get("protocol") or [])
    variables: set = set()
    for c in caps:
        added |= set(c.get("add") or [])
        predicates |= set(c.get("del") or [])
        variables |= set(c.get("assigns") or {}) | set(c.get("nondet") or {})
        formulas += [c.get("pre", True), *(c.get("nondet") or {}).values()]
    for f in formulas:
        predicates |= atoms(f)
        variables |= numeric_vars(f)
    labels = {lbl for c in _choices(pack.get("protocol") or []) for lbl in c["branches"]}
    return {"predicates": predicates | added, "added": added, "variables": variables,
            "labels": labels}


def _listed(names: set) -> str:
    return ", ".join(f"`{n}`" for n in sorted(names)) or "none"


def validate_request(piece: RequestPiece, pack: dict) -> None:
    """Reject a piece that uses a name the skill pack does not declare, or that
    states as given something a request cannot give."""
    v = vocabulary(pack)
    errors = []
    own = {p for cap in piece.tools.values() for p in cap.get("add") or []}
    known = v["predicates"] | own | set(piece.given)
    roles = set(pack.get("roles") or [])
    for name, cap in piece.tools.items():
        if name in (pack.get("capabilities") or {}):
            errors.append(f"Tool `{name}` is already a Tool of the pack: name it under "
                          "'Uses' instead of declaring it again")
        if not (piece.bindings.get(name) or {}).get("via"):
            errors.append(f"Tool `{name}` has no 'via' clause: say which RUNTIME tool "
                          "performs it")
        if cap.get("owner") not in (None, "?") and roles and cap["owner"] not in roles:
            errors.append(f"Tool `{name}` is owned by `{cap['owner']}`, which is no Role "
                          f"of the pack (its roles: {_listed(roles)})")
        if not cap.get("add"):
            errors.append(f"Tool `{name}` adds nothing: give it the predicate it "
                          "establishes and use that predicate in the Goal")
        unknown = atoms(cap.get("pre", True)) - known
        if unknown:
            errors.append(f"Tool `{name}` requires {_listed(unknown)}, which neither the "
                          "pack nor a Tool of this request declares")
    if piece.uses is not None:
        unknown = set(piece.uses) - set(pack.get("capabilities") or {})
        if unknown:
            errors.append(f"'Uses' names {_listed(unknown)}, which is no Tool of the pack "
                          f"(its Tools: {_listed(set(pack.get('capabilities') or {}))})")
    if piece.goal is not None:
        unknown = atoms(piece.goal) - known
        if unknown:
            errors.append(f"the Goal uses {_listed(unknown)}, which the pack does not "
                          f"declare (its predicates: {_listed(v['predicates'])})")
        unknown = numeric_vars(piece.goal) - v["variables"]
        if unknown:
            errors.append(f"the Goal uses the variable(s) {_listed(unknown)}, which the "
                          f"pack does not declare (its variables: {_listed(v['variables'])})")
    for name in piece.given:
        if ":" in name:
            errors.append(f"`{name}` cannot be given: what the environment grants is not "
                          "for a request to state")
        elif name in v["added"] or name in own:
            errors.append(f"`{name}` cannot be given: a Tool adds it, so it "
                          "is produced, not stated")
        elif name not in v["predicates"]:
            errors.append(f"the given fact `{name}` is not a predicate of the pack")
    unknown = set(piece.takes) - v["labels"]
    if unknown:
        errors.append(f"'Takes' names {_listed(unknown)}, which is no branch label of the "
                      f"pack (its labels: {_listed(v['labels'])})")
    if errors:
        raise RequestError("; ".join(errors))


def _without_goal_markers(steps: list) -> list:
    out = []
    for s in steps:
        (kind, body), = s.items()
        if kind == "goal":
            continue
        if kind in ("choice", "select", "branch"):
            body = {**body, "branches": {lbl: _without_goal_markers(br)
                                         for lbl, br in body["branches"].items()}}
        elif kind == "rec":
            body = {**body, "body": _without_goal_markers(body["body"])}
        out.append({kind: body})
    return out


def _restrict(steps: list, takes: set) -> list:
    """Every choice that has a taken label keeps only its taken branches."""
    out = []
    for s in steps:
        (kind, body), = s.items()
        if kind in ("choice", "select", "branch"):
            keep = [lbl for lbl in body["branches"] if lbl in takes] or list(body["branches"])
            body = {**body, "branches": {lbl: _restrict(body["branches"][lbl], takes)
                                         for lbl in keep}}
            if "assumes" in body:
                assumes = {lbl: p for lbl, p in body["assumes"].items() if lbl in keep}
                body = {k: v for k, v in body.items() if k != "assumes"}
                if assumes:
                    body["assumes"] = assumes
        elif kind == "rec":
            body = {**body, "body": _restrict(body["body"], takes)}
        out.append({kind: body})
    return out


def _needed(pack: dict, piece: RequestPiece) -> set:
    """The pack Tools a request depends on: those it uses, then, to a fixpoint,
    every Tool that adds a condition which the goal, a kept Tool or a request
    Tool requires and which does not hold at the start."""
    caps = pack["capabilities"]
    holds = set(pack.get("init_true", [])) | set(piece.given)
    keep = set(piece.uses or ())
    wanted = set(atoms(pack["goal"] if piece.goal is None else piece.goal))
    for cap in piece.tools.values():
        wanted |= set(atoms(cap.get("pre", True)))
    while True:
        for name in keep:
            wanted |= set(atoms(caps[name].get("pre", True)))
        more = {name for name, cap in caps.items()
                if name not in keep and (set(cap.get("add", [])) & (wanted - holds))}
        if not more:
            return keep
        keep |= more


def _only(steps: list, keep: set) -> list:
    """The protocol without the acts of Tools outside `keep`."""
    out = []
    for s in steps:
        (kind, body), = s.items()
        if kind == "act" and body["cap"] not in keep:
            continue
        if kind in ("choice", "select", "branch"):
            body = {**body, "branches": {lbl: _only(br, keep)
                                         for lbl, br in body["branches"].items()}}
        elif kind == "rec":
            body = {**body, "body": _only(body["body"], keep)}
            if not any(k in step for step in iter_steps(body["body"])
                       for k in ("act", "msg", "spawn")):
                continue                      # a loop with nothing left to repeat
        out.append({kind: body})
    return out


def compose_bindings(bindings: dict, piece: RequestPiece) -> dict:
    """The runtime bindings of a composed pack: the skill pack's, then the
    request Tools' own."""
    return {**bindings, **piece.bindings}


def compose(pack: dict, piece: RequestPiece) -> dict:
    """The pack for one request: the skill pack with the request's goal, the
    facts it states added to the initial state, each choice it decides
    restricted to the branches it takes, the steps it neither uses nor depends
    on left out, and its own Tools appended to the protocol.  Deterministic; the
    result passes the same schema gate as every pack.  The pack's own Tools,
    guards and effects are untouched."""
    validate_request(piece, pack)
    out = deepcopy(pack)
    if piece.goal is not None and piece.goal != out["goal"]:
        out["goal"] = deepcopy(piece.goal)
        # a goal marker must equal the pack's goal: with another goal it says nothing
        out["protocol"] = _without_goal_markers(out["protocol"])
        if out.get("skills"):
            out["skills"] = {r: _without_goal_markers(s) for r, s in out["skills"].items()}
    out["init_true"] = [*out.get("init_true", []),
                        *(g for g in piece.given if g not in out.get("init_true", []))]
    if piece.takes:
        takes = set(piece.takes)
        out["protocol"] = _restrict(out["protocol"], takes)
        if out.get("skills"):
            out["skills"] = {r: _restrict(s, takes) for r, s in out["skills"].items()}
    if piece.uses is not None and not out.get("skills"):
        # declared role behaviours fix the shape of the protocol: left as they are
        sliced = {**out, "protocol": _only(out["protocol"], _needed(out, piece))}
        try:
            validate_pack(sliced)
        except PackError:      # what is left is no valid protocol: keep every step
            pass
        else:
            out = sliced
    first = (out.get("roles") or ["agent"])[0]
    for name, cap in piece.tools.items():
        owner = cap.get("owner") if cap.get("owner") not in (None, "?") else first
        out["capabilities"][name] = {**deepcopy(cap), "owner": owner}
        out["protocol"] = [*out["protocol"], {"act": {"cap": name, "by": owner}}]
        if owner not in out.get("roles", []):
            out["roles"] = [*out.get("roles", []), owner]
    validate_pack(out)
    return out


# --------------------------------------------------------------------------
# Step 1: the skill pack, compacted once and cached
# --------------------------------------------------------------------------

def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def skill_pack_key(system: str, user: str, provider: str, model: str | None) -> str:
    """The cache key of a skill pack: everything the model was given (the
    prompt carries the prompt version and the runtime; the user text carries
    the skill) and which model was asked."""
    return _sha("\0".join((CACHE_SCHEMA, system, user, provider, model or "")))


def _load_cached(path: Path) -> ParseResult | None:
    """The parsed skill pack stored at `path`, or None when there is no usable
    entry.  The stored CE is parsed again: nothing is trusted from the file but
    its text."""
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
        if entry.get("schema") != CACHE_SCHEMA:
            return None
        return parse_ce_detailed(entry["ce_text"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def compact_skill(skill: str, runtime, *, model: str | None = None,
                  provider: str | None = None, version: str | None = None,
                  retries: int = 2, timeout: int = 600, repair: bool = True,
                  cache_dir: str | Path | None = None) -> dict:
    """Step 1: compact one skill or agent document, without any request.

    With `cache_dir` the CE document is stored under its `skill_pack_key` and
    a later call with the same skill, runtime, prompt and model reads it back
    without calling the model.  Returns {"ce_text", "parsed", "cached", "key",
    "rounds"}; raises CEError when no round produced a valid document."""
    from .llm import DEFAULT_CE_VERSION, _as_runtime, compact_ce_rounds
    rt = _as_runtime(runtime)
    selected = providers.resolve_provider(provider)
    system, user = ce_skill_messages(skill, rt, version=version or DEFAULT_CE_VERSION)
    key = skill_pack_key(system, user, selected, model)
    path = Path(cache_dir) / f"{key}.json" if cache_dir else None
    if path is not None and path.is_file():
        parsed = _load_cached(path)
        if parsed is not None:
            entry = json.loads(path.read_text(encoding="utf-8"))
            return {"ce_text": entry["ce_text"], "parsed": parsed, "cached": True,
                    "key": key, "rounds": []}
    res = compact_ce_rounds(system, user, rt, model=model, provider=selected,
                            timeout=timeout, retries=retries, repair=repair)
    if not res["ok"]:
        raise CEError(f"skill compaction produced no valid CE document: {res['error']}")
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "schema": CACHE_SCHEMA, "key": key, "skill_sha256": _sha(skill),
            "runtime": rt.name, "provider": selected, "model": model or "",
            "prompt_version": version or DEFAULT_CE_VERSION, "ce_text": res["ce_text"],
        }, indent=2) + "\n", encoding="utf-8")
    return {"ce_text": res["ce_text"], "parsed": res["parsed"], "cached": False,
            "key": key, "rounds": res["rounds"]}


# --------------------------------------------------------------------------
# Step 2: the request, read against the skill pack
# --------------------------------------------------------------------------

def read_request(ce_text: str, pack: dict, request: str, *, runtime=None,
                 model: str | None = None, provider: str | None = None,
                 retries: int = 1, timeout: int = 600,
                 version: str | None = None) -> dict:
    """Step 2: one request stated in the names of the skill pack `pack`
    (whose CE document is `ce_text`).

    A reply that does not parse or uses a name the pack does not declare gets
    a retry with the error, at most `retries` times.  Returns {"ok", "piece",
    "error", "rounds"}; "ok" False means no round produced a valid piece."""
    selected = providers.resolve_provider(provider)
    system, user = request_messages(ce_text, request, runtime, version=version)
    out: dict = {"ok": False, "piece": None, "error": None, "rounds": []}
    prompt = user
    for _ in range(retries + 1):
        with metered() as usage:
            reply = providers.complete(selected, system, prompt, model, timeout,
                                       json_mode=False)
        text = extract_request(reply)
        try:
            piece = parse_request(text)
            validate_request(piece, pack)
        except RequestError as e:
            error = str(e)
        else:
            error = None
        out["rounds"].append({"round": len(out["rounds"]) + 1, "user": prompt, "reply": reply,
                              "usage": list(usage), "ok": error is None, "error": error})
        if error is None:
            out.update(ok=True, piece=piece, error=None)
            return out
        out["error"] = error
        prompt = user + REQUEST_RETRY_PROMPT.format(error=error, text=text.strip())
    return out


# --------------------------------------------------------------------------
# Deciding a skill and a request, in either mode
# --------------------------------------------------------------------------

def _usage(rounds: list) -> list:
    return [u for r in rounds for u in r.get("usage", [])]


def token_totals(usage: list) -> dict:
    """Input and output tokens over a list of provider usage blocks (input
    includes the tokens read from or written to a provider cache)."""
    def total(*keys):
        return sum(int(u.get(k) or 0) for u in usage for k in keys)
    return {"calls": len(usage),
            "input_tokens": total("input_tokens", "cache_read_input_tokens",
                                  "cache_creation_input_tokens"),
            "output_tokens": total("output_tokens")}


def _joint(skill: str, request: str | None, rt, *, model, provider, version, retries,
           timeout) -> dict:
    from .llm import compact_ce_rounds
    system, user = ce_runtime_messages(join_text(skill, request), rt, version=version)
    res = compact_ce_rounds(system, user, rt, model=model, provider=provider,
                            timeout=timeout, retries=retries)
    if not res["ok"]:
        raise CEError(f"compaction produced no valid CE document: {res['error']}")
    return res


def decide_request(skill: str, request: str | None, runtime, *, mode: str | None = None,
                   model: str | None = None, provider: str | None = None,
                   version: str | None = None, retries: int = 2, timeout: int = 600,
                   cache_dir: str | Path | None = None,
                   on_uncovered: str = "fallback", repair: bool = True) -> dict:
    """Decide whether `request` is achievable with `skill` in `runtime`.

    mode "joint" (the default; see `resolve_mode`) is the original compaction:
    one model call over the skill and the request together.  mode "staged"
    compacts the skill alone (cached with `cache_dir`), reads the request
    against that pack and composes the two.  `request=None` decides the skill
    on its own goal; in staged mode that makes no request call, so it is also
    how a skill pack is prepared ahead of its requests.

    Returns {"mode", "status", "verdict", "pack", "bound", "skill", "request",
    "piece", "uncovered", "joint", "usage", "tokens"}.  status is "joint",
    "composed", "fallback" (staged, the request was not covered and the joint
    mode decided) or "abstained" (staged, not covered, `on_uncovered="abstain"`:
    UNKNOWN with reason REQUEST_NOT_COVERED)."""
    from .llm import DEFAULT_CE_VERSION, _as_runtime
    mode = resolve_mode(mode)
    if on_uncovered not in ON_UNCOVERED:
        raise ValueError(f"unknown on_uncovered {on_uncovered!r}: use one of "
                         f"{', '.join(ON_UNCOVERED)}")
    rt = _as_runtime(runtime)
    version = version or DEFAULT_CE_VERSION
    common = {"model": model, "provider": provider, "retries": retries, "timeout": timeout}
    out: dict = {"mode": mode, "status": mode, "verdict": None, "pack": None, "bound": None,
                 "skill": None, "request": None, "piece": None, "uncovered": "",
                 "joint": None, "usage": []}

    def joint() -> None:
        res = _joint(skill, request, rt, version=version, **common)
        out.update(joint=res, bound=res["bound"], pack=res["bound"].pack,
                   verdict=res["verdict"])
        out["usage"] += _usage(res["rounds"])

    if mode == "joint":
        joint()
    else:
        sk = compact_skill(skill, rt, version=version, repair=repair, cache_dir=cache_dir,
                           **common)
        out["skill"] = sk
        out["usage"] += _usage(sk["rounds"])
        base = sk["parsed"].pack
        piece = DEFAULT_PIECE
        if request and request.strip():
            rq = read_request(sk["ce_text"], base, request, runtime=rt, model=model,
                              provider=provider, timeout=timeout, version=version)
            out["request"] = rq
            out["usage"] += _usage(rq["rounds"])
            if rq["ok"]:
                piece = rq["piece"]
                out["uncovered"] = piece.uncovered
            else:
                out["uncovered"] = ("the request could not be stated in the skill pack's "
                                    f"names: {rq['error']}")
        out["piece"] = piece
        if out["uncovered"] and on_uncovered == "fallback":
            out["status"] = "fallback"
            joint()
        elif out["uncovered"]:
            out.update(status="abstained", pack=base, verdict=Verdict(
                False, NOT_COVERED,
                f"the request asks for something the skill pack has no name for "
                f"({out['uncovered']}); the checker did not run, so this is neither a "
                "refutation nor an ACHIEVABLE verdict",
                unknown=True, protocol="NOT_CHECKED"))
        else:
            # A skill pack holds every optional branch, also those this runtime
            # cannot run; binding prunes the agent's own branches that only a
            # withdrawn or blocked Tool could run, when a runnable one remains.
            bound = bind_runtime(compose(base, piece),
                                 compose_bindings(sk["parsed"].bindings, piece), rt)
            out.update(status="composed", bound=bound, pack=bound.pack,
                       verdict=check(bound.pack))
    out["tokens"] = token_totals(out["usage"])
    return out
