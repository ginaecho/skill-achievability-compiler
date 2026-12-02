"""demo/skillc-check-and-monitor: every decision the page shows comes from the engine, without a server."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

from skillc.checker import check
from skillc.frontend.ce import parse_ce_detailed
from skillc.frontend.runtime import Runtime, bind_runtime

MODULE_PATH = Path(__file__).resolve().parents[1] / "demo" / "skillc-check-and-monitor" / "app.py"
SPEC = importlib.util.spec_from_file_location("skillc_check_and_monitor_app", MODULE_PATH)
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)
DEMO = MODULE_PATH.parent

M1 = "building-twin"
FIXES = {"data_owner": True, "pandoc": True, "teams": "connected"}


def _roots(result) -> dict[str, list[str]]:
    """Root-cause blockers: condition -> the keys (operation or condition) of its routes."""
    return {g["condition"]: [r["key"] for r in g["routes"]] for g in result["blockers"]["root"]}


def _node(result, node_id):
    return next(n for n in result["graph"]["nodes"] if n["id"] == node_id)


# --- act 1: compaction, on one small example, against a folder ------------------------------
#
# The grants are read from a folder: programs on PATH (the lookup is replaced by a stub, so
# the result does not depend on this machine) and the MCP servers in the folder's own MCP
# configuration (temporary folders, or the bundled ones).

ALL_PROGRAMS = lambda name: f"/stub/bin/{name}"          # noqa: E731 - every program found
NO_GIT = lambda name: None if name == "git" else f"/stub/bin/{name}"   # noqa: E731
SOURCES = {"program on PATH", "not found on PATH", "not in this folder's MCP configuration",
           "this folder's .mcp.json", "this folder's .vscode/mcp.json",
           "this folder's .github/mcp.json"}


def _folder(tmp_path, servers=None, rel=".mcp.json", key="mcpServers", name="project"):
    folder = tmp_path / name
    folder.mkdir()
    (folder / "README.md").write_text("A test project.\n", encoding="utf-8")
    if servers is not None:
        config = folder / rel
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({key: servers}), encoding="utf-8")
    return folder


def _check(folder=None, env=None, which=ALL_PROGRAMS) -> dict:
    return app.compaction_view(env, None if folder is None else str(folder), which)["result"]


def _grant(result, gid):
    return next(g for g in result["grants"] if g["id"] == gid)


def test_a_folder_without_mcp_configuration_is_impossible_and_names_the_team_chat_need(tmp_path):
    v = _check(_folder(tmp_path))
    assert (v["verdict"], v["reason"]) == ("IMPOSSIBLE", "BLOCKED_GUARD")
    assert v["blocked"] == {"post_summary": ["teams"]}
    assert v["reasons"] == ["Tool `post_summary` is blocked: the runtime does not grant teams."]
    assert "teams" in v["detail"] and v["witness"] == [] and v["tokens"] == 0
    assert [s["state"] for s in v["walk"]["steps"]] == ["ran", "ran", "blocked"]
    assert v["walk"]["steps"][2]["missing"] == ["needs:teams"]
    assert v["walk"]["goal"]["missing"] == ["summary_posted"]
    assert _grant(v, "git") == {"id": "git", "name": "git", "kind": "program", "granted": True,
                                "source": "program on PATH"}
    assert _grant(v, "teams") == {"id": "teams", "name": "teams", "kind": "MCP server",
                                  "granted": False,
                                  "source": "not in this folder's MCP configuration"}
    assert v["environment"]["read"] == [] and v["environment"]["free"] is True
    tool = next(b for b in v["blocks"] if b["name"] == "post_summary")
    assert tool["needs"] == [{"grant": "teams", "granted": False}]


def test_a_folder_with_the_team_chat_server_and_git_is_achievable(tmp_path):
    v = _check(_folder(tmp_path, {"teams": {"command": "demo-teams-server"},
                                  "files": {"command": "demo-files-server"}}))
    assert (v["verdict"], v["reason"]) == ("ACHIEVABLE", "OK")
    assert v["witness"] == ["read_commits", "write_summary", "post_summary"]
    assert v["reasons"] == [] and v["blocked"] == {}
    assert [s["adds"] for s in v["walk"]["steps"]] == [["commits_read"], ["summary_written"],
                                                       ["summary_posted"]]
    assert _grant(v, "teams")["source"] == "this folder's .mcp.json"
    assert {"name": "files", "kind": "MCP server",
            "source": "this folder's .mcp.json"} in v["extras"]
    assert v["environment"]["read"] == [".mcp.json"]


def test_without_git_the_skill_is_blocked_at_the_first_tool(tmp_path):
    v = _check(_folder(tmp_path, {"teams": {"command": "demo-teams-server"}}), which=NO_GIT)
    assert v["verdict"] == "IMPOSSIBLE"
    assert v["blocked"] == {"read_commits": ["git"]}
    assert [s["state"] for s in v["walk"]["steps"]] == ["blocked", "not reached", "not reached"]
    assert _grant(v, "git")["source"] == "not found on PATH" and _grant(v, "teams")["granted"]


def test_other_config_locations_are_read_and_named(tmp_path):
    v = _check(_folder(tmp_path, {"teams": {"command": "demo-teams-server"}},
                       rel=".vscode/mcp.json", key="servers"))
    assert v["verdict"] == "ACHIEVABLE"
    assert _grant(v, "teams")["source"] == "this folder's .vscode/mcp.json"
    v = _check(_folder(tmp_path, {"teams": {"command": "demo-teams-server"}},
                       rel=".github/mcp.json", name="other"))
    assert _grant(v, "teams")["source"] == "this folder's .github/mcp.json"


def test_an_unreadable_configuration_grants_nothing_and_says_so(tmp_path):
    folder = _folder(tmp_path)
    (folder / ".mcp.json").write_text("not json", encoding="utf-8")
    v = _check(folder)
    assert v["verdict"] == "IMPOSSIBLE" and not _grant(v, "teams")["granted"]
    assert v["environment"]["read"] == [".mcp.json (not readable as an MCP configuration)"]


def test_grant_sources_are_words_and_no_configuration_value_leaks(tmp_path):
    servers = {"teams": {"command": "/opt/hidden-bin/teams-launcher",
                         "args": ["--token", "PLANTED-ARG-SECRET"],
                         "env": {"PLANTED_ENV_NAME": "PLANTED-ENV-SECRET"}},
               "tracker": {"type": "stdio", "command": "tracker-launcher",
                           "args": ["--password=PLANTED-PASSWORD"]}}
    folder = _folder(tmp_path, servers)
    view = app.compaction_view(None, str(folder), ALL_PROGRAMS)
    text = json.dumps(view)
    for planted in ("PLANTED", "hidden-bin", "teams-launcher", "tracker-launcher", "--token",
                    "--password", "/stub/bin"):
        assert planted not in text, planted
    v = view["result"]
    assert {g["source"] for g in v["grants"]} | {x["source"] for x in v["extras"]} <= SOURCES
    assert v["verdict"] == "ACHIEVABLE"
    assert {x["name"] for x in v["extras"] if x["kind"] == "MCP server"} == {"tracker"}


def test_a_free_path_must_be_an_existing_folder(tmp_path):
    with pytest.raises(ValueError, match="no folder at"):
        app.compaction_view(None, str(tmp_path / "missing"), ALL_PROGRAMS)
    (tmp_path / "a-file.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="existing folder"):
        app.compaction_view(None, str(tmp_path / "a-file.txt"), ALL_PROGRAMS)
    with pytest.raises(ValueError, match="unknown environment"):
        app.compaction_view("no-such-folder", None, ALL_PROGRAMS)


def test_a_free_path_is_refused_in_the_hosted_demo(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "HOSTED", True)
    with pytest.raises(app.Unavailable):
        app.compaction_view(None, str(_folder(tmp_path)), ALL_PROGRAMS)
    view = app.compaction_view("team-chat", None, ALL_PROGRAMS)
    assert view["free_path"] is False and view["result"]["verdict"] == "ACHIEVABLE"


def test_the_bundled_folders_give_three_environments():
    view = app.compaction_view(None, None, ALL_PROGRAMS)
    assert [e["id"] for e in view["environments"]] == ["no-mcp", "team-chat", "files-and-issues"]
    assert view["result"]["environment"]["id"] == "no-mcp"
    got = {}
    for e in view["environments"]:
        v = _check(env=e["id"])
        assert v["environment"]["folder"] == e["folder"] and not v["environment"]["free"]
        got[e["id"]] = (v["verdict"], v["environment"]["read"],
                        sorted(x["name"] for x in v["extras"] if x["kind"] == "MCP server"))
    assert got == {"no-mcp": ("IMPOSSIBLE", [], []),
                   "team-chat": ("ACHIEVABLE", [".mcp.json"], ["files"]),
                   "files-and-issues": ("IMPOSSIBLE", [".vscode/mcp.json"], ["files", "issues"])}


def test_the_bundled_configurations_are_placeholders():
    """Read, never run: no host, address, token or argument; commands that name no package."""
    configs = [p for p in (DEMO / "environments").rglob("*.json")]
    assert len(configs) == 2
    for p in configs:
        text = p.read_text(encoding="utf-8")
        for bad in ("://", "@", "www", "npx", "uvx", "token", "key", "args", "env", "url"):
            assert bad not in text.lower(), (p, bad)
        servers = app.mcp.servers_in(json.loads(text))
        assert all(set(s) == {"command"} and s["command"].startswith("demo-")
                   for s in servers.values())
    for folder in (DEMO / "environments").iterdir():
        assert "demo environment" in (folder / "README.md").read_text(encoding="utf-8")


def test_the_verdict_is_the_checker_s_on_the_bound_pack(tmp_path):
    data = app.compaction_example()
    cases = [(_folder(tmp_path, name="a"), ["git"]),
             (_folder(tmp_path, {"teams": {"command": "x"}}, name="b"), ["git", "teams"])]
    for folder, grants in cases:
        rt = Runtime.from_dict({"name": "x", "description": "", "lacks": [], "grants": grants,
                                "tools": data["runtime"]["tools"]})
        parsed = parse_ce_detailed(data["pack"])
        direct = check(bind_runtime(parsed.pack, parsed.bindings, rt).pack)
        v = _check(folder)
        assert v["granted"] == grants
        assert (v["verdict"], v["reason"], v["detail"]) == (direct.label, direct.reason,
                                                            direct.detail)


def _results():
    return [_check(env=e) for e in ("no-mcp", "team-chat")]


def test_every_pack_sentence_has_one_logic_block_in_order():
    view = app.compaction_view(None, None, ALL_PROGRAMS)
    sentences = app.pack_sentences(view["pack"])
    assert len(sentences) == 8
    for v in _results():
        assert [b["sentence"] for b in v["blocks"]] == sentences
        assert [b["kind"] for b in v["blocks"]] == ["skill", "roles", "tool", "tool", "tool",
                                                    "start", "goal", "protocol"]


def test_logic_blocks_invent_nothing():
    data = app.compaction_example()
    parsed = parse_ce_detailed(data["pack"])
    for v in _results():
        by = {b["name"]: b for b in v["blocks"] if b["kind"] == "tool"}
        assert list(by) == list(parsed.pack["capabilities"])
        for name, cap in parsed.pack["capabilities"].items():
            b = by[name]
            assert b["adds"] == cap["add"] and b["removes"] == cap["del"]
            assert [n["grant"] for n in b["needs"]] == parsed.bindings[name]["needs"]
            for word in [n["grant"] for n in b["needs"]] + b["requires"] + b["adds"]:
                assert f"`{word}`" in b["sentence"]
        goal = next(b for b in v["blocks"] if b["kind"] == "goal")
        assert goal["requires"] == ["summary_posted"]
        order = next(b for b in v["blocks"] if b["kind"] == "protocol")
        assert order["values"] == ["read_commits", "write_summary", "post_summary"]
    # every "needs" of the pack is a need the example says how to read
    assert {g for b in parsed.bindings.values() for g in b["needs"]} == set(data["needs"])


def test_the_page_holds_no_verdict_for_act_1():
    data = (DEMO / "compaction" / "share-release-notes.json").read_text(encoding="utf-8")
    page = (DEMO / "static" / "index.html").read_text(encoding="utf-8")
    for word in ("IMPOSSIBLE", "ACHIEVABLE", "BLOCKED_GUARD"):
        assert word not in data
    assert "/api/compaction" in page and "/api/question" not in page
    assert not (DEMO / "questions").exists() and not (DEMO / "compaction" / "flight.json").exists()
    # the pipeline, the coloured sentences and the fact-flow diagram are built from the
    # server's blocks and walk: no tool, grant or fact of the example is named in the page
    example = app.compaction_example()
    parsed = parse_ce_detailed(example["pack"])
    names = set(parsed.pack["capabilities"]) | set(example["needs"])
    names |= {e["id"] for e in example["environments"]}
    for cap in parsed.pack["capabilities"].values():
        names |= set(cap.get("add") or [])
    code = page.split("<script>", 1)[1]
    for name in names:
        assert not re.search(rf"(?<![A-Za-z0-9_-]){re.escape(name)}(?![A-Za-z0-9_-])", code), name


def test_the_walk_gives_the_diagram_what_it_draws(tmp_path):
    """The fact-flow diagram needs, per step in protocol order, the tool, its state, the
    missing inputs of a blocked step, and the goal's wanted and missing facts."""
    for v in [*_results(), _check(_folder(tmp_path), which=NO_GIT)]:
        order = next(b for b in v["blocks"] if b["kind"] == "protocol")["values"]
        assert [s["tool"] for s in v["walk"]["steps"]] == order
        goal = next(b for b in v["blocks"] if b["kind"] == "goal")
        assert set(v["walk"]["goal"]["needs"]) == set(goal["requires"])
        assert set(v["walk"]["goal"]["missing"]) <= set(goal["requires"])
        for s in v["walk"]["steps"]:
            assert (s["state"] == "blocked") == bool(s["missing"])
        # every grant the pack needs is listed, with where it was read
        assert [g["id"] for g in v["grants"]] == ["git", "teams"]
        assert all(g["source"] in SOURCES for g in v["grants"])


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
