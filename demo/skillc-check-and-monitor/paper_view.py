"""The "Idea" and "Text to logic" acts: three recorded cases, checked now.

    GET /api/paper/fig2[?case=<id>][&grants=python,file_read,...][&tools=<name>]

`case` is one of CASES (the first is the default). Each case has one data file,
paper/<case>.json, with byte copies beside it: <case>.SKILL.md and <case>.LICENSE (the public
skill and its licence notice), <case>.input.<name>.txt and <case>.input.LICENSE.txt (the input
file the agent received, kept as text: never run, its web addresses shown as plain text). The
data file holds the request and the runtime copied from the run's frozen task definition, two
recorded packs (pack (a) by claude-opus-5.5; pack (b) by another model whose pack was
achievable while no execution reached the goal), the recorded verdicts and execution counts,
and the derivations written for the demo. tests/test_check_and_monitor_paper.py compares every
copy with its source when the source is present.

For each request every pack is parsed with skillc.frontend.ce.parse_ce_detailed, bound to the
chosen environment with skillc.frontend.runtime.bind_runtime, checked with skillc.checker.check,
and its plan is checked by skillc.monitor.Monitor.check_plan. The search is walked with the
checker's own state, guard and effect functions. `grants` and `tools` change the environment
only within each case's allow-list: the recorded grants, and the tool or grant that pack (a)
names and the environment lacks. Nothing is written under the repository, no model is called,
nothing reaches the network.
"""
from __future__ import annotations

import json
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
from skillc.frontend.ce import parse_ce_detailed  # noqa: E402
from skillc.frontend.runtime import Runtime, bind_runtime  # noqa: E402
from skillc.monitor import Config, Monitor  # noqa: E402
from skillc.pack import normalize  # noqa: E402

DATA_DIR = HERE / "paper"
CASES = ("command-development", "multi-agent-setup", "skill-creator")
SCHEMA = "skillc-demo.paper-fig2/2"
CASE_SCHEMA = "skillc-demo.paper-case/1"
ROUTE = "/api/paper/fig2"
LOCK = threading.Lock()        # app.py passes its own lock (z3 is not thread-safe)
ADDED_TOOL = "added for this view: not in the recorded environment"

# The six rules of the figure's right column, in the words of the subsection "Rule names".
RULES = [
    {"id": "world-act", "name": "World-Act", "anchor": "rule-world-act",
     "text": "says when a tool can run and how it changes the world state: the guard must hold, "
             "and then the add-list is added."},
    {"id": "g-act-e", "name": "G-Act-E", "anchor": "rule-g-act-e",
     "text": "moves the protocol past one tool use."},
    {"id": "t-act", "name": "T-Act", "anchor": "rule-t-act",
     "text": "checks that the role that uses the tool is a participant."},
    {"id": "reach-step", "name": "Reach-Step", "anchor": "rule-reach-step",
     "text": "joins one step to the rest of the search."},
    {"id": "reach-goal", "name": "Reach-Goal", "anchor": "rule-reach-goal",
     "text": "ends the search with success when the goal holds."},
    {"id": "ach", "name": "Ach", "anchor": "rule-ach",
     "text": "is the top rule that combines these checks."},
]

