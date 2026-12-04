"""demo/skillc-check-and-monitor: the Building act (GET /api/building, building_view.py).

The server runs on the loopback address inside the test sandbox. No model is involved: the
route reads a bundled building graph and asks the checker.
"""
import http.client
import importlib.util
import json
import threading
from pathlib import Path
from urllib.parse import quote

import pytest

pytest.importorskip("rdflib")

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo" / "skillc-check-and-monitor"
SPEC = importlib.util.spec_from_file_location("skillc_check_and_monitor_building", DEMO / "app.py")
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)
bv = app.building_view
HOST = "demo.test"


def serve(monkeypatch, hosted: bool):
    monkeypatch.setattr(app, "HOSTED", hosted)
    monkeypatch.setattr(app, "ALLOWED_HOSTS", {HOST})
    server = app.Server(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def local(monkeypatch):
    server = serve(monkeypatch, False)
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def hosted(monkeypatch):
    server = serve(monkeypatch, True)
    yield server
    server.shutdown()
    server.server_close()


def get(server, path, host="127.0.0.1:8801"):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=60)
    conn.request("GET", path, headers={"Host": host})
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    ctype = resp.headers.get("Content-Type", "")
    return resp.status, (json.loads(raw) if ctype.startswith("application/json") else raw), ctype


@pytest.mark.parametrize("graph", sorted(bv.BUILDINGS))
def test_each_bundled_building_returns_its_map_and_every_rooms_steps(local, graph):
    status, d, _ = get(local, f"/api/building?graph={graph}")
    assert status == 200 and d["building"]["id"] == graph
    assert d["target"] == bv.BUILDINGS[graph]["target"] and d["model_tokens"] == 0
    assert d["nodes"] and d["edges"] and d["floors"]
    ids = {n["id"] for n in d["nodes"]}
    assert all(e["s"] in ids and e["t"] in ids for e in d["edges"])
    drawn = [r for f in d["floors"] for row in f["rows"] for r in row["rooms"]]
    assert sorted(drawn) == sorted(r["room"] for r in d["rooms"]) == sorted(
        n["id"] for n in d["nodes"] if n["kind"] == "room")
    assert [r["room"] for r in d["rooms"]] == drawn            # walked floor by floor, as drawn
    assert len(d["rooms"]) == d["total"]
    for r in d["rooms"]:
        assert r["steps"] and r["steps"][0]["step"] == "start"
        assert r["steps"][-1]["step"] == "verdict" and r["steps"][-1]["verdict"] == r["verdict"]
        if r["verdict"] != "ACHIEVABLE":
            failed = [s for s in r["steps"] if s["step"] == "check" and s["ok"] is False]
            assert failed and all(s["text"] for s in failed)
            assert any(m["state"] == "bad" for m in r["marks"])
        assert r["ce"]
    for node in d["judged"]:
        assert node in ids


def test_annex_at_25_reaches_exactly_the_two_offices(local):
    status, d, _ = get(local, "/api/building?graph=annex&target=25")
    assert status == 200 and (d["verdict"], d["reachable"], d["total"]) == ("IMPOSSIBLE", 2, 8)
    assert {r["room"] for r in d["rooms"] if r["verdict"] == "ACHIEVABLE"} == \
        {"ex:office_a", "ex:office_b"}
    j = d["judged"]
    assert j["ex:ahu1"]["state"] == j["ex:vav_office"]["state"] == j["ex:sp_office"]["state"] == "ok"
    assert j["ex:sp_meeting"]["state"] == j["ex:vav_meeting"]["state"] == "bad"
    assert j["ex:vav_archive"]["state"] == "bad" and j["ex:policy_quiet"]["state"] == "bad"
    vav = next(n for n in d["nodes"] if n["id"] == "ex:vav_lab")
    sp = next(n for n in d["nodes"] if n["id"] == "ex:sp_lab")
    assert vav["kind"] == "vav" and vav["setpoints"] == ["ex:sp_lab"]
    assert (sp["low"], sp["high"], sp["writable"]) == (18.0, 22.0, True)


def test_the_target_is_read_by_the_checker(local):
    d = get(local, "/api/building?graph=annex&target=21")[1]
    assert {r["room"] for r in d["rooms"] if r["verdict"] == "ACHIEVABLE"} == \
        {"ex:office_a", "ex:office_b", "ex:lab", "ex:library"}


@pytest.mark.parametrize("query", [
    "graph=nope", "graph=..%2F..%2Fsrc", "graph=" + quote(str(ROOT / "examples" / "building-twin" /
                                                         "rooms-25.trig")),
    "graph=rooms-25.trig", "graph=%2Fetc%2Fpasswd"])
