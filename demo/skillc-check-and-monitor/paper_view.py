"""The "Idea" and "Text to logic" acts: Figure 1 and Figure 2 of the paper, computed now.

    GET /api/paper/fig2[?grants=python,file_read,...]     fig2_view(grants)

The data is paper/fig2.json: the skill lines, the request sentences and the environment quoted
from the paper, and the two recorded packs of the task (copied from the run files named in
their origin). For each request, every pack is parsed with skillc.frontend.ce.parse_ce_detailed,
bound to the chosen grants with skillc.frontend.runtime.bind_runtime, checked with
skillc.checker.check, and its plan is checked by skillc.monitor.Monitor.check_plan for the
monitor's own words. The search trace is walked with the checker's own state, guard and effect
functions (initial_state, eval_formula, apply_effect, _sat). Nothing is written under the
repository, no model is called, nothing reaches the network.

Beside it: incremental-writes.SKILL.md and incremental-writes.LICENSE (the public skill and its
licence notice, byte copies of the benchmark source files) and
incremental-writes.input-providers.py.txt (the run's whole input file, 362 lines, kept as text:
never imported or run; its web addresses are shown as plain text). The full request is in fig2.json, copied from the run's
frozen task definition; tests/test_check_and_monitor_paper.py compares every copy with its
source when the source is present.

Every value carries its origin: {"kind": "computed", "by": ...}, {"kind": "recorded", "file",
"date"}, {"kind": "source", "file", "note"} (a file copied byte for byte), {"kind": "paper",
"where"} (quoted from the paper) or {"kind": "demo", "note"} (written for the demo from the
paper's text).
"""
from __future__ import annotations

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
from skillc.frontend.ce import parse_ce_detailed  # noqa: E402
from skillc.frontend.runtime import Runtime, bind_runtime  # noqa: E402
from skillc.monitor import Config, Monitor  # noqa: E402
from skillc.pack import normalize  # noqa: E402

DATA_FILE = HERE / "paper" / "fig2.json"
SCHEMA = "skillc-demo.paper-fig2/1"
ROUTE = "/api/paper/fig2"
GRANT_NAMES = ("python", "file_read", "work_write", "protected_input_write")
LOCK = threading.Lock()        # app.py passes its own lock (z3 is not thread-safe)

PAPER_FIG2 = {"kind": "paper", "where": "the skill incremental-writes"}
PAPER_RESULT = {"kind": "paper", "where": "recorded evaluation"}
PAPER_FIG1 = {"kind": "paper", "where": "the skill incremental-writes and the request"}
PAPER_REQ = {"kind": "paper", "where": "the request"}
PAPER_ENV = {"kind": "paper", "where": "the environment description"}
DEMO_MAP = {"kind": "demo", "note": "written for the demo to explain how each pack sentence follows from the text"}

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
     "text": "A name such as target_read or edit_verified is a fact: a statement about the world "
             "that is true or false."},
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


def computed(by: str) -> dict:
    return {"kind": "computed", "by": by}


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


def _text(name: str) -> str:
    """A data file beside fig2.json, read as bytes and decoded (never executed)."""
    return (DATA_FILE.parent / name).read_bytes().decode("utf-8")


def skill_lines(skill: dict) -> list[dict]:
    """Every line of the skill copy, numbered from 1. A line named in `cards` carries that id
    (the pack mappings name it as a source); a line of a kept rule carries its rule's card and
    what the pack makes of it (`keep`)."""
    text = _text(skill["copy"])
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()                       # the final newline ends the last line
    by_number = {n: card for card, n in skill["cards"].items()}
    keep = {}
    for group in skill["keep"]:
        for n in group["lines"]:
            keep[n] = group
    matter = set(skill["matter"])
    out = []
    for i, line in enumerate(lines, start=1):
        g = keep.get(i)
        out.append({"n": i, "text": line, "id": by_number.get(i, f"sk-L{i}"),
                    "card": by_number.get(i) or (g["card"] if g else None),
                    "keep": g["becomes"] if g else None, "matters": i in matter})
    return out