# The notation of the figure, in the words of the subsection (one entry per symbol).
NOTATION = [
    {"id": "fact", "sym": "fact", "title": "Fact",
     "text": "A name that a tool requires or adds, such as example_read, is a fact: a statement "
             "about the world that is true or false."},
    {"id": "W", "sym": "W", "title": "World state",
     "text": "A world state, written W, is the set of facts that are true at one moment. W₀ "
             "is the world state at the start, and Wₙ is the world state after n steps."},
    {"id": "models", "sym": "⊨", "title": "W ⊨ ψ",
     "text": "We write W ⊨ ψ when the formula ψ holds in the world state W."},
    {"id": "and", "sym": "∧", "title": "and", "text": "∧ means and."},
    {"id": "or", "sym": "∨", "title": "or", "text": "∨ means or."},
    {"id": "bot", "sym": "⊥", "title": "false",
     "text": "⊥ means false. A guard with ⊥ as one of its conjuncts is false in every "
             "world state, so the tool can never run."},
    {"id": "prt", "sym": "prt(G)", "title": "Participants",
     "text": "prt(G) is the set of participants of the protocol G, that is, the roles that act "
             "in it."},
    {"id": "Gamma", "sym": "Γ(t) = ⟨ψ, Add⟩", "title": "Capability of a tool",
     "text": "Γ(t) is the capability of the tool t. The formula ψ before the comma is "
             "the guard: t can run only in a world state where ψ holds. Add is the add-list: "
             "its facts are true after t runs."},
    {"id": "needs", "sym": "needs:g", "title": "Grant fact",
     "text": "A pack sentence needs g says that the tool needs the permission g from the "
             "environment. The checker turns it into the fact needs:g, which reads the "
             "environment grants g. If the environment grants g, this fact is in W₀ and "
             "stays true; if not, the checker writes ⊥ in its place."},
    {"id": "phi", "sym": "φ", "title": "Goal",
     "text": "φ is the goal: the formula that must hold when the protocol is finished."},
    {"id": "at", "sym": "t@r", "title": "Tool use",
     "text": "The term t@r means the role r uses the tool t."},
    {"id": "dot", "sym": ".", "title": "and then", "text": "The dot means and then."},
    {"id": "end", "sym": "end", "title": "end",
     "text": "end means that the protocol is finished."},
    {"id": "G", "sym": "G", "title": "Protocol",
     "text": "G is the protocol: the order in which the roles use the tools."},
    {"id": "step", "sym": "(G,W) ⇝ₜ (G′,W′)", "title": "Step",
     "text": "A step: the tool t runs, the protocol moves from G to its rest G′, and the "
             "world state changes from W to W′. The search starts at (G, W₀) and takes "
             "steps for as long as the guard of the next tool holds."},
    {"id": "ach", "sym": "Γ;(G,W₀) ⊨ ◇φ", "title": "Achievable",
     "text": "The goal is achievable: some sequence of steps ends in a world state where φ "
             "holds. The diamond ◇ reads possibly: φ can become true on at least one "
             "run, not on every run."},
    {"id": "nach", "sym": "Γ;(G,W₀) ⊭ ◇φ", "title": "Not achievable",
     "text": "With a stroke through ⊨, it says that the goal is not achievable: no run "
             "reaches a world state where φ holds."},
    {"id": "rules", "sym": "Rule names", "title": "The six rules",
     "text": "The right column names the rule that uses each object: World-Act, G-Act-E, T-Act, "
             "Reach-Step, Reach-Goal and Ach. Red marks the cause of a block, and amber marks a "
             "change that weakens the goal."},
]

RULES_OF = {"skill": [], "roles": ["T-Act"], "tool": ["World-Act"], "init": ["Ach"],
            "goal": ["Reach-Goal"], "protocol": ["G-Act-E", "T-Act"]}


class BadRequest(ValueError):
    """A request the endpoint refuses (HTTP 400)."""


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


def sentences(ce: str) -> list[str]:
    """The pack's sentences, in order: one per top-level line, the indented step lines of a
    'Protocol:' kept with it."""
    out: list[str] = []
    for line in ce.splitlines():
        if not line.strip():
            continue
        if line[0].isspace() and out:
            out[-1] += "\n" + line
        else:
            out.append(line)
    return out


def _key(sentence: str, caps) -> str:
    head = sentence.split("\n")[0]
    if head.startswith("Skill"):
        return "skill"
    if head.startswith("Roles"):
        return "roles"
    if head.startswith("Tool"):
        for n in caps:
            if head.startswith(f"Tool `{n}`"):
                return f"tool:{n}"
    if head.startswith("Initially true"):
        return "init"
    if head.startswith("Goal"):
        return "goal"
    if head.startswith("Protocol"):
        return "protocol"
    return "other"


def _conjuncts(f) -> list:
    if f is True or f is None:
        return []
    if isinstance(f, dict) and isinstance(f.get("and"), list):
        out = []
        for p in f["and"]:
            out += _conjuncts(p)
        return out
    return [f]


def _acts(steps: list) -> list[tuple[str, str]]:
    """(tool, role) of a plain sequence protocol, in order (the packs shown are sequences)."""
    out = []
    for step in steps:
        (kind, body), = step.items()
        if kind == "act":
            out.append((body["cap"], body.get("by", "")))
        elif kind == "rec":
            out += _acts(body["body"])
        elif kind == "choice":
            for branch in body["branches"].values():
                out += _acts(branch)
    return out