def test_an_unknown_graph_or_a_path_is_refused(local, query):
    status, out, _ = get(local, "/api/building?" + query)
    assert status == 400 and "unknown building" in out["error"]


@pytest.mark.parametrize("target", ["9", "36", "100", "-5", "abc", "25.25", "1e2", "nan"])
def test_a_target_out_of_range_or_malformed_is_refused(local, target):
    status, out, _ = get(local, f"/api/building?graph=annex&target={quote(target)}")
    assert status == 400 and out["error"]


def test_the_original_sketch_is_served_unmodified(local):
    status, body, ctype = get(local, "/building/campus-sketch.svg")
    assert status == 200 and ctype == "image/svg+xml"
    assert body == (ROOT / "examples" / "building-twin" / "campus-sketch.svg").read_bytes()
    d = get(local, "/api/building?graph=sketch")[1]
    assert d["building"]["sketch"] == "/building/campus-sketch.svg"
    assert get(local, "/api/building?graph=hq")[1]["building"]["sketch"] is None


def test_the_page_scripts_are_served_and_nothing_else_from_static(local):
    status, body, ctype = get(local, "/building.js")
    assert status == 200 and ctype.startswith("text/javascript") and b"SkillcBuilding" in body
    assert get(local, "/building.css")[2].startswith("text/css")
    for bad in ("/../app.py", "/static/index.html", "/%2e%2e/app.py", "/app.py", "/x/y.js"):
        assert get(local, bad)[0] == 404


def test_hosted_host_check_applies(hosted):
    assert get(hosted, "/api/building?graph=annex", host=HOST)[0] == 200
    for other in ("evil.test", "127.0.0.1", ""):
        status, out, _ = get(hosted, "/api/building?graph=annex", host=other)
        assert status == 403 and out["error"] == "this host name is not served"
        assert get(hosted, "/building/campus-sketch.svg", host=other)[0] == 403


def test_local_host_check_applies(local):
    status, out, _ = get(local, "/api/building?graph=annex", host=HOST)
    assert status == 403 and out["error"] == "answers 127.0.0.1 only"


def test_the_page_has_nine_tabs_and_links_the_act_files():
    page = (DEMO / "static" / "index.html").read_text(encoding="utf-8")
    tabs = ["Idea", "Text to logic", "Rules", "Theorems", "Building", "Real cases",
            "Static check", "Runtime monitor", "Your folders"]
    sections = ["act-idea", "act-logic", "act-rules", "act-theorems", "act-building",
                "act-cases", "act2", "act3", "act1"]
    # tabs 5 to 8 (Building, Real cases, Static check, Runtime monitor) are hidden for now:
    # their buttons stay in the page with the `hidden` attribute, and so does "Your folders"; Live run shows as 5
    hidden = {"act-building", "act-cases", "act2", "act3", "act1"}
    shown = {}
    for i, (name, section) in enumerate(zip(tabs, sections), 1):
        if section in hidden:
            assert f'data-act="{i}" data-section="{section}" hidden><span class="n">{i}</span>{name}<' in page
        elif section in shown:
            assert f'data-act="{i}" data-section="{section}" title="Key {shown[section]}"><span class="n">{shown[section]}</span>{name}<' in page
        else:
            assert f'data-act="{i}" data-section="{section}"><span class="n">{i}</span>{name}<' in page
        assert f'id="{section}"' in page
    assert '<div id="cases-root"></div>' in page and 'href="cases.css"' in page
    assert '<script src="cases.js" defer></script>' in page
    assert '<script src="building.js" defer></script>' in page and 'href="building.css"' in page
    assert "window.SkillcCases) window.SkillcCases.show()" in page
    assert "Keys: 1 to 5" in page and "deploying a digital twin service" in page
    # the building is drawn from the server's data: no room of a bundled building is named
    js = (DEMO / "static" / "building.js").read_text(encoding="utf-8")
    for name in ("office_a", "vav_lab", "room111", "sp_meeting", "zone_library"):
        assert name not in js


def test_build_context_stages_the_building_act(tmp_path):
    spec = importlib.util.spec_from_file_location("cm_build_context_building",
                                                  DEMO / "deploy" / "build_context.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    out = tmp_path / "ctx"
    assert build.main(out) == 0
    staged = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    for needed in ("app/demo/skillc-check-and-monitor/building_view.py",
                   "app/demo/skillc-check-and-monitor/static/building.js",
                   "app/demo/skillc-check-and-monitor/static/building.css",
                   *(f"app/examples/building-twin/{n}" for n in (
                       "rooms-25.trig", "campus-sketch.txt", "campus-building.trig",
                       "campus-sketch.svg"))):
        assert needed in staged
    assert {bv.BUILDINGS[k]["file"] for k in bv.BUILDINGS} <= set(build.BUILDING_FILES)
