"""The Building act: a bundled building graph, drawn as a map, and skillc's exploration of the
goal "set every room to N degrees C", room by room.

    GET /api/building?graph=<id>&target=<number>
    GET /building/campus-sketch.svg            the original hand drawing, unmodified

Everything the page shows is computed here at request time by skillc itself:
`skillc.env.twin.load_twin` reads the graph (a .trig file or a typed sketch),
`skillc.env.twin_goal.check_rooms(..., steps=True)` walks it, checks each set point and asks the
checker for a verdict per room. This module only arranges the graph for drawing (floors, air
handlers, VAV boxes, zones, rooms) and orders the rooms floor by floor. No model is called.

The graph is chosen from a fixed list of bundled buildings; a path is never read.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import parse_qs

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EXAMPLES = ROOT / "examples" / "building-twin"
SKETCH_SVG = EXAMPLES / "campus-sketch.svg"
SKETCH_PATH = "/building/campus-sketch.svg"

BUILDINGS = {
    "annex": {"title": "Annex (8 rooms)", "file": "rooms-25.trig", "target": 25,
              "about": "One floor, one air handler, six VAV boxes and eight rooms; each room "
                       "that fails, fails in its own way."},
    "sketch": {"title": "Campus sketch (4 rooms)", "file": "campus-sketch.txt", "target": 22,
               "about": "A whiteboard drawing, typed as a few lines of text and read by "
                        "skillc's sketch reader (no model).", "sketch": SKETCH_PATH},
    "hq": {"title": "HQ (18 rooms)", "file": "campus-building.trig", "target": 22,
           "about": "Three floors, three air handlers, nine VAV boxes, eighteen rooms, with "
                    "schedules and an operating policy."},
}
DEFAULT = "annex"
TARGET_MIN, TARGET_MAX = 10, 35
ROUTE = "/api/building"


class Unavailable(RuntimeError):
    """The Building act cannot run here (rdflib is not installed)."""


def buildings() -> list[dict]:
    return [{"id": k, "title": v["title"], "file": v["file"], "target": v["target"]}
            for k, v in BUILDINGS.items()]


def parse_request(query: str) -> tuple[str, float]:
    """The graph id and target of a query string; ValueError on anything else."""
    q = parse_qs(query, max_num_fields=4)
    graph = (q.get("graph") or [DEFAULT])[0]
    if graph not in BUILDINGS:
        raise ValueError("unknown building; choose one of " + ", ".join(BUILDINGS))
    raw = (q.get("target") or [str(BUILDINGS[graph]["target"])])[0]
    if not re.fullmatch(r"-?\d{1,3}(\.\d)?", raw.strip()):
        raise ValueError("the target is a temperature in degrees C with at most one decimal")
    target = float(raw)
    if not TARGET_MIN <= target <= TARGET_MAX:
        raise ValueError(f"the target must be between {TARGET_MIN} and {TARGET_MAX} degrees C")
    return graph, target


# ---------------------------------------------------------------- the map

def _name(twin, n) -> str:
    """What a viewer reads on the map: the node's rdfs:label, else its local name."""
    from rdflib import RDFS
    from skillc.env.twin import local
    lab = next(iter(twin.graph.objects(n, RDFS.label)), None)
    return str(lab) if lab is not None else local(n)


def _sorted(twin, nodes):
    return sorted(set(nodes), key=lambda n: _natural(twin.label(n)))


