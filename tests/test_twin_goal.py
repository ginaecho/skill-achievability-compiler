"""The goal "every room at one temperature" over a building graph (skillc twin rooms)."""
from pathlib import Path

import pytest

pytest.importorskip("rdflib")

from skillc.cli import main  # noqa: E402
from skillc.env.twin import TwinError, load_twin  # noqa: E402
from skillc.env.twin_goal import check_rooms  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "building-twin"


def rooms(name, target):
    doc = check_rooms(load_twin(EXAMPLES / name), target)
    return doc, {r["room"]: r for r in doc["rooms"]}


def test_annex_at_25_reaches_only_the_offices():
    doc, by = rooms("rooms-25.trig", 25)
    assert (doc["verdict"], doc["reachable"], doc["total"]) == ("IMPOSSIBLE", 2, 8)
    assert {k for k, r in by.items() if r["verdict"] == "ACHIEVABLE"} == {"ex:office_a", "ex:office_b"}
    assert "no room or zone temperature set point" in by["ex:storage"]["why"][0]
    assert "no room or zone temperature set point" in by["ex:archive"]["why"][0]
    assert "no BACnet reference" in by["ex:meeting"]["why"][0]
    assert "no recorded minimum and maximum" in by["ex:kitchen"]["why"][0]
    assert "outside the limits" in by["ex:lab"]["why"][0] and by["ex:lab"]["accepts"] == [18, 22]
    assert "policy ex:policy_quiet" in by["ex:library"]["why"][0]
    assert by["ex:library"]["accepts"] == [18, 24]


def test_the_checker_compares_the_numbers():
    # the same graph and the same facts: only the target in the document changes
    _doc, by = rooms("rooms-25.trig", 21)
    assert by["ex:lab"]["verdict"] == by["ex:library"]["verdict"] == "ACHIEVABLE"
    assert by["ex:meeting"]["verdict"] == by["ex:storage"]["verdict"] == "IMPOSSIBLE"
    _doc, by = rooms("rooms-25.trig", 24.5)
    assert by["ex:library"]["verdict"] == "IMPOSSIBLE" and by["ex:office_a"]["verdict"] == "ACHIEVABLE"


def test_a_room_with_no_blocking_fact_is_never_impossible_and_the_reverse():
    for name in ("rooms-25.trig", "campus-building.trig", "demo-building.trig", "campus-sketch.txt"):
        for target in (15, 21, 25, 30):
            doc, by = rooms(name, target)
            for r in by.values():
                assert (r["verdict"] == "ACHIEVABLE") == (not r["why"]), (name, target, r)
            assert (doc["verdict"] == "ACHIEVABLE") == (doc["reachable"] == doc["total"])


def test_campus_at_25():
    doc, by = rooms("campus-building.trig", 25)
    assert (doc["reachable"], doc["total"]) == (4, 18)
    assert by["ex:room111"]["why"] == ["policy ex:policy_office_hours permits 18 to 24"]


def test_whole_building_can_be_achievable(tmp_path):
    text = (EXAMPLES / "rooms-25.trig").read_text(encoding="utf-8")
    start, end = text.index("  # Lab:"), text.index("}", text.index("ex:storage"))
    graph = tmp_path / "offices.trig"
    graph.write_text(text[:start] + text[end:], encoding="utf-8")
    doc = check_rooms(load_twin(graph), 25)
    assert (doc["verdict"], doc["reachable"], doc["total"]) == ("ACHIEVABLE", 2, 2)


def test_target_precision_is_refused():
    with pytest.raises(TwinError):
        check_rooms(load_twin(EXAMPLES / "rooms-25.trig"), 25.25)


def test_cli(capsys):
    assert main(["twin", "rooms", str(EXAMPLES / "rooms-25.trig"), "--to", "25"]) == 1
    out = capsys.readouterr().out
    assert "IMPOSSIBLE: 2 of 8 rooms" in out and "ex:office_a: ACHIEVABLE through ex:sp_office" in out