def _guard(pre, blocked: list[str], st=None) -> list[dict]:
    """The guard of a bound tool, conjunct by conjunct. A `needs:g` the runtime does not grant
    is shown as the figure shows it, one conjunct ⊥ (the binder adds a literal false and
    keeps needs:g; both are false in every world state)."""
    out = []
    for c in _conjuncts(pre):
        if c is False:
            continue                       # shown as the ⊥ of the grant it stands for
        if isinstance(c, str) and c.startswith("needs:"):
            g = c[len("needs:"):]
            if g in blocked:
                item = {"kind": "bottom", "fact": c, "grant": g,
                        "why": f"the environment does not grant {g}, so this conjunct is "
                               "⊥: false in every world state"}
                if st is not None:
                    item["holds"] = False
            else:
                item = {"kind": "grant", "fact": c, "grant": g}
                if st is not None:
                    item["holds"] = c in st.true_preds
                    item["why"] = (f"{c} is in the world state: the environment grants {g}"
                                   if item["holds"] else f"{c} is not in the world state")
            out.append(item)
        elif isinstance(c, str):
            item = {"kind": "fact", "fact": c}
            if st is not None:
                item["holds"] = c in st.true_preds
                item["why"] = (f"{c} is in the world state" if item["holds"]
                               else f"{c} is not in the world state")
            out.append(item)
        else:
            item = {"kind": "other", "fact": json.dumps(c)}
            if st is not None:
                item["holds"] = _sat([*st.arith, eval_formula(c, st)])
            out.append(item)
    if False in _conjuncts(pre) and not any(i["kind"] == "bottom" for i in out):
        out.insert(0, {"kind": "bottom", "fact": "false", "grant": "",
                       "why": "false in every world state", **({"holds": False} if st else {})})
    return out


def _goal(goal, st=None, amber=()) -> dict:
    """The goal as a formula: a fact, an `and` or an `or` of facts, each part marked."""
    if isinstance(goal, dict) and len(goal) == 1 and next(iter(goal)) in ("and", "or"):
        op, parts = next(iter(goal.items()))
    else:
        op, parts = "atom", [goal]
    items = []
    for p in parts:
        item = {"fact": p if isinstance(p, str) else json.dumps(p), "amber": p in amber}
        if st is not None:
            item["holds"] = (p in st.true_preds if isinstance(p, str)
                             else _sat([*st.arith, eval_formula(p, st)]))
        items.append(item)
    out = {"op": op, "parts": items}
    if st is not None:
        out["holds"] = _sat([*st.arith, eval_formula(goal, st)])
    return out


def _protocol_text(acts: list[tuple[str, str]], short: dict) -> str:
    return " . ".join([f"{short.get(t, t)}@{r}" for t, r in acts] + ["end"])


def search(bound: dict, events: list[tuple[str, str]], blocked: dict, short: dict,
           amber=(), withdrawn: dict | None = None) -> dict:
    """The checker's search on the bound pack, as ordered steps: the state before, the tool,
    each guard conjunct and whether it holds there, the state after; or 'no step'. A tool the
    binder removed (its `via` is not a tool of the environment) has no entry in Γ: the step
    is 'no binding', with no guard. Then the goal test in the last world state."""
    withdrawn = withdrawn or {}
    p = normalize(bound)
    st = initial_state(p)
    w0 = sorted(st.true_preds)
    steps = []
    stopped = None
    for i, (tool, role) in enumerate(events):
        here = _protocol_text(events[i:], short)
        before = sorted(st.true_preds)
        base = {"i": i, "tool": tool, "short": short.get(tool, tool), "role": role,
                "world": f"W{i}", "before": before, "protocol": here}
        if tool not in p.capabilities:
            via = withdrawn.get(tool, "")
            steps.append({**base, "guard": [], "holds": False, "unbound": True, "via": via,
                          "result": "no binding", "rules": ["World-Act"],
                          "why": f"{short.get(tool, tool)} has no entry in Γ: the pack binds it "
                                 f"via {via}, which is not a tool of this environment, so the "
                                 "checker removes it. No guard is evaluated and no ⊥ is "
                                 "written"})
            stopped = tool
            break
        cap = p.capabilities[tool]
        guard = _guard(bound["capabilities"][tool]["pre"], blocked.get(tool, []), st)
        holds = _sat([*st.arith, eval_formula(cap.pre, st)])
        if not holds:
            steps.append({**base, "guard": guard, "holds": False, "result": "no step",
                          "rules": ["World-Act"],
                          "why": ("the guard contains ⊥, so it is false in every world "
                                  "state" if any(g["kind"] == "bottom" for g in guard) else
                                  "a conjunct of the guard does not hold in this world state")})
            stopped = tool
            break
        after = apply_effect(st, cap)
        steps.append({**base, "next_world": f"W{i + 1}", "guard": guard, "holds": True,
                      "rest": _protocol_text(events[i + 1:], short),
                      "after": sorted(after.true_preds),
                      "added": sorted(after.true_preds - st.true_preds),
                      "rules": ["T-Act", "World-Act", "G-Act-E", "Reach-Step"]})
        st = after
    last = f"W{len(steps) - (1 if stopped else 0)}" if steps else "W0"
    goal = _goal(bound["goal"], st, amber)
    goal["world"] = last
    if goal["holds"] and goal["op"] == "or":
        goal["by"] = next(i for i, x in enumerate(goal["parts"]) if x.get("holds"))
    adds = {a for c in bound["capabilities"].values() for a in c.get("add") or []}
    goal["never_added"] = [x["fact"] for x in goal["parts"]
                           if not x.get("holds") and x["fact"] not in adds]
    return {"w0": w0, "steps": steps, "stopped": stopped, "goal": goal,
            "end": ("Reach-Goal applies" if goal["holds"] else "no rule applies")}


