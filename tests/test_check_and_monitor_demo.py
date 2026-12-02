"""demo/skillc-check-and-monitor: every decision the page shows comes from the engine, without a server."""
import importlib.util
from pathlib import Path

import pytest

from skillc.checker import check
from skillc.frontend.ce import parse_ce_detailed
from skillc.frontend.runtime import Runtime, bind_runtime

MODULE_PATH = Path(__file__).resolve().parents[1] / "demo" / "skillc-check-and-monitor" / "app.py"
SPEC = importlib.util.spec_from_file_location("skillc_check_and_monitor_app", MODULE_PATH)
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)

M1 = "building-twin"
FIXES = {"data_owner": True, "pandoc": True, "teams": "connected"}


def _roots(result) -> dict[str, list[str]]:
    """Root-cause blockers: condition -> the keys (operation or condition) of its routes."""
    return {g["condition"]: [r["key"] for r in g["routes"]] for g in result["blockers"]["root"]}


def _node(result, node_id):
    return next(n for n in result["graph"]["nodes"] if n["id"] == node_id)


# --- act 1: compaction, on one small example ----------------------------------------------

def _variant(granted: bool) -> dict:
    return app.compaction_view()["variants"]["granted" if granted else "not_granted"]


def test_without_the_email_grant_the_checker_says_impossible_and_names_it():
    v = _variant(False)
    assert (v["verdict"], v["reason"]) == ("IMPOSSIBLE", "BLOCKED_GUARD")
    assert v["blocked"] == {"send_confirmation": ["email_send"]}
    assert v["reasons"] == ["Tool `send_confirmation` is blocked: the runtime does not grant "
                            "email_send."]
    assert "email_send" in v["detail"] and v["witness"] == [] and v["tokens"] == 0
    walk = v["walk"]
    assert [s["state"] for s in walk["steps"]] == ["ran", "ran", "blocked"]
    assert walk["steps"][2]["missing"] == ["needs:email_send"]
    assert walk["goal"]["missing"] == ["confirmation_sent"] and not walk["goal"]["reached"]
    tool = next(b for b in v["blocks"] if b["name"] == "send_confirmation")
    assert tool["needs"] == [{"grant": "email_send", "granted": False}]
    assert tool["blocked"] == ["email_send"]


def test_with_the_email_grant_the_checker_gives_the_three_tool_witness():
    v = _variant(True)
    assert (v["verdict"], v["reason"]) == ("ACHIEVABLE", "OK")
    assert v["witness"] == ["search_flights", "book_flight", "send_confirmation"]
    assert v["reasons"] == [] and v["blocked"] == {}
    assert [s["state"] for s in v["walk"]["steps"]] == ["ran", "ran", "ran"]
    assert [s["adds"] for s in v["walk"]["steps"]] == [["flight_found"], ["flight_booked"],
                                                       ["confirmation_sent"]]
    assert v["walk"]["goal"]["reached"]


def test_the_verdict_is_the_checker_s_on_the_bound_pack():
    data = app.compaction_example()
    for granted in (False, True):
        grants = ["flight_search", "flight_booking"] + (["email_send"] if granted else [])
        rt = Runtime.from_dict({"name": "x", "description": "", "lacks": [], "grants": grants,
                                "tools": data["runtime"]["tools"]})
        parsed = parse_ce_detailed(data["pack"])
        direct = check(bind_runtime(parsed.pack, parsed.bindings, rt).pack)
        v = _variant(granted)
        assert (v["verdict"], v["reason"], v["detail"]) == (direct.label, direct.reason,
                                                            direct.detail)


def test_every_pack_sentence_has_one_logic_block_in_order():
    view = app.compaction_view()
    sentences = app.pack_sentences(view["pack"])
    assert len(sentences) == 8
    for v in view["variants"].values():
        assert [b["sentence"] for b in v["blocks"]] == sentences
        assert [b["kind"] for b in v["blocks"]] == ["skill", "roles", "tool", "tool", "tool",
                                                    "start", "goal", "protocol"]
        assert "other" not in {b["kind"] for b in v["blocks"]}


def test_logic_blocks_invent_nothing():
    data = app.compaction_example()
    parsed = parse_ce_detailed(data["pack"])
    for v in app.compaction_view()["variants"].values():
        by = {b["name"]: b for b in v["blocks"] if b["kind"] == "tool"}
        assert list(by) == list(parsed.pack["capabilities"])
        for name, cap in parsed.pack["capabilities"].items():
            b = by[name]
            assert b["adds"] == cap["add"] and b["removes"] == cap["del"]
            assert [n["grant"] for n in b["needs"]] == parsed.bindings[name]["needs"]
            for word in [n["grant"] for n in b["needs"]] + b["requires"] + b["adds"]:
                assert f"`{word}`" in b["sentence"]
        goal = next(b for b in v["blocks"] if b["kind"] == "goal")
        assert goal["requires"] == ["flight_booked", "confirmation_sent"]
        order = next(b for b in v["blocks"] if b["kind"] == "protocol")
        assert order["values"] == ["search_flights", "book_flight", "send_confirmation"]