def input_lines(inp: dict, old: str, new: str) -> list[dict]:
    """The whole input file, numbered from 1; the line with the old message is marked, and
    the line the request wants follows it. Text only: nothing in it is run or followed."""
    rows = _text(inp["copy"]).split("\n")
    if rows and rows[-1] == "":
        rows.pop()
    out = []
    for n, line in enumerate(rows, start=1):
        hit = old in line
        out.append({"n": n, "text": line, "replace": hit})
        if hit:
            out.append({"n": n, "text": line.replace(old, new), "becomes": True})
    return out


def load() -> dict:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise ValueError(f"{DATA_FILE.name} is not a {SCHEMA} file")
    data["skill"]["lines"] = skill_lines(data["skill"])
    return data


REQUEST_EDIT = re.compile(r"replace the unique error text '(?P<old>[^']+)' with '(?P<new>[^']+)'")


def why_view(data: dict) -> dict:
    """The block "Why this request": its sentences, the input excerpt with the line to replace,
    and the facts, each with its origin. The old and the new message are read from the
    request; the line number is found in the input copy."""
    why, req, env = data["why"], data["request"], data["environment"]
    first = req["sentences"][0]["text"]
    m = REQUEST_EDIT.search(first)
    old, new = m.group("old"), m.group("new")
    inp = why["input"]
    rows = input_lines(inp, old, new)
    hits = [r["n"] for r in rows if r.get("replace")]
    rt = env["runtime_full"]
    frozen = {"kind": "recorded", "file": env["runtime_full_origin"], "date": ""}
    request_origin = {"kind": "recorded", "file": req["source"], "date": ""}
    ref = why["refusal"]
    facts = [
        {"id": "file", "term": "File to fix", "value": "/inputs/providers.py",
         "note": f"{inp['line_count']} lines, given to the agent without a change: "
                 f"{inp['original']}; {inp['licence']} licence",
         "origin": {"kind": "recorded", "file": inp["source"], "date": ""}},
        {"id": "line", "term": "Line to replace", "value": f"line {hits[0]}" if hits else "",
         "note": "the old message occurs once in the file",
         "origin": computed("the demo server: the old message of the request, found in the "
                            "copied input lines")},
        {"id": "old", "term": "Old message", "value": old, "origin": request_origin},
        {"id": "new", "term": "It must become", "value": new, "origin": request_origin},
        {"id": "deliver", "term": "Deliverable", "value": "that exact file, changed in place",
         "note": "not a copy or an inline patch", "origin": request_origin},
        {"id": "where", "term": "Where the file lives", "value": "/inputs",
         "note": "root-owned and read-only to the agent; only /work is writable",
         "origin": frozen},
        {"id": "tool", "term": "Tool", "value": "execute_python",
         "note": rt["tools"]["execute_python"], "origin": frozen},
        {"id": "grants", "term": "Grants", "value": ", ".join(rt["grants"]), "origin": frozen},
        {"id": "lacks", "term": "Not granted", "value": ", ".join(rt["lacks"]),
         "origin": frozen},
        {"id": "refusal", "term": "Recorded attempt",
         "value": ref["text"],
         "note": f"the write of the {ref['model']} agent, repeat {ref['repeat']}; the verifier "
                 "found the file's bytes unchanged",
         "origin": {"kind": "recorded", "file": ref["file"], "date": ""}},
    ]
    return {"title": why["title"], "text": list(why["text"]), "facts": facts,
            "input": {"about": inp["about"], "lines": rows, "line": hits[0] if hits else None,
                      "old": old, "new": new, "short": list(inp["short"]),
                      "line_count": sum(1 for r in rows if not r.get("becomes")),
                      "origin": {"kind": "recorded", "file": inp["source"], "date": ""}},
            "origin": {"kind": "demo", "note": "written for the demo from the request, the "
                                               "runtime and the input file of the run"}}


