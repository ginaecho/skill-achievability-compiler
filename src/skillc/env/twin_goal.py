"""A goal over a whole building graph: bring every room to one temperature.

    skillc twin rooms examples/building-twin/rooms-25.trig --to 25

The scenarios in `twin.py` ask whether the evidence for one change is on record. This asks
whether a stated goal can be reached from the graph: "every room at 25 degC". For each room
the graph is read for the set points that control it (the same walk as the set-point
verifier), and for each set point: is there a BACnet reference to write through, is it in
degrees Celsius, are its limits recorded, and which operating policy covers the room.

Those facts become one Controlled English document. The numbers (the target, the limits, the
policy range) are written as numbers, so the checker, not this module, compares them. A room
is reached when the checker finds its plan achievable; the building goal is the conjunction.

Nothing is sent to a device. A verdict says what the graph supports, not what the building
would do.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from ..checker import check
from ..frontend.ce import compile_ce
from .twin import (EQUIP_WORDS, POLICY_WORDS, Twin, TwinError, _ancestors, _bounds,
                   _equipment_of, _external_refs, _is_bnode, _is_place, _is_point, _low,
                   _places_of, _unit, _walk)

GOAL_SCHEMA = "skillc.twin-goal/1"
SCALE = 10          # CE numbers are integers: temperatures are written in tenths of a degree


def _tenths(value) -> int:
    scaled = float(value) * SCALE
    if abs(scaled - round(scaled)) > 1e-6:
        raise TwinError(f"{value} has more than one decimal place")
    return round(scaled)


def _deg(tenths: int) -> str:
    return f"{tenths / SCALE:g}"


def _number(values):
    for _pred, v in values:
        try:
            return _tenths(str(v))
        except (TypeError, ValueError, TwinError):
            continue
    return None


def rooms(twin: Twin) -> list:
    return sorted((s for s in set(twin.graph.subjects())
                   if not _is_bnode(s) and _is_place(twin, s) and twin.is_a(s, ("room",))),
                  key=twin.label)


def room_setpoints(twin: Twin) -> list:
    """Set points that set the temperature of a room or zone (not supply air or water)."""
    out = []
    for s in set(twin.graph.subjects()):
        if _is_bnode(s):
            continue
        types = twin.types(s)
        if any("setpoint" in t and "temperature" in t and "limit" not in t
               and ("zone" in t or "room" in t) for t in types):
            out.append(s)
    return sorted(out, key=twin.label)


def _policy_range(twin: Twin, scope) -> list[tuple]:
    """(policy, low, high) for every policy attached to a node in scope; None = not stated."""
    found = set()
    for node in scope:
        found.update(v for _p, v in twin.props(
            node, lambda p: any(w in p for w in POLICY_WORDS)) if (v, None, None) in twin.graph)
        found.update(s for s in twin.graph.subjects(None, node)
                     if twin.is_a(s, ("policy", "operatinghours")))
    out = []
    for pol in sorted(found, key=twin.label):
        lo = _number(twin.props(pol, lambda p: "min" in p and "setpoint" in p))
        hi = _number(twin.props(pol, lambda p: "max" in p and "setpoint" in p))
        if lo is not None or hi is not None:
            out.append((pol, lo, hi))
    return out


NO_SETPOINT = "no room or zone temperature set point reaches this room in the graph"
CHECKS = ("reaches", "writable", "unit", "limits", "range", "policy")


def _check(key: str, ok, text: str, facts=(), short: str = "", blame: str | None = None,
           fix: str = "") -> dict:
    """One check of a plan: ok is True (passes), False (blocks) or None (not decided)."""
    return {"check": key, "ok": ok, "text": text, "facts": list(facts), "short": short,
            "blame": blame, "fix": fix}


@dataclass
class Plan:
    """One way to bring one room to the target: through one set point."""
    setpoint: str | None
    path: str = ""
    writable: bool = False
    celsius: bool = False
    unit: str = ""
    low: int | None = None
    high: int | None = None
    policies: list = field(default_factory=list)     # (label, low, high)
    verdict: str = "IMPOSSIBLE"
    reason: str = ""
    ce: str = ""
    bacnet: str = ""                                  # the BACnet object identifier, if any
    on: str = ""                                      # the equipment the set point is a point of

    def checks(self, target: int) -> list[dict]:
        """Every check of the plan, in the order its guards state them, passing or not. The
        failing checks' sentences are `why()`."""
        sp = self.setpoint
        if sp is None:
            return [_check("reaches", False, NO_SETPOINT, short="no set point",
                           fix="give the room a zone temperature set point")]
        t = _deg(target)
        out = [_check("reaches", True, f"{sp} reaches the room", [self.path], "reaches")]
        if self.writable:
            out.append(_check("writable", True, f"{sp} has a BACnet reference, so it can be "
                              "written", [f"BACnet {self.bacnet}" if self.bacnet
                                          else "BACnet reference on record"], "writable"))
        else:
            out.append(_check("writable", False, f"{sp} has no BACnet reference, so nothing can "
                              "be written to it", ["no BACnet reference on record"],
                              "not writable", sp, f"add a BACnet reference to {sp}"))
        unit = f"unit {self.unit}" if self.unit else "no unit on record"
        if self.celsius:
            out.append(_check("unit", True, f"{sp} is recorded in degrees Celsius", [unit], "degC"))
        else:
            out.append(_check("unit", False, f"{sp} is not recorded in degrees Celsius"
                              + (f" (unit {self.unit})" if self.unit else " (no unit)"), [unit],
                              "not in degC", sp, f"record {sp} in degrees Celsius"))
        lo, hi = self.low, self.high
        if lo is None or hi is None:
            out.append(_check("limits", False, f"{sp} has no recorded minimum and maximum",
                              [f"minimum {_deg(lo) if lo is not None else 'not recorded'}, "
                               f"maximum {_deg(hi) if hi is not None else 'not recorded'}"],
                              "no limits", sp, f"record the minimum and maximum of {sp}"))
            out.append(_check("range", None, f"{t} cannot be compared with limits that are not "
                              "recorded", [], "not compared"))
        else:
            rng = f"{_deg(lo)} to {_deg(hi)}"
            out.append(_check("limits", True, f"{sp} records its limits", [f"limits {rng}"],
                              "limits"))
            if lo <= target <= hi:
                out.append(_check("range", True, f"{t} is inside the limits of {sp} ({rng})",
                                  [f"limits {rng}: {t} is inside"], "inside"))
            else:
                out.append(_check("range", False, f"{t} is outside the limits of {sp} ({rng})",
                                  [f"limits {rng}: {t} is outside"], f"outside {rng}", sp,
                                  f"choose a target from {rng}, or widen the limits of {sp}"))
        if not self.policies:
            out.append(_check("policy", True, "no operating policy covers the room",
                              ["no policy found on the room, its zone or its equipment"],
                              "no policy"))
        for label, plo, phi in self.policies:
            rng = (f"{_deg(plo) if plo is not None else 'any'} to "
                   f"{_deg(phi) if phi is not None else 'any'}")
            bad = (plo is not None and target < plo) or (phi is not None and target > phi)
            if bad:
                out.append(_check("policy", False, f"policy {label} permits {rng}",
                                  [f"policy {rng}: {t} is outside"], f"policy {rng}", label,
                                  f"choose a target from {rng}, or change {label}"))
            else:
                out.append(_check("policy", True, f"policy {label} permits {rng}, which "
                                  f"includes {t}", [f"policy {rng}: {t} is inside"], "policy ok"))
        return out

    def why(self, target: int) -> list[str]:
        """The blocking facts, in the order the plan's guards state them."""
        return [c["text"] for c in self.checks(target) if c["ok"] is False]

    def accepts(self) -> tuple | None:
        """The range this plan could be set to, when it is writable and its limits are known."""
        if self.setpoint is None or not (self.writable and self.celsius) \
                or self.low is None or self.high is None:
            return None
        lo = max([self.low] + [p[1] for p in self.policies if p[1] is not None])
        hi = min([self.high] + [p[2] for p in self.policies if p[2] is not None])
        return (lo, hi) if lo <= hi else None


