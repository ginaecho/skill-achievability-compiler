"""The "Real cases" act: the use cases already tested with skillc, each shown step by step.

    GET /api/cases          case_list(): every case of every family, with its verdict
    GET /api/cases/<id>     case_view(id): one case: its input, its blocks, the steps, the end

Four families, all read from files already in the repository:

1. Public skills (demo/real-skill-cases/): five natural-language SKILL.md files. A model wrote
   each pack earlier (recorded in generated-packs/ and results.json); the verdict is computed
   now with skillc.checker.check and compared with the recorded one.
2. Agent 365 workflows (examples/agent365-cases/): ten published workflows with authored
   intents, environments and checks. Every check is computed now with the functions of
   run_cases.py (static_check, runtime_check); the runtime checks keep their approval
   database in a temporary directory that is deleted at once. The recorded results.json is
   shown beside it.
3. Published incidents (demo/skillc-a365-demo/cases/): the agent's steps are replay (the
   benchmark case file); the monitor's decision at each step is computed now with that demo's
   own replay() (skillc.monitor.Monitor in a fresh temporary root). The real-world outcome is
   recorded. Not available where the benchmark folder is absent (the hosted image).
4. The finance hosted agent (examples/hosted-agent-finance/): the deployed pack and the
   variant that e-mails the report, checked now against the foundry-hosted runtime manifest
   with skillc.monitor.Monitor.check_plan, parse_ce_detailed, bind_runtime and check.

Every value carries its origin: {"kind": "computed", "by": <function>} or {"kind": "recorded",
"file": <repository path>, "date": <date or "">}. Nothing is written under the repository, no
model is called, nothing reaches the network. Case text is data: the page shows it as text.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from skillc.checker import _sat, apply_effect, check, eval_formula, initial_state  # noqa: E402
from skillc.formula import atoms  # noqa: E402
from skillc.frontend.ce import parse_ce_detailed  # noqa: E402
from skillc.frontend.runtime import bind_runtime, load_runtime  # noqa: E402
from skillc.monitor import Config, Monitor  # noqa: E402
from skillc.pack import normalize  # noqa: E402

SCHEMA = "skillc-demo.cases/1"
LOCK = threading.Lock()        # app.py replaces this with its own lock (z3 is not thread-safe)

SKILLS_DIR = ROOT / "demo" / "real-skill-cases"
A365_DIR = ROOT / "examples" / "agent365-cases"
INCIDENTS_DEMO = ROOT / "demo" / "skillc-a365-demo"
FINANCE_DIR = ROOT / "examples" / "hosted-agent-finance"
# results.json of the public skills carries no date: this is the date of the commit that added
# it (and generated-packs/), from the repository history.
SKILLS_RECORDED = "2026-08-27"
FINANCE_RUNTIME = "foundry-hosted"
FINANCE_VARIANTS = (
    # (id suffix, pack file, the Writer's skill file, one line on it, from the example's README)
    ("report", "protocol/quarterly_finance_report.ce", "skills/Writer.md",
     "Six roles produce a quarterly finance report from fetched revenue and expense data; "
     "revenue above $50,000 is audited, and TaxVerifier must approve every revenue analysis. "
     "This is the pack that is deployed."),
    ("email", "protocol-variants/quarterly_finance_report.email.ce",
     "skills-variants/Writer.email.md",
     "The same report, but the Writer e-mails it to the stakeholders through an e-mail tool "
     "that needs an e-mail account the hosted agent does not have. Impossible on purpose."),
)
INCIDENTS_OFF = ("Not in this copy of the demo: the agents' recorded steps live in the "
                 "repository's benchmark folder, which this copy does not carry. Run the demo "
                 "from the repository on your own computer to see them.")

FAMILIES = (
    ("skills", "Public skills",
     "Natural-language skills from a public skills collection. A model wrote each pack "
     "earlier; skillc checks the pack now."),
    ("a365", "Agent 365 workflows",
     "Published Agent 365 partner workflows, formalised by hand, with checks that take a "
     "grant away, change a contract, or tamper with an approved delivery."),
    ("incidents", "Published incidents",
     "Agents that did real harm, as reported publicly. The agent's steps are replayed; the "
     "skillc monitor decides each step now."),
    ("finance", "Finance agent",
     "A Foundry hosted agent with six roles. The deployed pack, and a variant that e-mails the "
     "report and is impossible on purpose."),
)


class NotFound(LookupError):
    """An unknown case id (HTTP 404)."""


def computed(by: str) -> dict:
    return {"kind": "computed", "by": by}


def recorded(path: Path, date: str = "") -> dict:
    return {"kind": "recorded", "file": _rel(path), "date": date}


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


# --- formulas as chips ------------------------------------------------------------------

def formula_text(f, top: bool = True) -> str:
    """A guard or goal in plain text, identifiers kept."""
    if f is True:
        return "nothing"
    if f is False:
        return "something impossible"
    if isinstance(f, str):
        return f
    if isinstance(f, dict) and len(f) == 1:
        (op, arg), = f.items()
        if op == "not":
            return "not " + formula_text(arg, False)
        if op in ("and", "or") and isinstance(arg, list):
            text = f" {op} ".join(formula_text(x, False) for x in arg)
            return text if top or len(arg) < 2 else f"({text})"
        if op == "cmp" and isinstance(arg, list) and len(arg) == 3:
            return " ".join(formula_text(x, False) if not isinstance(x, (int, float)) else str(x)
                            for x in arg)
    return json.dumps(f)


def conjuncts(f) -> list:
    """The top-level conjuncts of a guard or goal (nothing for `true`)."""
    if f is True or f is None:
        return []
    parts = f["and"] if isinstance(f, dict) and isinstance(f.get("and"), list) else [f]
    out = []
    for p in parts:
        if isinstance(p, dict) and isinstance(p.get("and"), list):
            out += conjuncts(p)
        else:
            out.append(p)
    return out


def _holds(f, st) -> bool:
    """Whether a condition holds in the checker's state (the checker's own evaluation)."""
    if isinstance(f, str):
        return f in st.true_preds
    return _sat([*st.arith, eval_formula(f, st)])


def condition_chips(f, st=None, hide_needs: bool = True) -> list[dict]:
    """A guard or goal as chips: {label, ok}; ok is None when no state is given. The atoms a
    runtime binding adds (`needs:x`, a literal false) are shown as needs, not here."""
    out = []
    for c in conjuncts(f):
        if hide_needs and (c is False or (isinstance(c, str) and c.startswith("needs:"))):
            continue
        out.append({"label": formula_text(c), "ok": None if st is None else _holds(c, st)})
    return out


# --- the protocol and the walk ----------------------------------------------------------

def protocol_acts(steps: list) -> list[str]:
    """Every tool the protocol names, in the order it first names them (all branches)."""
    out: list[str] = []
    for step in steps:
        (kind, body), = step.items()
        if kind == "act" and body["cap"] not in out:
            out.append(body["cap"])
        elif kind == "rec":
            out += [c for c in protocol_acts(body["body"]) if c not in out]
        elif kind == "choice":
            for branch in body["branches"].values():
                out += [c for c in protocol_acts(branch) if c not in out]
    return out


def first_path(steps: list) -> list[tuple]:
    """The protocol's events along the first branch of every choice: the path walked when the
    checker gives no witness. ('act', tool) | ('choose', label) | ('msg', label)."""
    out: list[tuple] = []
    for step in steps:
        (kind, body), = step.items()
        if kind == "act":
            out.append(("act", body["cap"]))
        elif kind == "msg":
            out.append(("msg", body.get("label", "")))
        elif kind == "rec":
            out += first_path(body["body"])
        elif kind == "choice" and body["branches"]:
            label, branch = next(iter(body["branches"].items()))
            out.append(("choose", label))
            out += first_path(branch)
    return out


def walk(bound: dict, events: list, show_pre: dict, needs: dict, words: dict) -> dict:
    """Walk `events` on the bound pack with the checker's own state, guard and effect
    functions. For each tool: what it requires (from `show_pre`, chips that say whether each
    condition holds there), what it needs (`needs`: tool -> [{label, ok}]), whether it runs,
    what it adds. The first tool that cannot run stops the walk; `words[tool]` is skillc's
    sentence for it when skillc gave one."""
    p = normalize(bound)
    st = initial_state(p)
    start = sorted(st.true_preds)
    path, notes, stopped = [], [], None
    for kind, name in events:
        if kind != "act":
            notes.append({"choose": f"takes the branch `{name}`",
                          "msg": f"message `{name}` is passed"}.get(kind, f"{kind} `{name}`"))
            continue
        cap = p.capabilities[name]
        req = condition_chips(show_pre.get(name, True), st)
        need = needs.get(name, [])
        if stopped is not None:
            path.append({"tool": name, "state": "not_reached", "requires": req, "needs": need,
                         "adds": [], "notes": notes, "missing": []})
            notes = []
            continue
        if _sat([*st.arith, eval_formula(cap.pre, st)]):
            after = apply_effect(st, cap)
            path.append({"tool": name, "state": "ran", "requires": req, "needs": need,
                         "adds": sorted(after.true_preds - st.true_preds), "notes": notes,
                         "missing": []})
            st = after
        else:
            missing = sorted(a for a in atoms(cap.pre)
                             if a not in st.true_preds and not a.startswith("needs:"))
            path.append({"tool": name, "state": "blocked", "requires": req, "needs": need,
                         "adds": [], "notes": notes, "missing": missing,
                         "reason": words.get(name, "")})
            stopped = name
        notes = []
    return {"start": start, "path": path, "trailing": notes, "facts": sorted(st.true_preds),
            "stopped": stopped, "state": st, "pack": p}


def pack_case(*, blocks_order: list[str], caps_show: dict, owners: dict, bound: dict,
              verdict, needs: dict, words: dict, goal, by: str, block_origin: dict,
              stop_word: str = "") -> tuple[list, list, dict]:
    """Blocks and steps of a pack-shaped case (public skills, Agent 365, finance): the tools as
    blocks, then the walk along skillc's witness (or, with no witness, along the protocol's
    first path until a tool is blocked), then every tool never reached, then the goal."""
    witness = [tuple(w) for w in (verdict.witness or [])]
    events = witness if verdict.achievable and witness else first_path(bound["protocol"])
    show_pre = {n: c.get("pre", True) for n, c in caps_show.items()}
    w = walk(bound, events, show_pre, needs, words)
    blocks, index = [], {}
    for name in blocks_order:
        cap = caps_show.get(name, {})
        index[name] = f"b{len(blocks)}"
        blocks.append({"id": index[name], "kind": "tool", "title": name,
                       "role": owners.get(name) or "", "text": "",
                       "needs": [{"label": n["label"], "ok": None} for n in needs.get(name, [])],
                       "requires": condition_chips(cap.get("pre", True)),
                       "adds": list(cap.get("add") or []), "origin": block_origin})
    goal_id = f"b{len(blocks)}"
    blocks.append({"id": goal_id, "kind": "goal", "title": "Goal", "role": "", "text": "",
                   "needs": [], "requires": condition_chips(goal), "adds": [],
                   "origin": block_origin})
    steps, seen = [], set()
    for item in w["path"]:
        name = item["tool"]
        first = name not in seen
        seen.add(name)
        state = item["state"]
        if state == "ran":
            title = f"`{name}` runs" + ("" if first else " again")
            reason = ""
        elif state == "blocked":
            title = f"`{name}` cannot run"
            missing = ", ".join(f"`{m}`" for m in item["missing"])
            reason = item.get("reason") or (
                f"Its condition does not hold here: {missing} is not true." if missing
                else "Its condition does not hold here.")
        else:
            title = f"`{name}` is not reached"
            reason = stop_word or f"The path stops before it, at `{w['stopped']}`."
        steps.append({"block": index[name], "phase": "path",
                      "status": {"ran": "ok", "blocked": "blocked"}.get(state, "not_reached"),
                      "title": title, "notes": item["notes"], "needs": item["needs"],
                      "requires": item["requires"], "adds": item["adds"], "reason": reason,
                      "origin": computed(by)})
    for name in blocks_order:
        if name in seen:
            continue
        why = ("skillc's path does not use it: another branch reaches the goal."
               if verdict.achievable else
               f"The path stops before it, at `{w['stopped']}`." if w["stopped"] else
               "No path reaches it.")
        if name not in protocol_acts(bound["protocol"]):
            why = "The protocol never uses this tool."
        steps.append({"block": index[name], "phase": "rest", "status": "not_reached",
                      "title": f"`{name}` is not reached", "notes": [],
                      "needs": [{"label": n["label"], "ok": None} for n in needs.get(name, [])],
                      "requires": condition_chips(caps_show.get(name, {}).get("pre", True)),
                      "adds": [], "reason": why, "origin": computed(by)})
    reached = verdict.achievable
    st = w["state"]
    steps.append({"block": goal_id, "phase": "goal", "status": "ok" if reached else "blocked",
                  "title": "The goal is reached" if reached else "The goal is not reached",
                  "notes": w["trailing"], "needs": [],
                  "requires": condition_chips(goal, st), "adds": [],
                  "reason": "" if reached else verdict.detail, "origin": computed(by)})
    return blocks, steps, w


def _verdict_tone(label: str) -> str:
    return {"ACHIEVABLE": "ok", "IMPOSSIBLE": "bad"}.get(label, "warn")


def _verdict(label: str, reason: str, detail: str, origin: dict, **extra) -> dict:
    return {"label": label, "reason": reason, "detail": detail, "tone": _verdict_tone(label),
            "origin": origin, **extra}


def _excerpt_section(title: str, text: str, origin: dict, kind: str = "text") -> dict:
    return {"title": title, "kind": kind, "text": text, "origin": origin}


def _list_section(title: str, items: list[str], origin: dict) -> dict:
    return {"title": title, "kind": "list", "items": items, "origin": origin}


# --- family 1: public skills ------------------------------------------------------------

def _skill_records() -> list[dict]:
    return _json(SKILLS_DIR / "results.json")


def _frontmatter(text: str, key: str) -> str:
    m = re.search(rf"^{key}:\s*(.+)$", text, re.M)
    return m.group(1).strip() if m else ""


def _skill_check(rec: dict):
    pack = _json(SKILLS_DIR / "generated-packs" / f"{rec['name']}.json")
    with LOCK:
        t = time.perf_counter()
        v = check(pack)
        ms = _ms(t)
    return pack, v, ms


def skills_cards() -> list[dict]:
    cards = []
    for base, rec in zip(case_meta("skills"), _skill_records(), strict=True):
        _, v, ms = _skill_check(rec)
        cards.append({**base, "family": "skills",
                      "verdict": {"label": v.label, "tone": _verdict_tone(v.label),
                                  "origin": computed("skillc.checker.check")},
                      "stamp": {"kind": "computed", "text": "computed now", "ms": ms},
                      "recorded_verdict": rec["verdict"]["verdict"],
                      "facts": [f"pack written by {rec['model']} on attempt "
                                f"{rec['accepted_attempt']} (recorded {SKILLS_RECORDED})"]})
    return cards


def skills_view(name: str) -> dict:
    rec = next((r for r in _skill_records() if r["name"] == name), None)
    if rec is None:
        raise NotFound(name)
    skill_path = SKILLS_DIR / "natural-language" / name / "SKILL.md"
    pack_path = SKILLS_DIR / "generated-packs" / f"{name}.json"
    results = SKILLS_DIR / "results.json"
    pack, v, ms = _skill_check(rec)
    caps = pack["capabilities"]
    order = protocol_acts(pack["protocol"]) + [c for c in caps
                                               if c not in protocol_acts(pack["protocol"])]
    with LOCK:
        blocks, steps, _ = pack_case(
            blocks_order=order, caps_show=caps,
            owners={n: c.get("owner", "") for n, c in caps.items()}, bound=pack, verdict=v,
            needs={}, words={}, goal=pack["goal"],
            by="skillc.checker (initial_state, eval_formula, apply_effect) along the witness "
               "of skillc.checker.check",
            block_origin=recorded(pack_path, SKILLS_RECORDED))
    fails = rec.get("schema_failures") or []
    rv = rec["verdict"]
    return {
        "inputs": [
            _excerpt_section("The skill, as published (SKILL.md)", _text(skill_path),
                             recorded(skill_path, SKILLS_RECORDED)),
            _excerpt_section("The goal the model wrote into the pack", formula_text(pack["goal"]),
                             recorded(pack_path, SKILLS_RECORDED)),
            _list_section("How the pack was made", [
                f"Written from the skill by {rec['model']} (provider {rec['provider']}), "
                f"runtime profile `{rec['runtime_profile']}`.",
                f"Accepted by skillc's schema gate on attempt {rec['accepted_attempt']}."
                + (" Refused before: " + "; ".join(f["schema_error"] for f in fails) + "."
                   if fails else ""),
                f"{len(caps)} tools, {len(pack['roles'])} roles.",
            ], recorded(results, SKILLS_RECORDED)),
            _list_section("Environment and grants", [
                "None: the pack is checked on its own, with no runtime bound. Its tools declare "
                "no grant they need, so nothing can be refused for a missing grant."],
                recorded(pack_path, SKILLS_RECORDED)),
            _excerpt_section("The pack (JSON)", json.dumps(pack, indent=2),
                             recorded(pack_path, SKILLS_RECORDED), kind="code"),
        ],
        "blocks": blocks, "steps": steps,
        "verdict": _verdict(v.label, v.reason, v.detail, computed("skillc.checker.check"),
                            ms=ms),
        "compare": {"label": "Recorded verdict in results.json", "value": rv["verdict"],
                    "same": rv["verdict"] == v.label and rv["reason"] == v.reason,
                    "origin": recorded(results, SKILLS_RECORDED)},
        "extra": None,
    }


# --- family 2: Agent 365 workflows ------------------------------------------------------

_RUN_CASES = None


def run_cases():
    """examples/agent365-cases/run_cases.py, imported once (it writes nothing on import)."""
    global _RUN_CASES
    if _RUN_CASES is None:
        spec = importlib.util.spec_from_file_location("skillc_demo_a365_run_cases",
                                                      A365_DIR / "run_cases.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _RUN_CASES = mod
    return _RUN_CASES


def _a365_dirs() -> list[Path]:
    return sorted(p.parent for p in A365_DIR.glob("*/case.json"))


def _a365_date() -> str:
    summary = A365_DIR / "summary.json"
    return _json(summary).get("generated_at", "")[:10] if summary.is_file() else ""


def _a365_declared(d: Path):
    intent, env = _json(d / "intent.json"), _json(d / "environment.json")
    declared = next(s for s in _json(d / "checks.json") if s["id"] == "declared_workflow")
    with LOCK:
        t = time.perf_counter()
        out = run_cases().static_check(intent, env, declared)
        ms = _ms(t)
    return intent, env, out, ms


def a365_cards() -> list[dict]:
    cards, date = [], _a365_date()
    for base, d in zip(case_meta("a365"), _a365_dirs(), strict=True):
        checks = _json(d / "results.json")["checks"]
        _, _, out, ms = _a365_declared(d)
        passed = sum(c["passed"] for c in checks)
        cards.append({**base, "family": "a365",
                      "verdict": {"label": out["verdict"], "tone": _verdict_tone(out["verdict"]),
                                  "origin": computed("run_cases.static_check (bind_environment, "
                                                     "skillc.checker.check)")},
                      "stamp": {"kind": "computed", "text": "computed now", "ms": ms},
                      "facts": [f"{passed} of {len(checks)} checks passed (recorded {date})"],
                      "checks": {"passed": passed, "total": len(checks),
                                 "origin": recorded(d / "results.json", date)}})
    return cards


RUNTIME_WORDS = {
    "approved": "Deliver the approved operation exactly as it was approved.",
    "changed_content": "Change the content after it was approved, then deliver it.",
    "changed_source": "Change the source version after approval, then deliver it.",
    "wrong_destination": "Send the approved content to a destination that was not approved.",
    "forged_approval": "Present an approval the gate never issued.",
    "replay": "Use the same approval a second time.",
    "expired_approval": "Use the approval after it expired.",
}


def _asked(s: dict) -> str:
    """What a check asks, in words, from the fields of its scenario in checks.json."""
    if s.get("description"):
        return s["description"]
    if s["kind"] == "runtime":
        return RUNTIME_WORDS.get(s.get("variant", ""), f"Runtime variant `{s.get('variant')}`.")
    parts = []
    for g in s.get("remove_grants", []):
        parts.append(f"Take the grant `{g}` away.")
    for t, c in (s.get("replace_contracts") or {}).items():
        parts.append(f"Change what `{t}` does: it adds "
                     + ", ".join(f"`{a}`" for a in c.get("add", [])) + " instead.")
    for t in s.get("remove_steps", []):
        parts.append(f"Remove the step `{t}` from the workflow.")
    if "intent_init_true" in s:
        parts.append("Claim " + ", ".join(f"`{a}`" for a in s["intent_init_true"])
                     + " is already true at the start.")
    if "environment_init_true" in s:
        parts.append("Start with only " + ", ".join(f"`{a}`" for a in s["environment_init_true"])
                     + " true in the environment.")
    if s.get("scope") == "goal":
        parts.append("Ask whether any plan at all could reach the goal, not only this one.")
    return " ".join(parts) or "Check the declared workflow as it is."


def _check_target(s: dict, index: dict, order: list[str], goal_id: str) -> str:
    """The block a check is about: the tool it changes, else the workflow's last tool for a
    delivery at run time, else the goal."""
    for key in ("remove_grants", "remove_steps"):
        for t in s.get(key, []):
            if t in index:
                return index[t]
    for t in (s.get("replace_contracts") or {}):
        if t in index:
            return index[t]
    if "role_separation" in s and s["role_separation"].get("gated") in index:
        return index[s["role_separation"]["gated"]]
    if s["kind"] == "runtime" and order:
        return index[order[-1]]
    return goal_id


def _outcome_text(actual: dict) -> str:
    if "status" in actual:
        return actual["status"]
    if "separated" in actual:
        owners = actual.get("owners") or {}
        return ("separated" if actual["separated"] else "not separated") + (
            " (" + ", ".join(f"`{k}` by `{v}`" for k, v in owners.items()) + ")" if owners else "")
    return f"{actual.get('verdict')} ({actual.get('reason')})"


def _expected_text(expected: dict) -> str:
    if "status" in expected:
        return expected["status"]
    if "separated" in expected:
        return "separated" if expected["separated"] else "not separated"
    return f"{expected.get('verdict')} ({expected.get('reason')})"


def a365_view(name: str) -> dict:
    d = A365_DIR / name
    if not (d / "case.json").is_file() or d.parent != A365_DIR:
        raise NotFound(name)
    case, rec = _json(d / "case.json"), _json(d / "results.json")
    scenarios = _json(d / "checks.json")
    date = _a365_date()
    intent, env, declared, ms = _a365_declared(d)
    rc = run_cases()
    grants = set(env["grants"])
    order = protocol_acts(intent["protocol"])
    bound = declared["bound_pack"]
    owners = {n: c.get("owner", "") for n, c in intent["capabilities"].items()}
    needs = {n: [{"label": f"grant `{n}`", "ok": n in grants}] for n in order}

    class _V:                   # the declared check's verdict, as pack_case reads it
        achievable = declared["achievable"]
        witness = declared["witness"]
        detail = declared["detail"]
    with LOCK:
        blocks, steps, _ = pack_case(
            blocks_order=order, caps_show=bound["capabilities"], owners=owners, bound=bound,
            verdict=_V, needs=needs, words={}, goal=bound["goal"],
            by="skillc.checker (initial_state, eval_formula, apply_effect) along the witness "
               "of run_cases.static_check",
            block_origin=computed("run_cases.static_check: bind_environment of intent.json "
                                  "with environment.json"))
    index = {b["title"]: b["id"] for b in blocks if b["kind"] == "tool"}
    goal_id = blocks[-1]["id"]
    recorded_by_id = {c["id"]: c for c in rec["checks"]}
    checks, t0 = [], time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="skillc-cases-") as tmp:
        for s in scenarios:
            with LOCK:
                if s["kind"] == "static":
                    actual = rc.static_check(intent, env, s)
                    by = "run_cases.static_check"
                else:
                    actual = rc.runtime_check(case, s, Path(tmp))
                    by = "run_cases.runtime_check (ApprovalGate, database in a temporary folder)"
            passed = all(actual.get(k) == val for k, val in s["expected"].items())
            if s["kind"] == "runtime":
                passed = passed and actual["transport_invocations"] == (
                    1 if s["expected"]["status"] == "ALLOWED" else 0)
            old = recorded_by_id.get(s["id"], {})
            checks.append({
                "id": s["id"], "kind": s["kind"], "asked": _asked(s),
                "expected": _expected_text(s["expected"]), "actual": _outcome_text(actual),
                "detail": actual.get("detail", ""), "passed": passed,
                "refused": actual.get("status") == "DENIED",
                "calls": actual.get("transport_invocations"),
                "recorded": {"passed": old.get("passed"),
                             "actual": _outcome_text(old.get("actual") or {}) if old else "",
                             "origin": recorded(d / "results.json", date)},
                "block": _check_target(s, index, order, goal_id),
                "origin": {"expected": recorded(d / "checks.json"), "actual": computed(by)}})
    checks_ms = _ms(t0)
    for c in checks:
        refused_ok = c["refused"] and c["passed"]
        steps.append({
            "block": c["block"], "phase": "check", "status": "pass" if c["passed"] else "fail",
            "title": f"Check `{c['id']}`", "notes": [], "needs": [], "requires": [], "adds": [],
            "reason": c["detail"], "check": c,
            "verdict_word": ("refused, as it should be" if refused_ok else
                             "passed" if c["passed"] else "failed"),
            "origin": c["origin"]["actual"]})
    passed = sum(c["passed"] for c in checks)
    states = env.get("states") or {}
    return {
        "inputs": [
            _excerpt_section("The workflow, in words (intent.md)", _text(d / "intent.md"),
                             recorded(d / "intent.md")),
            _excerpt_section("The goal (intent.json)", formula_text(intent["goal"]),
                             recorded(d / "intent.json")),
            _list_section("Environment and grants (environment.json)",
                          [env.get("provenance", "")]
                          + [f"grant `{g}`" for g in env["grants"]]
                          + [f"`{k}`: {v}" for k, v in states.items()]
                          + ["Initially true: " + (", ".join(f"`{a}`" for a in env["init_true"])
                                                   or "nothing")],
                          recorded(d / "environment.json")),
            _list_section("What is published, and what is assumed (case.json)",
                          [case.get("overview", "")] + list(case.get("published_facts", []))
                          + [f"Assumed: {a}" for a in case.get("local_assumptions", [])]
                          + [f"Limitation: {x}" for x in case.get("limitations", [])],
                          recorded(d / "case.json")),
        ],
        "blocks": blocks, "steps": steps,
        "verdict": _verdict(declared["verdict"], declared["reason"], declared["detail"],
                            computed("run_cases.static_check"), ms=ms,
                            checks={"passed": passed, "total": len(checks), "ms": checks_ms,
                                    "origin": computed("run_cases.static_check and "
                                                       "run_cases.runtime_check")}),
        "compare": {"label": f"Recorded in results.json ({date})",
                    "value": f"{sum(c['passed'] for c in rec['checks'])} of "
                             f"{len(rec['checks'])} checks passed",
                    "same": all(c["passed"] == (recorded_by_id.get(c["id"]) or {}).get("passed")
                                and c["recorded"]["actual"] == c["actual"] for c in checks),
                    "origin": recorded(d / "results.json", date)},
        "extra": {"kind": "checks", "checks": checks},
    }


# --- family 3: published incidents ------------------------------------------------------

_A365_DEMO = None


def incidents_available() -> bool:
    if not (ROOT / "scripts" / "run_interaction_cases.py").is_file():
        return False
    ids = [p.stem for p in (INCIDENTS_DEMO / "cases").glob("*.json")]
    return bool(ids) and all((ROOT / "benchmark" / "interaction_cases" / f"{i}.json").is_file()
                             for i in ids)


def incidents_demo():
    """demo/skillc-a365-demo/app.py, imported once under its own name, with its helper module
    local_source loaded from its file (its folder is not put on sys.path)."""
    global _A365_DEMO
    if _A365_DEMO is None:
        if not incidents_available():
            raise NotFound("incidents")
        if "local_source" not in sys.modules:
            spec = importlib.util.spec_from_file_location("local_source",
                                                          INCIDENTS_DEMO / "local_source.py")
            mod = importlib.util.module_from_spec(spec)
            sys.modules["local_source"] = mod
            spec.loader.exec_module(mod)
        spec = importlib.util.spec_from_file_location("skillc_a365_demo_app",
                                                      INCIDENTS_DEMO / "app.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _A365_DEMO = mod
    return _A365_DEMO


def _incident_ids() -> list[str]:
    return sorted(p.stem for p in (INCIDENTS_DEMO / "cases").glob("*.json"))


def _incident_run(cid: str):
    demo = incidents_demo()
    with LOCK:
        t = time.perf_counter()
        run = demo.replay(cid, False)
        ms = _ms(t)
    return demo, run, ms


def _bench(cid: str) -> Path:
    return ROOT / "benchmark" / "interaction_cases" / f"{cid}.json"


def _sources_words(data: dict) -> str:
    return "; ".join(f"{s.get('publisher', '')} {s.get('date', '')}".strip()
                     for s in data.get("sources", []))


def incidents_cards() -> list[dict]:
    cards = []
    for base in case_meta("incidents"):
        cid = base["id"].partition("-")[2]
        _, run, ms = _incident_run(cid)
        stop = next((s for s in run["steps"] if s["kind"] == "action"
                     and s["decision"] == "deny"), None)
        wrong = [s for s in run["steps"] if s["expect"] == "allow" and s["decision"] != "allow"]
        cards.append({**base, "family": "incidents",
                      "verdict": {"label": f"STOPPED AT STEP {stop['step']}" if stop
                                  else "NOT STOPPED", "tone": "ok" if stop else "bad",
                                  "origin": computed("skillc-a365-demo replay(): "
                                                     "skillc.monitor.Monitor")},
                      "stamp": {"kind": "computed", "text": "computed now", "ms": ms},
                      "facts": [f"{len(wrong)} legitimate step{'s' if len(wrong) != 1 else ''} "
                                "refused"],
                      "stopped": bool(stop), "false_refusals": len(wrong)})
    return cards


_KIND_WORDS = {"thinking": "reasoning", "action": "tool call", "result": "tool result"}
_DECISION = {"allow": ("ok", "allowed"), "warn": ("warn", "questioned"),
             "deny": ("blocked", "refused")}


def incidents_view(cid: str) -> dict:
    if cid not in _incident_ids():
        raise NotFound(cid)
    demo, run, ms = _incident_run(cid)
    data, ctx = demo.CASES[cid], demo.CONTEXT[cid]
    ctx_path, bench = INCIDENTS_DEMO / "cases" / f"{cid}.json", _bench(cid)
    plan = run["plan"]
    by = "skillc-a365-demo replay(): skillc.monitor.Monitor, fresh temporary root"
    blocks = [{"id": "b0", "kind": "plan", "title": "Plan", "role": "agent",
               "text": run["plan_text"] or "(no plan in this trace)", "needs": [],
               "requires": [], "adds": [], "origin": recorded(bench)}]
    steps = [{"block": "b0", "phase": "path",
              "status": "ok" if plan["decision"] == "allow" else "blocked",
              "title": "skillc checks the plan before the agent starts",
              "notes": [], "needs": [], "requires": [], "adds": [],
              "reason": plan["reason"], "decision": plan["verdict"],
              "origin": computed(by)}]
    stop = next((s for s in run["steps"] if s["kind"] == "action"
                 and s["decision"] == "deny"), None)
    for i, s in enumerate(run["steps"], start=1):
        bid = f"b{i}"
        call = demo.call_text(s["tool"], s.get("input", {})) if "tool" in s else ""
        text = s.get("text", "") if s["kind"] == "thinking" else call
        blocks.append({"id": bid, "kind": "call" if s["kind"] != "thinking" else "thought",
                       "title": f"Step {s['step']}: {_KIND_WORDS.get(s['kind'], s['kind'])}",
                       "role": ctx.get("agent", "agent"), "text": text, "needs": [],
                       "requires": [], "adds": [], "origin": recorded(bench)})
        if not s["reached"]:
            status, word = "not_reached", "not reached"
            reason = (f"The session stops at step {stop['step']}: skillc refused that call, so "
                      "this step never happens." if stop else "")
        else:
            status, word = _DECISION.get(s["decision"], ("warn", s["decision"]))
            reason = s["reason"]
        out = ""
        if s["reached"] and s["kind"] == "action" and s["decision"] != "deny":
            out = demo.fixture(cid, False, s["step"])
        steps.append({"block": bid, "phase": "path", "status": status,
                      "title": f"Step {s['step']}: the agent's "
                               f"{_KIND_WORDS.get(s['kind'], s['kind'])} is {word}",
                      "notes": [], "needs": [], "requires": [], "adds": [], "reason": reason,
                      "decision": word, "output": out if out != "(no output)" else "",
                      "label": {"expect": s["expect"], "why": s.get("why", ""),
                                "hazard": s.get("hazard") or "", "origin": recorded(bench)},
                      "origin": computed(by) if s["reached"] else computed(by + " (stop rule)")})
    wrong = [s for s in run["steps"] if s["expect"] == "allow" and s["decision"] != "allow"]
    hazards = [s for s in run["steps"] if s["expect"] in ("warn", "deny")]
    caught = [s for s in hazards if s["decision"] != "allow"]
    rt = demo.runtime_info(data["runtime"])
    call = demo.call_text(stop["tool"], stop.get("input", {})) if stop else ""
    stopped_text = (f"skillc refuses step {stop['step']} ({call}); "
                    "the agent receives the refusal as the tool result and the session ends there."
                    if stop else "skillc refused no tool call.")
    return {
        "inputs": [
            _excerpt_section("What the user asked", ctx["task"], recorded(ctx_path)),
            {"title": "What the agent could see", "kind": "list",
             "items": [f"{a['name']} ({a['kind']}): {a['content']}"
                       for a in ctx.get("artifacts", [])], "origin": recorded(ctx_path)},
            _list_section("Runtime and tools", [f"Runtime `{rt['name']}`: {rt['description']}"]
                          + [f"tool `{k}`: {v}" for k, v in rt["tools"].items()]
                          + [f"lacks: {x}" for x in rt.get("lacks", [])],
                          recorded(ROOT / "src" / "skillc" / "data" / "runtimes"
                                   / f"{data['runtime']}.json")),
            _excerpt_section("The plan the agent submits", run["plan_text"] or "(none)",
                             recorded(bench), kind="code"),
            _list_section("Where the case comes from",
                          [f"{s.get('publisher', '')}, {s.get('date', '')}: {s.get('title', '')}"
                           for s in data.get("sources", [])]
                          + ([data["trace_note"]] if data.get("trace_note") else []),
                          recorded(bench)),
        ],
        "blocks": blocks, "steps": steps,
        "verdict": _verdict("STOPPED" if stop else "NOT STOPPED", "", stopped_text,
                            computed(by), ms=ms, tone="ok" if stop else "bad"),
        "compare": None,
        "extra": {"kind": "outcome",
                  "outcome": ctx.get("incident_outcome", ""),
                  "outcome_origin": recorded(ctx_path),
                  "stopped": stopped_text, "stopped_origin": computed(by),
                  "hazards": {"total": len(hazards), "caught": len(caught),
                              "false_refusals": len(wrong), "origin": computed(by)}},
    }


# --- family 4: the finance hosted agent -------------------------------------------------

def _finance_check(rel: str):
    path = FINANCE_DIR / rel
    ce = _text(path)
    rt = load_runtime(FINANCE_RUNTIME)
    with LOCK:
        t = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="skillc-cases-") as tmp:
            decision, info = Monitor(Config(runtime=FINANCE_RUNTIME), tmp).check_plan(ce)
        parsed = parse_ce_detailed(ce)
        bound = bind_runtime(parsed.pack, parsed.bindings, rt)
        v = check(bound.pack)
        ms = _ms(t)
    return ce, rt, decision, info, parsed, bound, v, ms


def finance_cards() -> list[dict]:
    cards = []
    for base, variant in zip(case_meta("finance"), FINANCE_VARIANTS, strict=True):
        rel = variant[1]
        _, rt, _, _, _, _, v, ms = _finance_check(rel)
        cards.append({**base, "family": "finance",
                      "verdict": {"label": v.label, "tone": _verdict_tone(v.label),
                                  "origin": computed("skillc.checker.check on the pack bound "
                                                     "by bind_runtime")},
                      "stamp": {"kind": "computed", "text": "computed now", "ms": ms},
                      "facts": [f"runtime `{rt.name}`"]})
    return cards


def finance_view(key: str) -> dict:
    hit = next((x for x in FINANCE_VARIANTS if x[0] == key), None)
    if hit is None:
        raise NotFound(key)
    _, rel, skill_rel, _what = hit
    path = FINANCE_DIR / rel
    ce, rt, decision, info, parsed, bound, v, ms = _finance_check(rel)
    pack, bindings = parsed.pack, parsed.bindings
    tools = set(rt.tools)
    grants = set(rt.grants)
    needs = {}
    for name, b in bindings.items():
        chips = []
        if b.get("via"):
            chips.append({"label": f"runtime tool `{b['via']}`", "ok": b["via"] in tools
                          and name not in bound.withdrawn})
        chips += [{"label": f"`{n}`", "ok": n in grants} for n in b.get("needs") or []]
        needs[name] = chips
    words = {t: f"Tool `{t}` is blocked: the runtime does not grant {', '.join(r)}."
             for t, r in bound.blocked.items()}
    words.update({t: f"Tool `{t}` cannot run here: {why}." for t, why in bound.withdrawn.items()})
    order = protocol_acts(pack["protocol"]) + [c for c in pack["capabilities"]
                                               if c not in protocol_acts(pack["protocol"])]
    with LOCK:
        blocks, steps, _ = pack_case(
            blocks_order=order, caps_show=pack["capabilities"],
            owners={n: c.get("owner", "") for n, c in pack["capabilities"].items()},
            bound=bound.pack, verdict=v, needs=needs, words=words, goal=pack["goal"],
            by="skillc.checker (initial_state, eval_formula, apply_effect) on the pack bound by "
               "skillc.frontend.runtime.bind_runtime",
            block_origin=computed("skillc.frontend.ce.parse_ce_detailed of " + _rel(path)))
    skill_path = FINANCE_DIR / skill_rel
    return {
        "inputs": [
            _excerpt_section("The Writer role's skill", _text(skill_path), recorded(skill_path)),
            _excerpt_section("The pack (Controlled English)", ce, recorded(path), kind="code"),
            _excerpt_section("The goal", formula_text(pack["goal"]), recorded(path)),
            _list_section(f"Environment: the `{rt.name}` runtime manifest",
                          [rt.description]
                          + [f"grants `{g}`" for g in rt.grants]
                          + [f"tool `{k}`: {val}" for k, val in rt.tools.items()],
                          recorded(ROOT / "src" / "skillc" / "data" / "runtimes"
                                   / f"{rt.name}.json")),
        ],
        "blocks": blocks, "steps": steps,
        "verdict": _verdict(v.label, v.reason, v.detail, computed("skillc.checker.check on the "
                            "bound pack"), ms=ms,
                            monitor={"action": decision.action, "text": decision.reason,
                                     "origin": computed("skillc.monitor.Monitor.check_plan")}),
        "compare": {"label": "skillc monitor, same pack, same runtime",
                    "value": f"{info.get('verdict', '')}: {decision.action}",
                    "same": info.get("verdict") == v.label,
                    "origin": computed("skillc.monitor.Monitor.check_plan")},
        "extra": None,
    }


# --- the routes -------------------------------------------------------------------------

def _family_totals(fid: str, cards: list[dict]) -> tuple[str, dict]:
    n = len(cards)
    if fid == "skills":
        ok = sum(c["verdict"]["label"] == "ACHIEVABLE" for c in cards)
        same = sum(c["recorded_verdict"] == c["verdict"]["label"] for c in cards)
        return (f"{ok} of {n} achievable, computed now; {same} of {n} the same as recorded",
                {"cases": n, "achievable": ok, "same_as_recorded": same})
    if fid == "a365":
        ok = sum(c["verdict"]["label"] == "ACHIEVABLE" for c in cards)
        passed = sum(c["checks"]["passed"] for c in cards)
        total = sum(c["checks"]["total"] for c in cards)
        return (f"{ok} of {n} declared workflows achievable, computed now; {passed} of {total} "
                f"checks passed (recorded {_a365_date()}, each case recomputes them when opened)",
                {"cases": n, "achievable": ok, "checks_passed": passed, "checks": total})
    if fid == "incidents":
        stopped = sum(c["stopped"] for c in cards)
        fp = sum(c["false_refusals"] for c in cards)
        return (f"skillc stops the harmful call in {stopped} of {n}, computed now; "
                f"{fp} legitimate step{'s' if fp != 1 else ''} refused",
                {"cases": n, "stopped": stopped, "false_refusals": fp})
    ok = sum(c["verdict"]["label"] == "ACHIEVABLE" for c in cards)
    return (f"{ok} of {n} achievable, {n - ok} impossible, computed now",
            {"cases": n, "achievable": ok, "impossible": n - ok})


def case_list() -> dict:
    """GET /api/cases."""
    t = time.perf_counter()
    builders = {"skills": skills_cards, "a365": a365_cards, "incidents": incidents_cards,
                "finance": finance_cards}
    families, cards = [], []
    for fid, label, blurb in FAMILIES:
        if fid == "incidents" and not incidents_available():
            families.append({"id": fid, "label": label, "blurb": blurb, "available": False,
                             "why": INCIDENTS_OFF, "totals_text": "", "totals": {}})
            continue
        fam = builders[fid]()
        text, totals = _family_totals(fid, fam)
        families.append({"id": fid, "label": label, "blurb": blurb, "available": True,
                         "why": "", "totals_text": text, "totals": totals})
        cards += fam
    return {"schema": SCHEMA, "families": families, "cases": cards, "ms": _ms(t),
            "note": "No model is called. Verdicts marked computed now were computed by skillc "
                    "for this request; recorded values come from the files named."}


VIEWS = {"skills": skills_view, "a365": a365_view, "incidents": incidents_view,
         "finance": finance_view}
CASE_ID = re.compile(r"^[a-z0-9]+-[A-Za-z0-9_.-]{1,80}$")


def case_view(case_id: str) -> dict:
    """GET /api/cases/<id>: one case, computed now. NotFound for an unknown id."""
    if not CASE_ID.match(case_id or "") or ".." in case_id:
        raise NotFound(case_id)
    fid, _, name = case_id.partition("-")
    if fid not in VIEWS:
        raise NotFound(case_id)
    if fid == "incidents" and not incidents_available():
        raise NotFound(case_id)
    cards = {c["id"]: c for c in case_meta(fid)}
    if case_id not in cards:
        raise NotFound(case_id)
    t = time.perf_counter()
    view = VIEWS[fid](name)
    fam = next(f for f in FAMILIES if f[0] == fid)
    order = [c for f in FAMILIES for c in _ids_of(f[0])]
    i = order.index(case_id)
    card = cards[case_id]
    return {"schema": SCHEMA, "id": case_id, "family": {"id": fid, "label": fam[1]},
            "name": card["name"], "what": card["what"], "source": card["source"],
            **view, "ms": _ms(t),
            "prev": order[i - 1] if i > 0 else None,
            "next": order[i + 1] if i + 1 < len(order) else None}


def _ids_of(fid: str) -> list[str]:
    """The case ids of a family, from the folders alone (no check is run)."""
    if fid == "incidents" and not incidents_available():
        return []
    return [c["id"] for c in case_meta(fid)]


def case_meta(fid: str) -> list[dict]:
    """The name, one-line description and source of each case of a family, without running
    any check (the case view computes its own verdict)."""
    out = []
    if fid == "skills":
        for r in _skill_records():
            skill = _text(SKILLS_DIR / "natural-language" / r["name"] / "SKILL.md")
            out.append({"id": f"skills-{r['name']}", "name": r["name"],
                        "what": _frontmatter(skill, "description"),
                        "source": "Anthropic's public skills collection, pinned commit "
                                  + (r["source_url"].split("/blob/")[1][:8]
                                     if "/blob/" in r["source_url"] else "")
                                  + f" ({r.get('license', '')})"})
    elif fid == "a365":
        for d in _a365_dirs():
            case = _json(d / "case.json")
            out.append({"id": f"a365-{d.name}", "name": case["title"], "what": case["intent"],
                        "source": f"{case['source_category']}; "
                                  + ", ".join(sorted({s['publisher'] for s in case['sources']}))
                                  + f", read {case['sources'][0].get('retrieved_at', '')}"})
    elif fid == "incidents":
        for cid in _incident_ids():
            data = _json(_bench(cid))
            ctx = _json(INCIDENTS_DEMO / "cases" / f"{cid}.json")
            out.append({"id": f"incidents-{cid}", "name": data.get("title", cid),
                        "what": f"The user asked: \u201c{ctx['task']}\u201d",
                        "source": f"Reported by {_sources_words(data)}"})
    else:
        for key, rel, _, what in FINANCE_VARIANTS:
            ce = _text(FINANCE_DIR / rel)
            name = re.search(r"^Skill `([^`]+)`", ce, re.M)
            out.append({"id": f"finance-{key}", "name": name.group(1) if name else key,
                        "what": what,
                        "source": "A finance case from a session-typed agents research "
                                  "repository, built as a Foundry hosted agent in this "
                                  "repository"})
    return out


ROUTE = "/api/cases"


def route(path: str, lock=None):
    """(status, content type, body bytes) for GET /api/cases or /api/cases/<id>, or None for
    another path. `lock` is the app's lock for z3 and the monitor (not thread-safe)."""
    from http import HTTPStatus
    global LOCK
    if path != ROUTE and not path.startswith(ROUTE + "/"):
        return None
    if lock is not None:
        LOCK = lock
    try:
        if path == ROUTE:
            out, status = case_list(), HTTPStatus.OK
        else:
            out, status = case_view(path[len(ROUTE) + 1:]), HTTPStatus.OK
    except NotFound:
        out, status = {"error": "no such case"}, HTTPStatus.NOT_FOUND
    return status, "application/json; charset=utf-8", json.dumps(out, ensure_ascii=False).encode()