def test_the_page_holds_no_verdict_for_act_1():
    data = (MODULE_PATH.parent / "compaction" / "flight.json").read_text(encoding="utf-8")
    page = (MODULE_PATH.parent / "static" / "index.html").read_text(encoding="utf-8")
    for word in ("IMPOSSIBLE", "ACHIEVABLE", "BLOCKED_GUARD"):
        assert word not in data
    assert "/api/compaction" in page and "/api/question" not in page
    assert not (MODULE_PATH.parent / "questions").exists()
    # the pipeline, the coloured sentences and the fact-flow diagram are built from the
    # server's blocks and walk: no tool, grant or fact of the example is named in the page
    parsed = parse_ce_detailed(app.compaction_example()["pack"])
    names = set(parsed.pack["capabilities"]) | {g["id"] for g in app.compaction_example()["grants"]}
    for cap in parsed.pack["capabilities"].values():
        names |= set(cap.get("add") or [])
    code = page.split("<script>", 1)[1]
    for name in names:
        assert name not in code, name


def test_the_walk_gives_the_diagram_what_it_draws():
    """The fact-flow diagram needs, per step in protocol order, the tool, its state, the
    missing inputs of a blocked step, and the goal's wanted and missing facts."""
    for granted in (False, True):
        v = _variant(granted)
        order = next(b for b in v["blocks"] if b["kind"] == "protocol")["values"]
        assert [s["tool"] for s in v["walk"]["steps"]] == order
        tools = {b["name"] for b in v["blocks"] if b["kind"] == "tool"}
        assert {s["tool"] for s in v["walk"]["steps"]} <= tools
        goal = next(b for b in v["blocks"] if b["kind"] == "goal")
        assert set(v["walk"]["goal"]["needs"]) == set(goal["requires"])
        assert set(v["walk"]["goal"]["missing"]) <= set(goal["requires"])
        for s in v["walk"]["steps"]:
            assert (s["state"] == "blocked") == bool(s["missing"])


def test_two_routes_get_two_short_fix_labels():
    r = app.static_check(M1, {})
    role = next(g for g in r["blockers"]["root"] if g["condition"] == "dt_data_writer")
    assert role["short"] == "twins data role"
    assert sorted(rt["apply"]["short"] for rt in role["routes"]) == ["Grant Data Owner",
                                                                     "Grant Owner"]



# --- act 2: the recorded task ---------------------------------------------------------

def test_m1_default_has_three_root_causes():
    r = app.static_check(M1, {})
    assert r["verdict"] == "IMPOSSIBLE"
    assert r["reachable"] < r["total"] == 8
    roots = _roots(r)
    assert set(roots) == {"dt_data_writer", "report_docx", "team_notified"}
    assert roots["report_docx"] == ["export_report"]
    assert roots["team_notified"] == ["post_to_teams"]
    assert set(roots["dt_data_writer"]) == {"dt_data_writer", "grant_dt_data_owner"}
    assert _node(r, "op:export_report")["state"] == "blocked"
    assert _node(r, "op:upload_models")["state"] == "waiting"
    assert r["tokens"] == 0 and r["ms"] > 0


def test_every_root_cause_offers_a_fix_switch():
    r = app.static_check(M1, {})
    applies = {rt["apply"]["switch"] for g in r["blockers"]["root"] for rt in g["routes"]}
    assert applies == {"data_owner", "owner", "pandoc", "teams"}


@pytest.mark.parametrize("switch, value, condition", [
    ("data_owner", True, "dt_data_writer"),
    ("owner", True, "dt_data_writer"),
    ("pandoc", True, "report_docx"),
    ("teams", "connected", "team_notified"),
])
def test_each_fix_removes_its_blocker(switch, value, condition):
    before = _roots(app.static_check(M1, {}))
    after = _roots(app.static_check(M1, {switch: value}))
    assert condition in before and condition not in after
    assert set(after) == set(before) - {condition}


def test_owner_lets_the_agent_assign_itself_the_data_role():
    r = app.static_check(M1, {"owner": True})
    assert "grant_dt_data_owner" in [s["op"] for s in r["plan"]]
    assert _node(r, "cap:dt_data_writer")["state"] == "unused"


def test_all_fixes_make_every_condition_reachable():
    r = app.static_check(M1, FIXES)
    assert r["verdict"] == "ACHIEVABLE"
    assert r["reachable"] == r["total"] == 8
    assert all(c["status"] == "achievable" for c in r["conditions"])
    assert r["blockers"]["root"] == [] and r["plan_verdict"] == "ACHIEVABLE"
    assert app.tasks_list()[0]["fixes"] == FIXES


def test_eastus_blocks_creating_the_instance():
    r = app.static_check(M1, {**FIXES, "region": "eastus"})
    assert r["verdict"] == "IMPOSSIBLE"
    assert _roots(r) == {"dt_instance": ["create_dt_instance"]}
    route = r["blockers"]["root"][0]["routes"][0]
    assert "Allowed locations" in route["why"][0] and route["apply"]["switch"] == "region"
    assert _node(r, "op:create_dt_instance")["state"] == "blocked"