@dataclass
class RoomGoal:
    room: str
    plans: list

    @property
    def best(self) -> Plan:
        return next((p for p in self.plans if p.verdict == "ACHIEVABLE"), self.plans[0])

    def as_dict(self, target: int) -> dict:
        b, rng = self.best, self.best.accepts()
        return {"room": self.room, "verdict": b.verdict, "reason": b.reason,
                "setpoint": b.setpoint, "path": b.path,
                "why": [] if b.verdict == "ACHIEVABLE" else b.why(target),
                "accepts": [rng[0] / SCALE, rng[1] / SCALE] if rng else None,
                "policies": [p[0] for p in b.policies],
                "tried": [p.setpoint for p in self.plans if p.setpoint], "ce": b.ce}


class _Names:
    """CE identifiers for graph entities: the local name, made unique."""

    def __init__(self):
        self.by_label, self.used = {}, set()

    def __call__(self, label: str) -> str:
        if label not in self.by_label:
            base = re.sub(r"\W+", "_", label.split(":")[-1]).strip("_").lower() or "n"
            name, n = base, 1
            while name in self.used:
                n += 1
                name = f"{base}_{n}"
            self.used.add(name)
            self.by_label[label] = name
        return self.by_label[label]


def _document(title: str, target: int, items: list[tuple[str, Plan]], names: _Names) -> str:
    """The plans as one CE document: write each set point, then confirm each room."""
    tools, true, numeric, steps, goals, written = [], [], [f"`target` == {target}"], [], [], set()
    for room, plan in items:
        r = names(room)
        goals.append(f"`{r}_at_target`")
        if plan.setpoint is None:
            tools.append(f"Tool `confirm_{r}` (owner `operator`): requires `{r}_has_setpoint`; "
                         f"adds `{r}_at_target`.")
            steps.append(f"  - `operator` uses `confirm_{r}`.")
            continue
        s = names(plan.setpoint)
        if s not in written:
            written.add(s)
            guard = [f"`{s}_writable`", f"`{s}_in_celsius`", f"`{s}_limits_recorded`"]
            true += [f"`{s}_writable`"] * plan.writable + [f"`{s}_in_celsius`"] * plan.celsius
            if plan.low is not None and plan.high is not None:
                true.append(f"`{s}_limits_recorded`")
                numeric += [f"`{s}_min` == {plan.low}", f"`{s}_max` == {plan.high}"]
                guard += [f"`{s}_min` <= `target`", f"`target` <= `{s}_max`"]
            tools.append(f"Tool `write_{s}` (owner `operator`): requires all of ("
                         + ", ".join(guard) + f"); adds `{s}_at_target`.")
            steps.append(f"  - `operator` uses `write_{s}`.")
        guard = [f"`{s}_at_target`"]
        for label, lo, hi in plan.policies:
            p = names(label)
            if lo is not None:
                numeric.append(f"`{p}_min` == {lo}")
                guard.append(f"`{p}_min` <= `target`")
            if hi is not None:
                numeric.append(f"`{p}_max` == {hi}")
                guard.append(f"`target` <= `{p}_max`")
        tools.append(f"Tool `confirm_{r}` (owner `operator`): requires all of ("
                     + ", ".join(guard) + f"); adds `{r}_at_target`.")
        steps.append(f"  - `operator` uses `confirm_{r}`.")
    return "\n".join([
        f"# {title}",
        f"# Temperatures are in tenths of a degree Celsius: {target} is {_deg(target)} degC.",
        "Skill `rooms-to-target`.", "Roles: `operator`.", *tools,
        "Initially true: " + (", ".join(dict.fromkeys(true)) or "none") + ".",
        *[f"Initially: {c}." for c in dict.fromkeys(numeric)],
        "Goal: all of (" + ", ".join(goals) + ").",
        "Protocol:", *steps, ""])


