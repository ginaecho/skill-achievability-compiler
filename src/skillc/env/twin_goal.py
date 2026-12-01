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
from .twin import (POLICY_WORDS, Twin, TwinError, _ancestors, _bounds, _equipment_of,
                   _external_refs, _is_bnode, _is_place, _low, _places_of, _unit)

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

    def why(self, target: int) -> list[str]:
        """The blocking facts, in the order the plan's guards state them."""
        if self.setpoint is None:
            return ["no room or zone temperature set point reaches this room in the graph"]
        out = []
        if not self.writable:
            out.append(f"{self.setpoint} has no BACnet reference, so nothing can be written to it")
        if not self.celsius:
            out.append(f"{self.setpoint} is not recorded in degrees Celsius"
                       + (f" (unit {self.unit})" if self.unit else " (no unit)"))
        if self.low is None or self.high is None:
            out.append(f"{self.setpoint} has no recorded minimum and maximum")
        elif not self.low <= target <= self.high:
            out.append(f"{_deg(target)} is outside the limits of {self.setpoint} "
                       f"({_deg(self.low)} to {_deg(self.high)})")
        for label, lo, hi in self.policies:
            if (lo is not None and target < lo) or (hi is not None and target > hi):
                out.append(f"policy {label} permits "
                           f"{_deg(lo) if lo is not None else 'any'} to "
                           f"{_deg(hi) if hi is not None else 'any'}")
        return out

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


def check_rooms(twin: Twin, target=25) -> dict:
    """Can every room in the graph be set to `target` degrees Celsius?"""
    start = time.perf_counter()
    t = _tenths(target)
    plans: dict = {r: [] for r in rooms(twin)}
    for sp in room_setpoints(twin):
        equipment = _equipment_of(twin, sp)
        places = _places_of(twin, sp, equipment)
        unit = _unit(twin, sp)
        lo, hi = _bounds(twin, sp)
        for room in plans:
            if room not in places:
                continue
            scope = {room, sp, *equipment, *_ancestors(twin, room)}
            plans[room].append(Plan(
                setpoint=twin.label(sp), path=places[room],
                writable=bool(_external_refs(twin, sp)[0]),
                celsius=unit is not None and any(w in _low(unit)
                                                 for w in ("deg_c", "degc", "celsius")),
                unit=twin.label(unit) if unit is not None else "",
                low=_number(lo), high=_number(hi),
                policies=[(twin.label(p), a, b) for p, a, b in _policy_range(twin, scope)]))
    names, results = _Names(), []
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
    if not results:
        raise TwinError("no rooms in the building graph")
    ce = _document(f"Set every room to {_deg(t)} degC", t,
                   [(r.room, r.best) for r in results], names)
    verdict, v = _decide(ce)
    ok = sum(r.best.verdict == "ACHIEVABLE" for r in results)
    return {"schema": GOAL_SCHEMA, "graph": twin.source, "target": t / SCALE, "unit": "degC",
            "verdict": verdict, "reason": v.reason, "detail": v.detail, "coverage": v.coverage,
            "rooms": [r.as_dict(t) for r in results], "reachable": ok, "total": len(results),
            "ce": ce, "ms": round((time.perf_counter() - start) * 1000, 1)}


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