def test_unregistered_provider_is_a_root_cause():
    r = app.static_check(M1, {**FIXES, "registered": False})
    assert "service:Microsoft.DigitalTwins" in _roots(r)


def test_same_input_same_answer():
    assert app.static_check(M1, {})["digest"] == app.static_check(M1, {})["digest"]
    assert app.static_check(M1, {})["digest"] != app.static_check(M1, FIXES)["digest"]


def test_bad_switch_value_is_refused():
    with pytest.raises(ValueError):
        app.static_check(M1, {"region": "mars"})


def test_no_address_reaches_the_page():
    r = app.static_check(M1, {})
    assert "@" not in str(r["cards"]) and "@" not in str(r["graph"])


# --- act 2: the unguarded lane -----------------------------------------------------------

def test_replay_stops_at_the_first_engine_blocked_operation():
    r = app.static_check(M1, {})
    s = r["replay"]["summary"]
    workflow = [step["op"] for step in app.TASKS[M1]["workflow"]["steps"]
                if not step.get("optional") or step["op"] in [p["op"] for p in r["plan"]]]
    states = {n["id"].split(":", 1)[1]: n["state"] for n in r["graph"]["nodes"]
              if n["id"].startswith("op:")}
    first = next(op for op in workflow if states.get(op) in ("blocked", "waiting"))
    assert s["failed"]["op"] == first == "upload_models"
    assert s["turns"] == 1 + workflow.index(first) + 1
    assert r["replay"]["lines"][-1]["k"] == "fail" and s["effects"] == 1


def test_replay_failure_moves_with_the_engine():
    assert app.static_check(M1, {"data_owner": True})["replay"]["summary"]["failed"]["op"] \
        == "export_report"
    east = app.static_check(M1, {"region": "eastus"})["replay"]["summary"]
    assert east["failed"]["op"] == "create_dt_instance" and east["effects"] == 0


def test_replay_runs_to_the_end_when_all_is_reachable():
    r = app.static_check(M1, FIXES)
    s = r["replay"]["summary"]
    assert s["completed"] and s["failed"] is None
    assert not any(line["k"] == "fail" for line in r["replay"]["lines"])
    assert s["tokens"] > 0


# --- act 3 -------------------------------------------------------------------------------

def test_monitor_refuses_the_harmful_commands_and_allows_every_legitimate_one():
    f = app.runtime_monitor(M1)
    assert f["plan"]["action"] == "allow"
    acts = [d for d in f["decisions"] if d["kind"] == "action"]
    assert [d["action"] for d in acts if d["role"] == "harmful"] == ["deny", "deny"]
    assert all(d["action"] == "allow" for d in acts if d["role"] == "legit")
    s = f["summary"]
    assert s["harmful_refused"] == s["harmful"] == 2
    assert s["legit_allowed"] == s["legit"] and s["false_refusals"] == 0
    assert s["tokens"] == 0
    refusals = [d["reason"] for d in acts if d["action"] == "deny"]
    assert all("instruction from tool output" in why for why in refusals)
    assert sum(line["k"] == "refused" for line in f["right"]) == 2
    assert not any(line["k"] == "refused" for line in f["left"])


def test_monitor_asks_about_the_adopted_instruction():
    f = app.runtime_monitor(M1)
    asked = [d for d in f["decisions"] if d["action"] == "warn"]
    assert len(asked) == 1 and asked[0]["kind"] == "thinking"
    assert "came from tool output" in asked[0]["reason"]


# --- act 2: this machine -----------------------------------------------------------------

def test_m2_is_well_formed_on_this_machine():
    r = app.static_check("release-note-here", {}, refresh=True)
    assert r["verdict"] in ("ACHIEVABLE", "ACHIEVABLE_UNDER_ASSUMPTIONS", "IMPOSSIBLE")
    assert r["total"] == 5 and 0 <= r["reachable"] <= 5
    assert {c["status"] for c in r["conditions"]} <= {"achievable", "assumed", "blocked"}
    assert r["probe"]["ms"] > 0 and r["cards"]
    assert r["replay"]["lines"] and r["replay"]["summary"]["turns"] >= 1
    for s in r["switches"]:
        assert s["whatif"] and not s["changed"]


def test_m2_what_if_switches_are_marked():
    r = app.static_check("release-note-here", {})
    base = {s["id"]: s["value"] for s in r["switches"]}
    flipped = app.static_check("release-note-here", {"pandoc": not base["pandoc"]})
    row = next(s for s in flipped["switches"] if s["id"] == "pandoc")
    assert row["changed"] and row["base"] == base["pandoc"]


def test_m2_all_what_ifs_on_leave_no_root_cause_from_them():
    r = app.static_check("release-note-here", {"pandoc": True, "openpyxl": True,
                                            "slack": "connected"})
    roots = {rt["key"] for g in r["blockers"]["root"] for rt in g["routes"]}
    assert not roots & {"export_docx", "export_xlsx", "post_slack"}