# ------------------------------------------------------------------------------- the data
def _text(name: str) -> str:
    """A data file beside the case files, read as bytes and decoded (never executed)."""
    return (DATA_DIR / name).read_bytes().decode("utf-8")


def _rows(name: str) -> list[str]:
    rows = _text(name).split("\n")
    if rows and rows[-1] == "":
        rows.pop()                        # the final newline ends the last line
    return rows


def skill_lines(skill: dict) -> list[dict]:
    """Every line of the skill copy, numbered from 1. A line named in `cards` carries that id
    (the derivations name it as a source); a kept line carries what pack (a) makes of it."""
    by_number = {n: card for card, n in skill["cards"].items()}
    keep = {n: g for g in skill["keep"] for n in g["lines"]}
    matter = set(skill["matter"])
    out = []
    for i, line in enumerate(_rows(skill["copy"]), start=1):
        g = keep.get(i)
        out.append({"n": i, "text": line, "id": by_number.get(i, f"sk-L{i}"),
                    "card": by_number.get(i) or (g["card"] if g else None),
                    "keep": g["becomes"] if g else None, "matters": i in matter})
    return out


def input_view(inp: dict) -> dict:
    """The whole input file, numbered from 1, with the lines the request refers to marked.
    For a replacement the line to replace is followed by the line the request wants."""
    a, b = inp["mark"]
    rep = inp.get("replace")
    rows = []
    for n, line in enumerate(_rows(inp["copy"]), start=1):
        hit = bool(rep) and line == rep["old"]
        rows.append({"n": n, "text": line, "mark": a <= n <= b, "replace": hit})
        if hit:
            rows.append({"n": n, "text": rep["new"], "becomes": True, "mark": True})
    return {"path": inp["path"], "kind": inp["kind"], "lines": rows, "mark": [a, b],
            "replace": rep, "line_count": sum(1 for r in rows if not r.get("becomes")),
            "licence_text": _text(inp["licence_copy"])}


def load(case: str = CASES[0]) -> dict:
    if case not in CASES:
        raise BadRequest(f"unknown case; one of {', '.join(CASES)}")
    data = json.loads((DATA_DIR / f"{case}.json").read_text(encoding="utf-8"))
    if data.get("schema") != CASE_SCHEMA or data.get("id") != case:
        raise ValueError(f"{case}.json is not a {CASE_SCHEMA} file for {case}")
    data["skill"]["lines"] = skill_lines(data["skill"])
    return data


def idea() -> dict:
    data = json.loads((DATA_DIR / "idea.json").read_text(encoding="utf-8"))
    data.pop("schema", None)
    return data


def missing(data: dict) -> dict:
    """What pack (a) names and the recorded environment lacks: `tools`, the `via` names that
    are not tools of the runtime, and `grants`, the `needs` that are not granted."""
    rt = data["environment"]["runtime"]
    parsed = parse_ce_detailed(data["packs"]["a"]["ce"])
    tools, grants = [], []
    for b in parsed.bindings.values():
        if b.get("via") and b["via"] != "reply" and b["via"] not in rt["tools"]:
            tools.append(b["via"])
        grants += [g for g in b.get("needs") or [] if g not in rt["grants"]]
    return {"tools": list(dict.fromkeys(tools)), "grants": list(dict.fromkeys(grants))}


