"""demo/skillc-check-and-monitor: every decision the page shows comes from the engine, without a server."""
import importlib.util
import json
from pathlib import Path

import pytest

from skillc.frontend.ce import compile_ce, extract_ce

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


# --- act 1 -------------------------------------------------------------------------------

# Act 1 writes no logic by hand: a model does. These tests stand a stub in for the model.
# The stub replies with the worked example of the front end's own prompt (a ferry that does
# not carry bicycles), so no test writes the logic of a demo question either.

FERRY_Q = ("The bike shop is across the river. The ferry takes 5 minutes but does not carry "
           "bicycles; riding over the bridge takes 15 minutes. Should I take the ferry or "
           "the bridge?")
FERRY_OPTIONS = {"options": [{"id": "ferry", "text": "take the ferry"},
                             {"id": "bridge", "text": "ride over the bridge"}],
                 "purposes": ["get my bicycle repaired at the shop"]}


def stub_model(log=None):
    def complete(system, user, json_mode):
        if log is not None:
            log.append(system)
        if system == app.qf.PURPOSES_SYSTEM:
            return json.dumps(FERRY_OPTIONS), {"input_tokens": 100, "output_tokens": 20}
        if system == app.qf.BASELINE_SYSTEM:
            return "The ferry is quicker.\nANSWER: take the ferry", {}
        ce = extract_ce(app.qf.WORLD_EXAMPLE)
        if "look at the river" in user:      # an asked purpose: the bicycle is not needed
            ce = ce.replace("requires `me_at_shop` and `bike_at_shop`", "requires `me_at_shop`")
        return "```ce\n" + ce + "\n```", {"input_tokens": 900, "output_tokens": 200}
    return complete


@pytest.fixture
def no_live(monkeypatch):
    monkeypatch.setattr(app, "_LIVE", {})
    monkeypatch.setitem(app.QLLM, "enabled", False)


def test_no_question_logic_is_written_by_hand():
    source = MODULE_PATH.read_text(encoding="utf-8")
    for word in ("car_at_station", "me_at_station", "refuel", "gas-station"):
        assert word not in source
    examples = (MODULE_PATH.parent / "questions" / "examples.json").read_text(encoding="utf-8")
    assert "`" not in examples and "requires" not in examples
    for item in app.question_examples():
        assert set(item) == {"question", "what_if"}


def test_without_a_model_or_a_recording_the_question_is_refused(no_live):
    with pytest.raises(ValueError, match="no logic is written by hand"):
        app.ask("Should I take the stairs or the lift to the roof?")


def test_question_verdicts_come_from_the_checker_on_the_model_document(no_live):
    view = app.ask(FERRY_Q, complete=stub_model())
    world = view["worlds"][0]
    assert world["origin"] == "model" and view["source"] == "live" and view["tokens"] == 0
    for option, cell in world["cells"].items():
        plan = app.qf.option_plans(compile_ce(world["ce"]), view["options"])[option]
        direct = app.qf.check(plan)
        assert (cell["verdict"], cell["reason"]) == (direct.label, direct.reason)
    ferry, bridge = world["cells"]["ferry"], world["cells"]["bridge"]
    assert (ferry["verdict"], ferry["reason"], ferry["unmet"]) == (
        "IMPOSSIBLE", "BLOCKED_GUARD", ["bike_at_shop"])
    assert [s["state"] for s in ferry["steps"]] == ["ran", "blocked"]
    assert bridge["verdict"] == "ACHIEVABLE" and view["answer"] == "bridge"
    assert view["baseline"]["answer"] == "take the ferry"
    assert view["provenance"]["calls"] == 3 and view["provenance"]["input_tokens"] == 1000


def test_an_asked_purpose_gets_its_own_model_document(no_live):
    log = []
    app.ask(FERRY_Q, complete=stub_model(log))
    calls = len(log)
    view = app.ask(FERRY_Q, "look at the river from the other bank", complete=stub_model(log))
    assert len(log) == calls + 1                       # one more document, nothing redone
    asked = view["worlds"][1]
    assert asked["origin"] == "asked" and asked["answer"] == "ferry"     # both work; 5 < 15
    assert view["answer"] == "bridge"                  # the answer rests on the model's purpose


def test_a_recording_holds_no_verdict_and_is_checked_again(no_live, tmp_path, monkeypatch):
    record = app.ask_model(FERRY_Q, complete=stub_model())
    assert "verdict" not in json.dumps(record) and "IMPOSSIBLE" not in json.dumps(record)
    monkeypatch.setattr(app, "QUESTIONS_DIR", tmp_path)
    (tmp_path / "recorded").mkdir()
    (tmp_path / "recorded" / f"{app.question_key(FERRY_Q)}.json").write_text(
        json.dumps(record), encoding="utf-8")
    view = app.ask("  " + FERRY_Q.upper())             # same question, other spacing and case
    assert view["source"] == "recorded" and not view["stale"]
    assert view["worlds"][0]["cells"]["ferry"]["verdict"] == "IMPOSSIBLE"
    assert view["digest"] == app.ask(FERRY_Q)["digest"]
    with pytest.raises(ValueError, match="no recorded model run covers the purpose"):
        app.ask(FERRY_Q, "sell the bicycle")
    record["worlds"][0]["ce"] = record["worlds"][0]["ce"].replace(
        "requires `me_at_shop` and `bike_at_shop`", "requires `me_at_shop`")
    (tmp_path / "recorded" / f"{app.question_key(FERRY_Q)}.json").write_text(
        json.dumps(record), encoding="utf-8")
    assert app.ask(FERRY_Q)["worlds"][0]["cells"]["ferry"]["verdict"] == "ACHIEVABLE"