def _decide(ce: str):
    v = check(compile_ce(ce))
    return ("UNKNOWN" if v.unknown else "ACHIEVABLE" if v.achievable else "IMPOSSIBLE"), v


def _bacnet_id(refs) -> str:
    for _pred, _v, fields in refs:
        for key, values in fields.items():
            if "identifier" in key.lower() and values:
                return str(values[0])
    return ""


# ---------------------------------------------------------------- the exploration, step by step
#
# check_rooms(..., steps=True) records, per room, the steps this module takes: where the room
# sits, how air reaches it, each set point tried, each check of that set point with the facts it
# read, and the checker's decision. The steps are read from the same walks and the same Plan the
# verdict comes from; nothing is decided twice.

def node_kind(twin: Twin, n) -> str:
    """A drawing kind for a graph node: room, zone, floor, building, ahu, vav, equipment,
    setpoint, point, policy, schedule or other."""
    if twin.is_a(n, ("policy", "operatinghours")):
        return "policy"
    if twin.is_a(n, ("schedule",)):
        return "schedule"
    if _is_point(twin, n):
        types = twin.types(n)
        return "setpoint" if any("setpoint" in t and "temperature" in t for t in types) \
            else "point"
    if _is_place(twin, n):
        if twin.is_a(n, ("room",)):
            return "room"
        if twin.is_a(n, ("floor", "storey")):
            return "floor"
        if twin.is_a(n, ("building", "site", "campus")):
            return "building"
        return "zone"
    if twin.is_a(n, ("ahu", "airhandl")):
        return "ahu"
    if twin.is_a(n, ("vav", "terminal")):
        return "vav"
    if twin.is_a(n, EQUIP_WORDS):
        return "equipment"
    return "other"


