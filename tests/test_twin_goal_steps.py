"""The exploration steps of the goal "every room at one temperature" (check_rooms(steps=True))."""
from pathlib import Path

import pytest

pytest.importorskip("rdflib")

from skillc.env.twin import load_twin  # noqa: E402
from skillc.env.twin_goal import CHECKS, check_rooms, explore_rooms  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "building-twin"
GRAPHS = ("rooms-25.trig", "campus-building.trig", "demo-building.trig", "campus-sketch.txt")


def explore(name, target):
    doc = explore_rooms(load_twin(EXAMPLES / name), target)
    return doc, {r["room"]: r for r in doc["rooms"]}


def kinds(room):
    return [s["step"] for s in room["steps"]]


def test_the_plain_result_is_unchanged_by_the_trace():
    twin = load_twin(EXAMPLES / "rooms-25.trig")
    plain, traced = check_rooms(twin, 25), check_rooms(twin, 25, steps=True)
    extra = {"steps", "checks", "short", "fix"}
    for a, b in zip(plain["rooms"], traced["rooms"]):
        assert set(b) - set(a) == extra and "steps" not in a
        assert {k: v for k, v in b.items() if k not in extra} == a
    assert (plain["verdict"], plain["reachable"]) == (traced["verdict"], traced["reachable"])


def test_the_lab_walk_from_the_air_handler_to_the_verdict():
    _doc, by = explore("rooms-25.trig", 25)
    lab = by["ex:lab"]
    assert kinds(lab) == ["start", "place", "hop", "hop", "hop", "setpoint",
                          *["check"] * 6, "decide", "verdict"]
    hops = [s for s in lab["steps"] if s["step"] == "hop"]
    assert [(h["from"]["id"], h["to"]["id"]) for h in hops] == [
        ("ex:ahu1", "ex:vav_lab"), ("ex:vav_lab", "ex:zone_lab"), ("ex:zone_lab", "ex:lab")]
    assert [(h["from"]["kind"], h["to"]["kind"]) for h in hops] == [
        ("ahu", "vav"), ("vav", "zone"), ("zone", "room")]
    sp = next(s for s in lab["steps"] if s["step"] == "setpoint")
    assert sp["node"] == {"id": "ex:sp_lab", "kind": "setpoint"} and sp["on"]["id"] == "ex:vav_lab"
    checks = [s for s in lab["steps"] if s["step"] == "check"]
    assert [c["check"] for c in checks] == list(CHECKS)
    assert [c["ok"] for c in checks] == [True, True, True, True, False, True]
    bad = checks[4]
    assert bad["facts"] == ["limits 18 to 22: 25 is outside"] and bad["blame"] == "ex:sp_lab"
    assert bad["text"] == lab["why"][0]
    assert lab["steps"][-2]["verdict"] == lab["steps"][-1]["verdict"] == "IMPOSSIBLE"
    assert lab["short"] == "outside 18 to 22" and "18 to 22" in lab["fix"][0]


def test_each_annex_room_fails_its_own_check():
    _doc, by = explore("rooms-25.trig", 25)
    failed = {k: [(c["check"], c["blame"]) for c in r["checks"] if c["ok"] is False]
              for k, r in by.items()}
    assert failed == {
        "ex:office_a": [], "ex:office_b": [],
        "ex:lab": [("range", "ex:sp_lab")],
        "ex:library": [("policy", "ex:policy_quiet")],
        "ex:meeting": [("writable", "ex:sp_meeting")],
        "ex:kitchen": [("limits", "ex:sp_kitchen")],
        "ex:archive": [("reaches", "ex:vav_archive")],      # its VAV has no set point
        "ex:storage": [("reaches", "ex:storage")],          # nothing feeds it
    }
    kitchen = {c["check"]: c for c in by["ex:kitchen"]["checks"]}
    assert kitchen["range"]["ok"] is None                   # no limits: nothing to compare
    archive_hops = [(s["from"]["id"], s["to"]["id"]) for s in by["ex:archive"]["steps"]
                    if s["step"] == "hop"]
    assert archive_hops == [("ex:ahu1", "ex:vav_archive"), ("ex:vav_archive", "ex:zone_archive"),
                            ("ex:zone_archive", "ex:archive")]
    storage_hop = next(s for s in by["ex:storage"]["steps"] if s["step"] == "hop")
    assert storage_hop["from"] is None and "nothing feeds" in storage_hop["text"]


def test_the_target_changes_only_the_comparisons():
    _doc, by = explore("rooms-25.trig", 21)
    lab = {c["check"]: c for c in by["ex:lab"]["checks"]}
    assert lab["range"]["ok"] is True and lab["range"]["facts"] == ["limits 18 to 22: 21 is inside"]
    assert by["ex:lab"]["short"] == "21 degC ok" and by["ex:lab"]["fix"] == []


@pytest.mark.parametrize("name", GRAPHS)
@pytest.mark.parametrize("target", (18, 22, 25))
def test_every_room_has_steps_and_every_blocked_room_a_failed_check(name, target):
    doc, by = explore(name, target)
    for room, r in by.items():
        assert r["steps"][0]["step"] == "start" and r["steps"][-1]["step"] == "verdict"
        assert r["steps"][-1]["verdict"] == r["verdict"]
        failed = [c for c in r["checks"] if c["ok"] is False]
        assert [c["text"] for c in failed] == r["why"], (name, room)
        if r["verdict"] != "ACHIEVABLE":
            assert failed and all(c["text"] and c["short"] for c in failed)
            assert r["fix"]
        decided = [s for s in r["steps"] if s["step"] == "decide"]
        assert len(decided) == max(1, len(r["tried"]))
        for s in r["steps"]:
            assert s["text"]
            if s["step"] == "hop" and s["from"] is not None:
                assert s["from"]["kind"] != "other" and s["to"]["kind"] != "other"