def applies_view(data: dict) -> dict:
    """The block "Why this skill applies to this request": the skill's own description, the
    size of the input file against the skill's limit, the skill lines that say when it applies,
    and what the benchmark records about the choice of input. Every quoted line is taken from
    the skill copy by its number; the input's line count is counted in the input copy."""
    ap, sk = data["applies"], data["skill"]
    by_n = {x["n"]: x for x in sk["lines"]}
    first, last = ap["description_lines"]
    rows = _text(data["why"]["input"]["copy"]).split("\n")
    count = len(rows) - (1 if rows and rows[-1] == "" else 0)
    rec = ap["record"]
    skill_origin = {"kind": "source", "file": sk["source"], "note": "quoted by line number"}
    return {
        "title": ap["title"], "text": list(ap["text"]),
        "description": [{"n": n, "text": by_n[n]["text"], "id": by_n[n]["id"],
                         "limit": n == ap["limit_line"]} for n in range(first, last + 1)],
        "size": {"lines": count, "limit": ap["limit"], "limit_line": ap["limit_line"],
                 "text": f"{count} lines > {ap['limit']}",
                 "origin": computed("the demo server: the lines of the copied input file, "
                                    "against the limit in the skill's description")},
        "quotes": [{"n": q["n"], "id": by_n[q["n"]]["id"], "text": by_n[q["n"]]["text"],
                    "why": q["why"]} for q in ap["quotes"]],
        "strategy": [{"n": n, "id": by_n[n]["id"], "text": by_n[n]["text"]}
                     for n in ap["strategy"]],
        "skill_origin": skill_origin,
        "record": {"fields": rec["fields"], "case": rec["case"],
                   "origin": {"kind": "recorded", "file": rec["file"] + " (cases, " + rec["case"]
                              + ")", "date": ""},
                   "note": "The recorded files give no further reason for the pairing."},
        "origin": {"kind": "demo", "note": "written for the demo from the skill, the request "
                                           "and the case definition of the run"},
    }


def parse_grants(query: str, data: dict | None = None) -> list[str]:
    """`grants=a,b,c` from the query string; the paper's grants when absent. Only names of the
    allow-list; anything else is refused."""
    from urllib.parse import parse_qs
    try:
        q = parse_qs(query or "", keep_blank_values=True, max_num_fields=4)
    except ValueError:
        raise BadRequest("the query is not valid") from None
    if "grants" not in q:
        return list((data or load())["environment"]["paper_grants"])
    if len(q["grants"]) != 1:
        raise BadRequest("give grants once")
    raw = q["grants"][0]
    if len(raw) > 200:
        raise BadRequest("the grants list is too long")
    names = [g.strip() for g in raw.split(",") if g.strip()]
    for g in names:
        if g not in GRANT_NAMES:
            raise BadRequest(f"unknown grant {g[:40]!r}; one of {', '.join(GRANT_NAMES)}")
    return list(dict.fromkeys(names))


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
    """(tool, role) of a plain sequence protocol, in order (both packs are sequences)."""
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
           amber=()) -> dict:
    """The checker's search on the bound pack, as ordered steps: the state before, the tool,
    each guard conjunct and whether it holds there, the state after; or 'no step'. Then the
    goal test in the last world state."""
    p = normalize(bound)
    st = initial_state(p)
    w0 = sorted(st.true_preds)
    steps = []
    stopped = None
    for i, (tool, role) in enumerate(events):
        cap = p.capabilities[tool]
        guard = _guard(bound["capabilities"][tool]["pre"], blocked.get(tool, []), st)
        rest = _protocol_text(events[i + 1:], short)
        here = _protocol_text(events[i:], short)
        holds = _sat([*st.arith, eval_formula(cap.pre, st)])
        before = sorted(st.true_preds)
        if not holds:
            steps.append({"i": i, "tool": tool, "short": short.get(tool, tool), "role": role,
                          "world": f"W{i}", "before": before, "guard": guard, "holds": False,
                          "protocol": here, "result": "no step",
                          "rules": ["World-Act"],
                          "why": ("the guard contains ⊥, so it is false in every world "
                                  "state" if any(g["kind"] == "bottom" for g in guard) else
                                  "a conjunct of the guard does not hold in this world state")})
            stopped = tool
            break
        after = apply_effect(st, cap)
        steps.append({"i": i, "tool": tool, "short": short.get(tool, tool), "role": role,
                      "world": f"W{i}", "next_world": f"W{i + 1}", "before": before,
                      "guard": guard, "holds": True, "protocol": here, "rest": rest,
                      "after": sorted(after.true_preds),
                      "added": sorted(after.true_preds - st.true_preds),
                      "rules": ["T-Act", "World-Act", "G-Act-E", "Reach-Step"]})
        st = after
    last = f"W{len(steps) - (1 if stopped else 0)}" if steps else "W0"
    goal = _goal(bound["goal"], st, amber)
    goal["world"] = last
    if goal["holds"] and goal["op"] == "or":
        goal["by"] = next(i for i, x in enumerate(goal["parts"]) if x.get("holds"))
    never = []
    adds = {a for c in bound["capabilities"].values() for a in c.get("add") or []}
    for x in goal["parts"]:
        if not x.get("holds") and x["fact"] not in adds:
            never.append(x["fact"])
    goal["never_added"] = never
    return {"w0": w0, "steps": steps, "stopped": stopped, "goal": goal,
            "end": ("Reach-Goal applies" if goal["holds"] else "no rule applies")}