def env_options(data: dict) -> list[dict]:
    """The settings of the environment switch: the recorded one; with a missing tool, that
    tool added, then the tool added and its grant given; with only a missing grant, that grant
    given. Granting alone is not offered when the tool is missing: the binder removes the tool
    before any grant is looked at."""
    rec = list(data["environment"]["runtime"]["grants"])
    m = missing(data)
    out = [{"id": "recorded", "label": "Recorded", "tools": [], "grants": rec}]
    if m["tools"]:
        out.append({"id": "tool", "label": "Add the tool " + ", ".join(m["tools"]),
                    "tools": m["tools"], "grants": rec})
        if m["grants"]:
            out.append({"id": "tool-grant", "label": "Add the tool and grant "
                        + ", ".join(m["grants"]), "tools": m["tools"], "grants": rec + m["grants"]})
    elif m["grants"]:
        out.append({"id": "grant", "label": "Grant " + ", ".join(m["grants"]),
                    "tools": [], "grants": rec + m["grants"]})
    return out


def parse_query(query: str) -> tuple[str, list[str] | None, list[str]]:
    """(case, grants or None for the recorded ones, added tools) from the query string. Only
    names of the case's allow-list; anything else is refused."""
    from urllib.parse import parse_qs
    try:
        q = parse_qs(query or "", keep_blank_values=True, max_num_fields=6)
    except ValueError:
        raise BadRequest("the query is not valid") from None
    for k in q:
        if k not in ("case", "grants", "tools"):
            raise BadRequest(f"unknown parameter {k[:20]!r}")
        if len(q[k]) != 1:
            raise BadRequest(f"give {k} once")
    case = q.get("case", [CASES[0]])[0]
    if case not in CASES:
        raise BadRequest(f"unknown case {case[:40]!r}; one of {', '.join(CASES)}")
    data = load(case)
    m = missing(data)
    allowed_g = list(data["environment"]["runtime"]["grants"]) + m["grants"]

    def names(key, allowed):
        raw = q[key][0]
        if len(raw) > 200:
            raise BadRequest(f"the {key} list is too long")
        out = [g.strip() for g in raw.split(",") if g.strip()]
        for g in out:
            if g not in allowed:
                raise BadRequest(f"unknown {key[:-1]} {g[:40]!r} for this case; one of "
                                 f"{', '.join(allowed) or 'none'}")
        return list(dict.fromkeys(out))
    grants = names("grants", allowed_g) if "grants" in q else None
    tools = names("tools", m["tools"]) if "tools" in q else []
    return case, grants, tools


def _runtime(data: dict, grants: list[str], tools: list[str]) -> Runtime:
    env = data["environment"]["runtime"]
    return Runtime.from_dict({"name": env["name"], "description": env["description"],
                              "tools": {**env["tools"], **{t: ADDED_TOOL for t in tools}},
                              "grants": list(grants),
                              "lacks": [x for x in env["lacks"] if x not in grants]})