def _words(pred: str) -> str:
    """hasPart -> has part; isPartOf -> is part of."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", pred).lower()


def _hops(path: str) -> list[tuple[str, str, str, bool]]:
    """A `_walk` path text as (from, predicate, to, stated_as_inverse) in walk order."""
    parts = path.split(" ")
    return [(parts[i], parts[i + 1][2:], parts[i + 2], parts[i + 1].startswith("<-"))
            for i in range(0, len(parts) - 2, 2)]


def _hop_step(twin: Twin, index: dict, upper: str, lower: str, pred: str, stated_from: str,
              note: str = "") -> dict:
    """One link of the supply path, from the upper node (air or containment comes from it)
    to the lower one. `stated_from` is the subject of the triple as the graph states it."""
    other = lower if stated_from == upper else upper
    text = f"{stated_from} {_words(pred)} {other}"
    return {"step": "hop", "from": _ref(twin, index, upper), "to": _ref(twin, index, lower),
            "rel": pred, "text": text + (f" ({note})" if note else "")}


def _ref(twin: Twin, index: dict, label: str) -> dict:
    node = index.get(label)
    return {"id": label, "kind": node_kind(twin, node) if node is not None else "other"}


def _down(walk_path: str) -> list[tuple[str, str, str, str]]:
    """A walk from a lower node upward, as top-down links (upper, lower, pred, subject)."""
    out = []
    for a, pred, b, inverse in reversed(_hops(walk_path)):
        # walking a -> b; the triple is (b pred a) when stated as inverse, else (a pred b)
        out.append((b, a, pred, b if inverse else a))
    return out


def _supply(twin: Twin, room, best: Plan, index: dict) -> tuple[list, str | None]:
    """The hops from the air handler down to the room, and the nearest equipment that feeds
    the room or a place it is in (None when nothing does)."""
    label = twin.label(room)
    if best.setpoint is not None and best.path:
        down = [(a, b, pred, b if inverse else a) for a, pred, b, inverse in _hops(best.path)]
        first = index.get(down[0][0]) if down else None
        up = _walk(twin, first, "feeds", "backward", lambda n: not _is_place(twin, n)) \
            if first is not None else {}
        top = max(up.values(), key=len, default="")
        steps = [_hop_step(twin, index, *h, note="where its air comes from")
                 for h in _down(top)] if top else []
        steps += [_hop_step(twin, index, *h) for h in down]
        return steps, best.on or None
    # no set point reaches the room: show how air reaches it anyway, from the nearest place
    for place, path in [(room, label), *_ancestors(twin, room).items()]:
        if not _is_place(twin, place):
            continue
        fed = _walk(twin, place, "feeds", "backward", lambda n: not _is_place(twin, n))
        if not fed:
            continue
        top = max(fed.values(), key=len)
        links = _down(top) + _down(path)
        nearest = min(fed.items(), key=lambda kv: len(kv[1]))[0]
        return [_hop_step(twin, index, *h) for h in links], twin.label(nearest)
    return [], None


def _room_steps(twin: Twin, room, goal: RoomGoal, target: int, index: dict,
                n_setpoints: int) -> tuple[list, Plan, list]:
    """The ordered steps for one room, and the checks of its best plan."""
    label, best = goal.room, goal.best
    steps = [{"step": "start", "node": _ref(twin, index, label),
              "text": f"{label}: which set point controls its temperature?"}]
    places = [n for n in _ancestors(twin, room) if _is_place(twin, n)]
    steps.append({"step": "place", "node": _ref(twin, index, label),
                  "nodes": [_ref(twin, index, twin.label(n)) for n in places],
                  "text": (f"{label} is in " + ", then ".join(twin.label(n) for n in places))
                  if places else f"{label} is in no zone or floor in the graph"})
    hops, feeder = _supply(twin, room, best, index)
    steps += hops
    if not hops:
        steps.append({"step": "hop", "from": None, "to": _ref(twin, index, label), "rel": "",
                      "text": f"nothing feeds {label} or a place it is in"})
    final = []
    for plan in goal.plans:
        checks = plan.checks(target)
        if plan.setpoint is None:
            sp_points = []
            if feeder is not None and index.get(feeder) is not None:
                sp_points = [twin.label(p) for p, _q, _i in
                             twin.related(index[feeder], "point_of", "backward")
                             if twin.label(p) in {twin.label(s) for s in room_setpoints(twin)}]
            c = checks[0]
            c["facts"] = [f"{n_setpoints} room or zone temperature set point"
                          f"{'' if n_setpoints == 1 else 's'} in the graph; none reaches {label}"]
            if feeder is not None and not sp_points:
                c["facts"].append(f"{feeder} feeds it but has no temperature set point")
                c["blame"], c["fix"] = feeder, f"give {feeder} a zone temperature set point"
            elif feeder is None:
                c["facts"].append(f"no equipment feeds {label} or a zone it is in")
                c["blame"] = label
                c["fix"] = f"put {label} in a zone fed by equipment with a set point"
            steps.append({"step": "setpoint", "node": None,
                          "text": f"Look for a set point that reaches {label}: none found"})
        else:
            sp = plan.setpoint
            steps.append({"step": "setpoint", "node": _ref(twin, index, sp),
                          "on": _ref(twin, index, plan.on) if plan.on else None,
                          "text": f"Try set point {sp}" + (f", a point of {plan.on}"
                                                           if plan.on else ""),
                          "facts": [f for f in (
                              f"limits {_deg(plan.low)} to {_deg(plan.high)}"
                              if plan.low is not None and plan.high is not None else "",
                              f"unit {plan.unit}" if plan.unit else "",
                              f"BACnet {plan.bacnet}" if plan.bacnet else "") if f]})
        for c in checks:
            steps.append({"step": "check", "setpoint": plan.setpoint, **c})
        steps.append({"step": "decide", "setpoint": plan.setpoint, "verdict": plan.verdict,
                      "reason": plan.reason,
                      "text": "The checker reads the Controlled English pack"
                              + (f" for {plan.setpoint}" if plan.setpoint else "")
                              + f": {plan.verdict}"})
        if plan is best:
            final = checks
    steps.append({"step": "verdict", "node": _ref(twin, index, label), "verdict": best.verdict,
                  "text": f"{label} can be set to {_deg(target)} degC"
                          + (f" through {best.setpoint}" if best.setpoint else "")
                  if best.verdict == "ACHIEVABLE"
                  else f"{label} cannot be set to {_deg(target)} degC"})
    return steps, best, final


def check_rooms(twin: Twin, target=25, steps: bool = False) -> dict:
    """Can every room in the graph be set to `target` degrees Celsius? With `steps`, each room
    also carries `steps` (the exploration in order), `checks` (its best plan's checks),
    `short` (a few words for its verdict) and `fix` (what would have to change)."""
    start = time.perf_counter()
    t = _tenths(target)
    plans: dict = {r: [] for r in rooms(twin)}
    setpoints = room_setpoints(twin)
    for sp in setpoints:
        equipment = _equipment_of(twin, sp)
        places = _places_of(twin, sp, equipment)
        unit = _unit(twin, sp)
        lo, hi = _bounds(twin, sp)
        refs = _external_refs(twin, sp)[0]
        for room in plans:
            if room not in places:
                continue
            scope = {room, sp, *equipment, *_ancestors(twin, room)}
            plans[room].append(Plan(
                setpoint=twin.label(sp), path=places[room],
                writable=bool(refs),
                celsius=unit is not None and any(w in _low(unit)
                                                 for w in ("deg_c", "degc", "celsius")),
                unit=twin.label(unit) if unit is not None else "",
                low=_number(lo), high=_number(hi),
                policies=[(twin.label(p), a, b) for p, a, b in _policy_range(twin, scope)],
                bacnet=_bacnet_id(refs),
                on=next((w for w in places[room].split(" ", 1)[:1]
                         if w != twin.label(sp)), "")))
    names, results, nodes = _Names(), [], []
    for room, options in plans.items():
        label = twin.label(room)
        options = options or [Plan(setpoint=None)]
        for plan in options:
            plan.ce = _document(f"Set {label} to {_deg(t)} degC"
                                + (f" through {plan.setpoint}" if plan.setpoint else ""),
                                t, [(label, plan)], names)
            plan.verdict, v = _decide(plan.ce)
            plan.reason = v.reason
        results.append(RoomGoal(label, options))
        nodes.append(room)
    if not results:
        raise TwinError("no rooms in the building graph")
    ce = _document(f"Set every room to {_deg(t)} degC", t,
                   [(r.room, r.best) for r in results], names)
    verdict, v = _decide(ce)
    ok = sum(r.best.verdict == "ACHIEVABLE" for r in results)
    out_rooms = [r.as_dict(t) for r in results]
    if steps:
        index = {twin.label(n): n for n in set(twin.graph.subjects()) | set(twin.graph.objects())
                 if not _is_bnode(n)}
        for room, goal, d in zip(nodes, results, out_rooms, strict=True):
            d["steps"], best, checks = _room_steps(twin, room, goal, t, index, len(setpoints))
            failed = [c for c in checks if c["ok"] is False]
            d["checks"] = checks
            d["short"] = failed[0]["short"] if failed else f"{_deg(t)} degC ok"
            d["fix"] = [c["fix"] for c in failed if c["fix"]]
    return {"schema": GOAL_SCHEMA, "graph": twin.source, "target": t / SCALE, "unit": "degC",
            "verdict": verdict, "reason": v.reason, "detail": v.detail, "coverage": v.coverage,
            "rooms": out_rooms, "reachable": ok, "total": len(results),
            "ce": ce, "ms": round((time.perf_counter() - start) * 1000, 1)}


def explore_rooms(twin: Twin, target=25) -> dict:
    """check_rooms with the exploration steps of every room (see `_room_steps`)."""
    return check_rooms(twin, target, steps=True)


def rooms_report(doc: dict) -> str:
    out = [f"Goal: every room at {doc['target']:g} {doc['unit']}",
           f"{doc['verdict']}: {doc['reachable']} of {doc['total']} rooms can be set "
           f"(checker: {doc['reason']})", ""]
    for r in doc["rooms"]:
        via = f" through {r['setpoint']}" if r["setpoint"] and r["verdict"] == "ACHIEVABLE" else ""
        out.append(f"{r['room']}: {r['verdict']}{via}")
        out += [f"    {line}" for line in r["why"]]
        if r["accepts"] and r["verdict"] != "ACHIEVABLE":
            out.append(f"    it could be set between {r['accepts'][0]:g} and {r['accepts'][1]:g}")
    return "\n".join(out) + "\n"