def test_a_document_the_parser_refuses_is_reported_not_guessed(no_live):
    record = app.ask_model(FERRY_Q, complete=stub_model())
    record["worlds"][0]["ce"] = "this is not Controlled English"
    view = app.question_view(record, "recorded")
    assert view["worlds"][0]["error"]
    assert {c["verdict"] for c in view["worlds"][0]["cells"].values()} == {"INVALID"}


def test_every_committed_recording_is_a_real_model_run_and_parses():
    for path in sorted((MODULE_PATH.parent / "questions" / "recorded").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        assert record["schema"] == app.QUESTION_SCHEMA
        assert record["provenance"]["calls"] > 0 and record["provenance"]["model"]
        assert path.stem == app.question_key(record["question"])
        app.question_view(record, "recorded")


def _recorded_worlds():
    for path in sorted((MODULE_PATH.parent / "questions" / "recorded").glob("*.json")):
        view = app.question_view(json.loads(path.read_text(encoding="utf-8")), "recorded")
        for world in view["worlds"]:
            yield path.stem, world


def _chip_atoms(conditions):
    out = []
    for c in conditions:
        out += [c] if isinstance(c, str) else c["atoms"]
    return out


def test_each_sentence_of_a_recording_becomes_one_logic_block():
    seen = 0
    for _stem, world in _recorded_worlds():
        pack = compile_ce(world["ce"])
        blocks = world["blocks"]
        kinds = [b["kind"] for b in blocks]
        assert kinds.count("start") == 1 and kinds.count("goal") == 1
        assert [b["name"] for b in blocks if b["kind"] == "step"] == list(pack["capabilities"])
        lines = world["ce"].splitlines()
        firsts = []
        for b in blocks:
            assert b["sentence"] and b["sentence"] in world["ce"]
            assert all(line in lines for line in b["sentence"].split("\n"))
            firsts.append(lines.index(b["sentence"].split("\n")[0]))
        assert firsts == sorted(firsts)                 # document order
        seen += 1
    assert seen == 6


def test_logic_blocks_invent_nothing():
    for _stem, world in _recorded_worlds():
        pack = compile_ce(world["ce"])
        by = {b["name"]: b for b in world["blocks"] if b["kind"] == "step"}
        for name, cap in pack["capabilities"].items():
            b = by[name]
            assert b["adds"] == cap["add"] and b["removes"] == cap["del"]
            assert set(_chip_atoms(b["needs"])) == set(app._atoms(cap["pre"]))
            assert len(b["effects"]) == len(cap["assigns"]) + len(cap["nondet"])
            assert all(f"`{a}`" in b["sentence"] for a in [*_chip_atoms(b["needs"]),
                                                           *b["adds"], *b["removes"]])
        start = next(b for b in world["blocks"] if b["kind"] == "start")
        assert start["facts"] == pack["init_true"]
        assert len(start["numbers"]) == len(pack["init_constraints"])
        goal = next(b for b in world["blocks"] if b["kind"] == "goal")
        assert set(_chip_atoms(goal["needs"])) == set(app._atoms(pack["goal"]))


def test_logic_blocks_read_numbers_and_choices_in_words():
    worlds = {w["purpose"]: w for _s, w in _recorded_worlds()}
    deadline = worlds["buy a snack at the station shop and be there within 10 minutes"]
    by = {b["name"]: b for b in deadline["blocks"]}
    assert by["walk"]["effects"] == ["+10 minutes"]
    assert {"text": "minutes ≤ 10", "atoms": []} in by["Goal"]["needs"]
    either = [c for c in by["buy_snack"]["needs"] if isinstance(c, dict)]
    assert len(either) == 1 and " or " in either[0]["text"]
    assert "drive_meets_deadline" in either[0]["atoms"]
    oven = {b["name"]: b for b in worlds["bake my bread"]["blocks"]}
    assert oven["countertop_oven"]["effects"] == ["degrees = 200", "+5 minutes"]
    assert {"text": "degrees = 220", "atoms": []} in oven["bake_bread"]["needs"]
    assert oven["Start"]["numbers"] == ["minutes = 0", "degrees = 0"]


def test_a_document_that_does_not_parse_has_no_logic_blocks(no_live):
    record = app.ask_model(FERRY_Q, complete=stub_model())
    assert app.question_view(record, "recorded")["worlds"][0]["blocks"]
    record["worlds"][0]["ce"] = "this is not Controlled English"
    assert app.question_view(record, "recorded")["worlds"][0]["blocks"] == []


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