def _natural(text: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", text)]


def building_map(twin, doc: dict) -> dict:
    """Floors as bands; on each, its air handlers and one row per zone: the VAV boxes that feed
    the zone, the zone, the rooms in it. Read from the graph's feeds and part-of links."""
    from skillc.env.twin import (_ancestors, _bounds, _external_refs, _is_bnode, _is_place,
                                 _unit)
    from skillc.env.twin_goal import (_deg, _number, _policy_range, node_kind,
                                      room_setpoints)

    index = {twin.label(n): n for n in set(twin.graph.subjects()) if not _is_bnode(n)}
    room_nodes = [index[r["room"]] for r in doc["rooms"]]
    kind = {}

    def k(n):
        if n not in kind:
            kind[n] = node_kind(twin, n)
        return kind[n]

    def up(n, kinds):
        return [p for p, _q, _i in twin.related(n, "part_of", "forward")
                if _is_place(twin, p) and k(p) in kinds]

    def feeders(n):
        return [e for e, _q, _i in twin.related(n, "feeds", "backward")
                if not _is_place(twin, e)]

    floors: dict = {}                  # floor node (or None) -> {zone node (or None): [rooms]}
    for room in room_nodes:
        zones = up(room, ("zone",))
        zone = _sorted(twin, zones)[0] if zones else None
        anc = _ancestors(twin, room)
        floor = next((a for a in anc if k(a) == "floor"), None)
        floors.setdefault(floor, {}).setdefault(zone, []).append(room)

    nodes, edges, seen = {}, [], set()

    def add(n, **extra):
        if n is None:
            return None
        lab = twin.label(n)
        if lab not in nodes:
            nodes[lab] = {"id": lab, "kind": k(n), "name": _name(twin, n), **extra}
        return lab

    def edge(s, t, p):
        if s and t and (s, t, p) not in seen:
            seen.add((s, t, p))
            edges.append({"s": s, "t": t, "p": p})

    setpoints = set(room_setpoints(twin))
    out_floors, order = [], []
    for floor in sorted(floors, key=lambda f: (f is None, _natural(twin.label(f)) if f else [])):
        fid = add(floor)
        rows, ahus = [], []
        zones = floors[floor]
        for zone in sorted(zones, key=lambda z: (z is None, _natural(twin.label(z)) if z else [])):
            zid = add(zone)
            if zid and fid:
                edge(zid, fid, "isPartOf")
            vavs = _sorted(twin, feeders(zone)) if zone is not None else []
            if zone is None:                       # rooms on the floor in no zone
                vavs = _sorted(twin, [e for r in zones[zone] for e in feeders(r)])
            row_vavs = []
            for vav in vavs:
                points = []
                add(vav)
                for p, _q, _i in twin.related(vav, "point_of", "backward"):
                    if p not in setpoints:
                        continue
                    lo, hi = _bounds(twin, p)
                    lo, hi = _number(lo), _number(hi)
                    unit = _unit(twin, p)
                    pid = add(p, low=None if lo is None else float(_deg(lo)),
                              high=None if hi is None else float(_deg(hi)),
                              unit=twin.label(unit) if unit is not None else "",
                              writable=bool(_external_refs(twin, p)[0]))
                    points.append(pid)
                    edge(add(vav), pid, "hasPoint")
                vid = add(vav)
                nodes[vid]["setpoints"] = sorted(points, key=_natural)
                row_vavs.append(vid)
                edge(vid, zid, "feeds")
                for a in _sorted(twin, feeders(vav)):
                    aid = add(a)
                    edge(aid, vid, "feeds")
                    if aid not in ahus:
                        ahus.append(aid)
            policies = []
            if zone is not None:
                for pol, lo, hi in _policy_range(twin, [zone]):
                    pid = add(pol, low=None if lo is None else float(_deg(lo)),
                              high=None if hi is None else float(_deg(hi)))
                    policies.append(pid)
                    edge(zid, pid, "policy")
            rids = []
            for room in _sorted(twin, zones[zone]):
                rid = add(room)
                rids.append(rid)
                order.append(rid)
                edge(rid, zid or fid, "isPartOf")
            rows.append({"zone": zid, "vavs": row_vavs, "rooms": rids, "policies": policies})
        out_floors.append({"id": fid, "name": nodes[fid]["name"] if fid else "not on a floor",
                           "ahus": sorted(ahus, key=_natural), "rows": rows})
    return {"floors": out_floors, "nodes": list(nodes.values()), "edges": edges, "order": order}


# ---------------------------------------------------------------- judging every block

def room_marks(room: dict) -> list[dict]:
    """What one room's walk says about the blocks it went through: ok for every block on the
    way to a reachable room, bad for the block a failed check blames (and the VAV box holding
    a blamed set point)."""
    hops = [s for s in room["steps"] if s["step"] == "hop" and s["from"]]
    if room["verdict"] == "ACHIEVABLE":
        ids = [h["from"]["id"] for h in hops] + [h["to"]["id"] for h in hops]
        if room["setpoint"]:
            ids.append(room["setpoint"])
        ids += room["policies"]
        return [{"id": i, "state": "ok", "why": f"on the way to {room['room']}, which can be set"}
                for i in dict.fromkeys(ids)]
    marks = []
    owner = {s["node"]["id"]: s["on"]["id"] for s in room["steps"]
             if s["step"] == "setpoint" and s["node"] and s.get("on")}
    for c in room["checks"]:
        if c["ok"] is False and c["blame"]:
            marks.append({"id": c["blame"], "state": "bad", "why": c["text"]})
            if c["blame"] in owner:
                marks.append({"id": owner[c["blame"]], "state": "bad",
                              "why": f"its set point {c['blame']}: {c['short']}"})
    return marks


def judge(rooms: list[dict]) -> dict:
    """The final state of every block: bad if some room's walk blames it, else ok if some
    reachable room's path goes through it, else neutral (absent)."""
    out: dict = {}
    for r in rooms:
        for m in r["marks"]:
            cur = out.get(m["id"])
            if cur is None or (cur["state"] == "ok" and m["state"] == "bad"):
                out[m["id"]] = {"state": m["state"], "why": m["why"]}
    return out


# ---------------------------------------------------------------- the route

def building_view(graph: str, target: float) -> dict:
    """GET /api/building: the map, and every room's exploration, in walk order."""
    try:
        import rdflib  # noqa: F401
    except ImportError as e:
        raise Unavailable("the Building act needs rdflib, which this server does not have") from e
    from skillc.env.twin import load_twin
    from skillc.env.twin_goal import check_rooms
    spec = BUILDINGS[graph]
    start = time.perf_counter()
    twin = load_twin(EXAMPLES / spec["file"])
    doc = check_rooms(twin, target, steps=True)
    drawn = building_map(twin, doc)
    by = {r["room"]: r for r in doc["rooms"]}
    rooms = [by[i] for i in drawn["order"]] + [r for r in doc["rooms"]
                                               if r["room"] not in drawn["order"]]
    for r in rooms:
        r["marks"] = room_marks(r)
    return {"building": {"id": graph, "title": spec["title"], "file": spec["file"],
                         "about": spec["about"], "sketch": spec.get("sketch")},
            "buildings": buildings(), "target": doc["target"], "unit": doc["unit"],
            "verdict": doc["verdict"], "reason": doc["reason"], "reachable": doc["reachable"],
            "total": doc["total"], "ce": doc["ce"], "floors": drawn["floors"],
            "nodes": drawn["nodes"], "edges": drawn["edges"], "rooms": rooms,
            "judged": judge(rooms), "check_ms": doc["ms"],
            "ms": round((time.perf_counter() - start) * 1000, 1), "model_tokens": 0,
            "range": [TARGET_MIN, TARGET_MAX]}


def route(path: str, query: str, lock):
    """(status, body bytes, content type) for a Building act path, or None for another path."""
    import json
    from http import HTTPStatus
    if path == SKETCH_PATH:
        return HTTPStatus.OK, SKETCH_SVG.read_bytes(), "image/svg+xml"
    if path != ROUTE:
        return None
    try:
        graph, target = parse_request(query)
        with lock:
            out, status = building_view(graph, target), HTTPStatus.OK
    except Unavailable as e:
        out, status = {"error": str(e)}, HTTPStatus.SERVICE_UNAVAILABLE
    except ValueError as e:
        out, status = {"error": str(e)}, HTTPStatus.BAD_REQUEST
    return status, json.dumps(out, ensure_ascii=False).encode("utf-8"), \
        "application/json; charset=utf-8"