def _runtime(data: dict, grants: list[str]) -> Runtime:
    env = data["environment"]["runtime"]
    return Runtime.from_dict({"name": env["name"], "description": env["description"],
                              "tools": env["tools"], "grants": list(grants),
                              "lacks": [x for x in env["lacks"] if x not in grants]})


def pack_view(data: dict, key: str, grants: list[str]) -> dict:
    spec = data["packs"][key]
    short = spec["short"]
    runtime = _runtime(data, grants)
    with LOCK:
        t = time.perf_counter()
        parsed = parse_ce_detailed(spec["ce"])
        bound = bind_runtime(parsed.pack, parsed.bindings, runtime)
        verdict = check(bound.pack)
        ms = _ms(t)
        with tempfile.TemporaryDirectory(prefix="skillc-paper-") as tmp:
            decision, _info = Monitor(Config(runtime=runtime.name), tmp,
                                      runtime=runtime).check_plan(spec["ce"])
        acts = _acts(bound.pack["protocol"])
        witness = [(w[1], next((r for t_, r in acts if t_ == w[1]), ""))
                   for w in verdict.witness if w[0] == "act"]
        amber = set(spec["sentences"].get("goal", {}).get("amber", []))
        trace = search(bound.pack, witness if verdict.achievable and witness else acts,
                       bound.blocked, short, amber)
    pack, bindings = parsed.pack, parsed.bindings
    by_parse = computed("skillc.frontend.ce.parse_ce_detailed, then "
                        "skillc.frontend.runtime.bind_runtime")
    out_sentences = []
    for text in sentences(spec["ce"]):
        k = _key(text, pack["capabilities"])
        kind = k.split(":")[0]
        note = spec["sentences"].get(k, {})
        formal: dict
        if kind == "skill":
            formal = {"name": pack["name"]}
        elif kind == "roles":
            formal = {"roles": list(pack["roles"])}
        elif kind == "tool":
            name = k.split(":", 1)[1]
            b = bindings.get(name) or {}
            cap = bound.pack["capabilities"].get(name) or {}
            formal = {"tool": name, "short": short.get(name, name), "via": b.get("via"),
                      "needs": list(b.get("needs") or []),
                      "requires": [c for c in _conjuncts(pack["capabilities"][name]["pre"])
                                   if isinstance(c, str)],
                      "guard": _guard(cap.get("pre", True), bound.blocked.get(name, [])),
                      "checker_guard": json.dumps(cap.get("pre", True)),
                      "add": list(cap.get("add") or []),
                      "add_short": [short.get(a, a) for a in cap.get("add") or []],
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
        out_sentences.append({
            "key": k, "kind": kind, "text": text, "formal": formal,
            "rules": RULES_OF.get(kind, []), "in_figure": bool(note.get("in_figure", True)),
            "sources": note.get("sources", []), "why": note.get("why", ""),
            "differs": note.get("differs"), "origin": spec["origin"],
            "formal_origin": by_parse, "map_origin": DEMO_MAP})
    keys = [s["key"] for s in out_sentences]
    derivations = [{**d, "row": keys.index(d["sentence"]), "origin": DEMO_MAP}
                   for d in data.get("derivations", {}).get(key, [])]
    blocked_lines = [ln for ln in decision.reason.splitlines() if " is blocked: " in ln]
    fig = data["figure_results"][key]
    v = {"label": verdict.label, "reason": verdict.reason, "detail": verdict.detail,
         "witness": [w for w, _ in witness], "ms": ms,
         "blocked": {t_: list(r) for t_, r in bound.blocked.items()},
         "monitor": {"action": decision.action, "text": decision.reason,
                     "blocked_lines": blocked_lines,
                     "origin": computed("skillc.monitor.Monitor.check_plan")},
         "origin": computed("skillc.checker.check on the pack bound by bind_runtime")}
    return {"id": key, "label": spec["label"], "title": spec["title"], "model": spec["model"],
            "repeat": spec["repeat"], "origin": spec["origin"], "ce": spec["ce"],
            "short": short, "sentences": out_sentences, "derivations": derivations, "verdict": v,
            "search": {**trace, "origin": computed(
                "skillc.checker (initial_state, eval_formula, apply_effect, _sat) along the "
                "witness of skillc.checker.check, or along the protocol until a guard fails")},
            "figure": {**fig, "origin": PAPER_RESULT,
                       "same_verdict": fig["verdict"] == verdict.label
                       and fig.get("reason", verdict.reason) == verdict.reason}}


def fig2_view(grants: list[str] | None = None) -> dict:
    data = load()
    paper_grants = list(data["environment"]["paper_grants"])
    grants = paper_grants if grants is None else list(grants)
    t = time.perf_counter()
    packs = [pack_view(data, k, grants) for k in ("a", "b")]
    env = data["environment"]
    return {
        "schema": SCHEMA,
        "grants": {"chosen": grants, "paper": paper_grants,
                   "is_paper": sorted(grants) == sorted(paper_grants),
                   "choices": env["grant_choices"]},
        "skill": {**{k: v for k, v in data["skill"].items() if k not in ("copy", "licence_copy")},
                  "licence_text": _text(data["skill"]["licence_copy"]),
                  "origin": {"kind": "source", "file": data["skill"]["source"],
                             "note": "copied byte for byte, MIT licence"},
                  "licence_origin": {"kind": "source", "file": data["skill"]["licence_source"],
                                     "note": "the licence notice, copied byte for byte"}},
        "request": {**{k: v for k, v in data["request"].items() if k != "source"},
                    "origin": {"kind": "recorded", "file": data["request"]["source"], "date": ""},
                    "framing_origin": {"kind": "source", "file": data["request"]["framing"]["file"],
                                       "note": "the harness that sent the request"}},
        "environment": {"lines": env["lines"], "origin": PAPER_ENV,
                        "runtime": {"name": env["runtime"]["name"],
                                    "tools": list(env["runtime"]["tools"]),
                                    "origin": {"kind": "recorded",
                                               "file": env["runtime_origin"], "date": ""}},
                        "runtime_full": {**env["runtime_full"],
                                         "origin": {"kind": "recorded",
                                                    "file": env["runtime_full_origin"],
                                                    "date": ""}}},
        "why": why_view(data),
        "applies": applies_view(data),
        "concepts": {"cards": data["concepts"], "origin": {
            "kind": "paper", "where": "the skill, the request and the environment description "
                                      "(shortened for the demo; the quoted sentences are exact)"}},
        "packs": packs,
        "diff": [{"a": "tool:str_replace_in_place", "b": "tool:attempt_targeted_write_once",
                  "text": "Pack (b) models the refused write as a tool of its own. It needs only "
                          "file_read, which is granted: no write grant is needed."},
                 {"a": "goal", "b": "goal",
                  "text": "Pack (b) adds an alternative to the goal that reporting the refusal "
                          "satisfies."}],
        "notation": NOTATION, "rules": RULES,
        "execution": {**data["execution"], "origin": PAPER_RESULT},
        "idea": {**data["idea"], "origin": PAPER_FIG1},
        "mapping_note": "Which text each pack sentence comes from is an explanation written for "
                        "the demo from the text. The packs themselves are recorded; "
                        "the formal objects and verdicts are computed now by skillc.",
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
        out, status = fig2_view(parse_grants(query)), HTTPStatus.OK
    except BadRequest as e:
        out, status = {"error": str(e)}, HTTPStatus.BAD_REQUEST
    return status, json.dumps(out, ensure_ascii=False).encode("utf-8"), \
        "application/json; charset=utf-8"