def pack_view(data: dict, key: str, grants: list[str], tools: list[str] = ()) -> dict:
    spec = data["packs"][key]
    short = spec.get("short") or {}
    runtime = _runtime(data, grants, list(tools))
    with LOCK:
        t = time.perf_counter()
        parsed = parse_ce_detailed(spec["ce"])
        bound = bind_runtime(parsed.pack, parsed.bindings, runtime)
        verdict = check(bound.pack)
        ms = _ms(t)
        with tempfile.TemporaryDirectory(prefix="skillc-demo-") as tmp:
            decision, _info = Monitor(Config(runtime=runtime.name), tmp,
                                      runtime=runtime).check_plan(spec["ce"])
        acts = _acts(bound.pack["protocol"])
        witness = [(w[1], next((r for t_, r in acts if t_ == w[1]), ""))
                   for w in verdict.witness if w[0] == "act"]
        amber = set(spec["sentences"].get("goal", {}).get("amber", []))
        trace = search(bound.pack, witness if verdict.achievable and witness else acts,
                       bound.blocked, short, amber, bound.withdrawn)
    pack, bindings = parsed.pack, parsed.bindings
    out_sentences = []
    for text in sentences(spec["ce"]):
        k = _key(text, pack["capabilities"])
        kind = k.split(":")[0]
        note = spec["sentences"].get(k, {})
        if kind == "skill":
            formal = {"name": pack["name"]}
        elif kind == "roles":
            formal = {"roles": list(pack["roles"])}
        elif kind == "tool":
            name = k.split(":", 1)[1]
            b = bindings.get(name) or {}
            cap = bound.pack["capabilities"].get(name)
            own = pack["capabilities"][name]
            formal = {"tool": name, "short": short.get(name, name), "via": b.get("via"),
                      "needs": list(b.get("needs") or []),
                      "requires": [c for c in _conjuncts(own["pre"]) if isinstance(c, str)],
                      "guard": _guard(cap["pre"], bound.blocked.get(name, [])) if cap else [],
                      "own_guard": _guard(own["pre"], []),
                      "checker_guard": json.dumps(cap["pre"]) if cap else None,
                      "add": list((cap or own).get("add") or []),
                      "blocked": list(bound.blocked.get(name, [])),
                      "withdrawn": bound.withdrawn.get(name)}
        elif kind == "init":
            formal = {"declared": list(pack["init_true"]), "w0": trace["w0"]}
        elif kind == "goal":
            formal = _goal(pack["goal"], None, amber)
        elif kind == "protocol":
            formal = {"acts": [{"tool": t_, "short": short.get(t_, t_), "role": r}
                               for t_, r in acts],
                      "text": _protocol_text(acts, short)}
        else:
            formal = {}
        out_sentences.append({"key": k, "kind": kind, "text": text, "formal": formal,
                              "rules": RULES_OF.get(kind, []), "sources": note.get("sources", []),
                              "why": note.get("why", ""), "differs": note.get("differs")})
    keys = [s["key"] for s in out_sentences]
    derivations = [{**d, "row": keys.index(d["sentence"])} for d in data["derivations"][key]]
    blocked_lines = [ln for ln in decision.reason.splitlines() if " is blocked: " in ln]
    rec = data["recorded"][key]
    v = {"label": verdict.label, "reason": verdict.reason, "detail": verdict.detail,
         "witness": [w for w, _ in witness], "ms": ms,
         "blocked": {t_: list(r) for t_, r in bound.blocked.items()},
         "withdrawn": dict(bound.withdrawn),
         "monitor": {"action": decision.action, "text": decision.reason,
                     "blocked_lines": blocked_lines}}
    return {"id": key, "label": spec["label"], "title": spec["title"], "model": spec["model"],
            "repeat": spec["repeat"], "ce": spec["ce"], "short": short,
            "sentences": out_sentences, "derivations": derivations, "verdict": v,
            "search": trace, "execution": {"error": spec["execution"]["error"]},
            "recorded": {"verdict": rec["verdict"], "same_verdict": rec["verdict"] == verdict.label}}


def fig2_view(grants: list[str] | None = None, case: str = CASES[0],
              tools: list[str] | None = None) -> dict:
    data = load(case)
    env = data["environment"]
    rt = env["runtime"]
    recorded = list(rt["grants"])
    grants = recorded if grants is None else list(grants)
    tools = list(tools or [])
    t = time.perf_counter()
    packs = [pack_view(data, k, grants, tools) for k in ("a", "b") if k in data["packs"]]
    sk = data["skill"]
    return {
        "schema": SCHEMA, "case": case,
        "cases": [{"id": c, "label": c} for c in CASES],
        "summary": data["summary"],
        "grants": {"chosen": grants, "tools": tools, "recorded": recorded,
                   "is_recorded": sorted(grants) == sorted(recorded) and not tools,
                   "choices": env["grant_choices"], "options": env_options(data),
                   "missing": missing(data)},
        "skill": {"name": sk["name"], "lines": sk["lines"], "licence": sk["licence"],
                  "licence_text": _text(sk["licence_copy"])},
        "input": input_view(data["input"]),
        "request": {"text": data["request"]["text"], "sentences": data["request"]["sentences"]},
        "environment": {"runtime": rt, "lines": env["lines"], "unreachable": env["unreachable"]},
        "packs": packs, "diff": data["diff"], "miss_b": data["miss_b"],
        "notation": NOTATION, "rules": RULES,
        "execution": data["execution"],
        "idea": idea(),
        "ms": _ms(t), "model_tokens": 0,
    }


def route(path: str, query: str, lock=None):
    """(status, body bytes, content type) for GET /api/paper/fig2, or None for another path."""
    from http import HTTPStatus
    global LOCK
    if path != ROUTE:
        return None
    if lock is not None:
        LOCK = lock
    try:
        case, grants, tools = parse_query(query)
        out, status = fig2_view(grants, case, tools), HTTPStatus.OK
    except BadRequest as e:
        out, status = {"error": str(e)}, HTTPStatus.BAD_REQUEST
    return status, json.dumps(out, ensure_ascii=False).encode("utf-8"), \
        "application/json; charset=utf-8"
