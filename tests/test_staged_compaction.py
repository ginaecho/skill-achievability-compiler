"""Staged compaction (`frontend.staged`): the skill is compacted once, each
request is read against that pack, and the two are composed deterministically.
The joint compaction stays available and is the default.  No test calls a
model: the provider is a stub."""
from __future__ import annotations

import json

import pytest

from skillc.cli import main
from skillc.frontend import providers, staged
from skillc.frontend.ce import parse_ce_detailed
from skillc.frontend.prompts import (CE_CORE_DELIVERABLE_RULE, CE_SKILL_WIDE_RULE,
                                     ce_runtime_messages, ce_skill_messages)
from skillc.frontend.runtime import bind_runtime, load_runtime
from skillc.frontend.staged import (DEFAULT_PIECE, RequestError, RequestPiece, compose,
                                    decide_request, parse_request, validate_request)
from skillc.pack import validate_pack
from skillc.checker import check

RUNTIME = "developer-sandbox"          # grants no `cloud_account`
SKILL = "# Site\nBuild the site. For Python projects run the tests. Deploy it if asked.\n"
REQUEST = "Build my Python site and run its tests."
PACK_CE = """Skill `site`.
Roles: `agent`, `user`.
Tool `build_site` (owner `agent`): via `bash`; adds `site_built`.
Tool `run_tests` (owner `agent`): via `bash`; requires `site_built` and `is_python_project`; adds `tests_pass`.
Tool `deploy_site` (owner `agent`): via `bash`; needs `cloud_account`; requires `site_built`; adds `site_deployed`.
Initially true: none.
Goal: `site_built`.
Protocol:
  - `agent` uses `build_site`.
  - `user` chooses one of (observed):
    - branch `python_project` (assuming `is_python_project`):
      - `agent` uses `run_tests`.
    - branch `other_project`: none.
  - `agent` chooses one of (observed):
    - branch `deploy`:
      - `agent` uses `deploy_site`.
    - branch `skip`: none.
"""
TESTS = "Request.\nGoal: `site_built` and `tests_pass`.\nGiven: none.\nTakes: `python_project`.\nNot covered: none.\n"
DEPLOY = "Request.\nGoal: `site_deployed`.\nTakes: `deploy`.\nNot covered: none.\n"
EMAIL = "Request.\nGoal: default.\nNot covered: e-mailing the site to a reviewer.\n"
INVENTED = "Request.\nGoal: `site_emailed`.\n"
JOINT_CE = ("Skill `joint`.\nTool `t` (owner `agent`): via `bash`; adds `g`.\nGoal: `g`.\n"
            "Protocol:\n  - `agent` uses `t`.\n")


def fenced(tag: str, text: str) -> str:
    return f"```{tag}\n{text}```"


@pytest.fixture
def pack():
    return parse_ce_detailed(PACK_CE)


@pytest.fixture
def model(monkeypatch):
    """A stub provider.  `model.piece` is the request document it answers with;
    `model.calls` records (kind, system, user) for every call."""
    class Stub:
        piece = TESTS
        calls: list = []

    stub = Stub()
    stub.calls = []

    def fake(system, user, model, timeout):
        if user.startswith("Pack:"):
            stub.calls.append(("request", system, user))
            piece = stub.piece.pop(0) if isinstance(stub.piece, list) else stub.piece
            return fenced("request", piece)
        if "Concrete task request" in user:
            stub.calls.append(("joint", system, user))
            return fenced("ce", JOINT_CE)
        stub.calls.append(("skill", system, user))
        return fenced("ce", PACK_CE)

    monkeypatch.setattr(providers, "anthropic_complete", fake)
    monkeypatch.delenv(staged.MODE_ENV, raising=False)
    return stub


def kinds(model) -> list[str]:
    return [k for k, _, _ in model.calls]


# --------------------------------------------------------------------------
# The request piece: syntax and names
# --------------------------------------------------------------------------

def test_parse_request_reads_the_four_statements():
    piece = parse_request(TESTS)
    assert piece == RequestPiece(goal={"and": ["site_built", "tests_pass"]},
                                 takes=["python_project"])
    assert parse_request("Goal: default.\n") == DEFAULT_PIECE
    assert parse_request(EMAIL).uncovered == "e-mailing the site to a reviewer"


def test_request_formula_means_what_it_means_in_a_pack():
    piece = parse_request("Goal: `booked` and `price` < 500.\n")
    in_pack = parse_ce_detailed("Skill `s`.\nGoal: `booked` and `price` < 500.\nProtocol: none.\n")
    assert piece.goal == in_pack.pack["goal"]


@pytest.mark.parametrize("text, said", [
    ("Given: none.\n", "missing 'Goal:'"),
    ("Goal: default.\nGoal: default.\n", "duplicate 'Goal:'"),
    ("Goal: site_built.\n", "not a formula"),
    ("Goal: default.\nTakes: deploy\n", "names in backticks"),
    ("Goal: default.\nPlease also deploy.\n", "expected 'Goal:'"),
])
def test_parse_request_rejects_malformed_documents(text, said):
    with pytest.raises(RequestError, match=said):
        parse_request(text)


def test_a_request_may_use_only_names_the_pack_declares(pack):
    validate_request(parse_request(TESTS), pack.pack)
    with pytest.raises(RequestError, match="`site_emailed`, which the pack does not declare"):
        validate_request(parse_request(INVENTED), pack.pack)
    with pytest.raises(RequestError, match="no branch label"):
        validate_request(RequestPiece(takes=["publish"]), pack.pack)
    with pytest.raises(RequestError, match="variable"):
        validate_request(parse_request("Goal: `price` < 500.\n"), pack.pack)


def test_a_request_cannot_give_itself_a_deliverable_or_a_grant(pack):
    validate_request(RequestPiece(given=["is_python_project"]), pack.pack)
    with pytest.raises(RequestError, match="a Tool adds it"):
        validate_request(RequestPiece(given=["tests_pass"]), pack.pack)
    with pytest.raises(RequestError, match="environment grants"):
        validate_request(RequestPiece(given=["needs:cloud_account"]), pack.pack)
    with pytest.raises(RequestError, match="not a predicate of the pack"):
        validate_request(RequestPiece(given=["weather_is_nice"]), pack.pack)


# --------------------------------------------------------------------------
# compose
# --------------------------------------------------------------------------

def decided(pack, piece):
    bound = bind_runtime(compose(pack.pack, piece), pack.bindings, load_runtime(RUNTIME))
    return check(bound.pack)


def test_the_default_piece_composes_to_the_skill_pack_itself(pack):
    assert compose(pack.pack, DEFAULT_PIECE) == pack.pack


def test_compose_sets_the_goal_and_restricts_the_decided_choices(pack):
    out = compose(pack.pack, parse_request(TESTS))
    assert out["goal"] == {"and": ["site_built", "tests_pass"]}
    first, second = (s["choice"] for s in out["protocol"][1:])
    assert list(first["branches"]) == ["python_project"]
    assert first["assumes"] == {"python_project": ["is_python_project"]}
    assert set(second["branches"]) == {"deploy", "skip"}        # not decided: untouched
    assert out["capabilities"] == pack.pack["capabilities"]     # tools are never changed
    validate_pack(out)
    assert pack.pack["goal"] == "site_built"                    # the skill pack is not mutated


def test_one_skill_pack_decides_different_requests_differently(pack):
    assert decided(pack, DEFAULT_PIECE).label == "ACHIEVABLE"
    assert decided(pack, parse_request(TESTS)).label == "ACHIEVABLE"
    refuted = decided(pack, parse_request(DEPLOY))              # no cloud account here
    assert refuted.label == "IMPOSSIBLE" and refuted.reason == "BLOCKED_GUARD"
    wrong_case = RequestPiece(goal="tests_pass", takes=["other_project"])
    assert decided(pack, wrong_case).label == "IMPOSSIBLE"


def test_a_given_fact_holds_from_the_start(pack):
    piece = RequestPiece(goal="tests_pass", given=["is_python_project"], takes=["other_project"])
    assert "is_python_project" in compose(pack.pack, piece)["init_true"]


def test_compose_drops_goal_markers_when_the_goal_changes():
    p = parse_ce_detailed(
        "Skill `s`.\nTool `a` (owner `agent`): via `bash`; adds `x`.\n"
        "Tool `b` (owner `agent`): via `bash`; adds `y`.\nGoal: `x`.\nProtocol:\n"
        "  - `agent` uses `a`.\n  - checkpoint: `x`.\n  - `agent` uses `b`.\n")
    assert {"goal": "x"} in p.pack["protocol"]
    out = compose(p.pack, RequestPiece(goal="y"))
    assert [next(iter(s)) for s in out["protocol"]] == ["act", "act"]
    assert compose(p.pack, RequestPiece(goal="x")) == p.pack


# --------------------------------------------------------------------------
# The request's own logic: Uses and Tool lines
# --------------------------------------------------------------------------

REPORT = ("Request.\nGoal: `site_built` and `report_saved`.\nGiven: none.\nTakes: none.\n"
          "Uses: `build_site`.\n"
          "Tool `save_report` (owner `agent`): via `bash`; requires `site_built`; "
          "adds `report_saved`.\nNot covered: none.\n")
UPLOAD = REPORT.replace("via `bash`;", "via `bash`; needs `storage_credential`;")


def decided_piece(pack, piece):
    bound = bind_runtime(compose(pack.pack, piece),
                         staged.compose_bindings(pack.bindings, piece), load_runtime(RUNTIME))
    return check(bound.pack)


def test_a_request_declares_its_own_tool_in_ce(pack):
    piece = parse_request(REPORT)
    assert piece.uses == ["build_site"] and list(piece.tools) == ["save_report"]
    assert piece.tools["save_report"]["pre"] == "site_built"
    assert piece.bindings["save_report"]["via"] == "bash"
    out = compose(pack.pack, piece)
    assert out["protocol"][-1] == {"act": {"cap": "save_report", "by": "agent"}}
    assert out["capabilities"]["build_site"] == pack.pack["capabilities"]["build_site"]
    assert decided_piece(pack, piece).admissible


def test_what_the_request_itself_needs_reaches_the_checker(pack):
    refuted = decided_piece(pack, parse_request(UPLOAD))        # no such credential here
    assert refuted.label == "IMPOSSIBLE" and refuted.reason == "BLOCKED_GUARD"


def test_steps_the_request_does_not_depend_on_are_left_out():
    p = parse_ce_detailed(
        "Skill `s`.\nRoles: `agent`.\n"
        "Tool `install_cli` (owner `agent`): via `desktop_installer`; adds `cli_installed`.\n"
        "Tool `write_code` (owner `agent`): via `bash`; adds `code_written`.\n"
        "Goal: `code_written`.\nProtocol:\n"
        "  - `agent` uses `install_cli`.\n  - `agent` uses `write_code`.\n")
    rt = load_runtime(RUNTIME)
    # the skill's own protocol needs a tool this runtime lacks
    assert not check(bind_runtime(p.pack, p.bindings, rt).pack).admissible
    piece = parse_request("Goal: `code_written`.\nUses: `write_code`.\n")
    out = compose(p.pack, piece)
    assert out["protocol"] == [{"act": {"cap": "write_code", "by": "agent"}}]
    assert check(bind_runtime(out, p.bindings, rt).pack).admissible
    # a request that does use the missing tool is still refuted
    needs_cli = parse_request("Goal: `cli_installed`.\nUses: `install_cli`.\n")
    assert check(bind_runtime(compose(p.pack, needs_cli), p.bindings, rt).pack).refuted
    # without a Uses line nothing is left out
    assert compose(p.pack, parse_request("Goal: default.\n")) == p.pack


def test_a_step_a_used_tool_depends_on_is_kept():
    p = parse_ce_detailed(
        "Skill `s`.\nRoles: `agent`.\n"
        "Tool `fetch` (owner `agent`): via `bash`; adds `data_fetched`.\n"
        "Tool `lint` (owner `agent`): via `bash`; adds `linted`.\n"
        "Tool `report` (owner `agent`): via `bash`; requires `data_fetched`; adds `reported`.\n"
        "Goal: `reported` and `linted`.\nProtocol:\n"
        "  - `agent` uses `fetch`.\n  - `agent` uses `lint`.\n  - `agent` uses `report`.\n")
    out = compose(p.pack, parse_request("Goal: `reported`.\nUses: `report`.\n"))
    assert [s["act"]["cap"] for s in out["protocol"]] == ["fetch", "report"]
    assert check(out).admissible


@pytest.mark.parametrize("line, said", [
    ("Tool `build_site` (owner `agent`): via `bash`; adds `x`.", "already a Tool of the pack"),
    ("Tool `t` (owner `agent`): adds `x`.", "no 'via' clause"),
    ("Tool `t` (owner `agent`): via `bash`.", "adds nothing"),
    ("Tool `t` (owner `robot`): via `bash`; adds `x`.", "no Role of the pack"),
    ("Tool `t` (owner `agent`): via `bash`; requires `ghost`; adds `x`.", "requires `ghost`"),
    ("Uses: `ghost_tool`.", "no Tool of the pack"),
])
def test_request_tools_are_checked_against_the_pack(pack, line, said):
    with pytest.raises(RequestError, match=said):
        validate_request(parse_request("Goal: default.\n" + line + "\n"), pack.pack)


def test_a_request_cannot_give_what_its_own_tool_adds(pack):
    piece = parse_request(REPORT.replace("Given: none.", "Given: `report_saved`."))
    with pytest.raises(RequestError, match="a Tool adds it"):
        validate_request(piece, pack.pack)


def test_the_request_prompt_lists_the_runtime(model):
    model.piece = REPORT
    out = decide_request(SKILL, "Build it and save a size report.", RUNTIME, mode="staged")
    system = model.calls[1][1]
    assert "RUNTIME `developer-sandbox`" in system and "`reply`" in system
    assert out["status"] == "composed" and out["verdict"].admissible
    assert "save_report" in out["pack"]["capabilities"]


# --------------------------------------------------------------------------
# The two modes
# --------------------------------------------------------------------------

def test_joint_is_the_default_and_is_the_original_prompt(model):
    out = decide_request(SKILL, REQUEST, RUNTIME)
    assert out["mode"] == out["status"] == "joint" and kinds(model) == ["joint"]
    _, system, user = model.calls[0]
    assert (system, user) == ce_runtime_messages(
        staged.join_text(SKILL, REQUEST), load_runtime(RUNTIME), version="p2g+")
    assert out["verdict"].label == "ACHIEVABLE" and out["pack"]["name"] == "joint"


def test_staged_compacts_the_skill_alone_then_reads_the_request(model):
    out = decide_request(SKILL, REQUEST, RUNTIME, mode="staged")
    assert out["status"] == "composed" and kinds(model) == ["skill", "request"]
    (_, skill_system, skill_user), (_, _, request_user) = model.calls
    assert SKILL in skill_user and REQUEST not in skill_user
    assert CE_SKILL_WIDE_RULE in skill_system and CE_CORE_DELIVERABLE_RULE not in skill_system
    assert REQUEST in request_user and SKILL not in request_user
    assert PACK_CE.strip() in request_user
    assert out["piece"].takes == ["python_project"]
    # the `deploy` branch this runtime cannot run is pruned, not held against the request
    assert out["verdict"].admissible and out["bound"].pruned == ["agent:deploy"]
    assert out["pack"]["goal"] == {"and": ["site_built", "tests_pass"]}


def test_the_skill_pack_is_compacted_once_and_reused(model, tmp_path):
    first = decide_request(SKILL, REQUEST, RUNTIME, mode="staged", cache_dir=tmp_path)
    model.piece = DEPLOY
    second = decide_request(SKILL, "Deploy my site.", RUNTIME, mode="staged",
                            cache_dir=tmp_path)
    assert kinds(model) == ["skill", "request", "request"]
    assert not first["skill"]["cached"] and second["skill"]["cached"]
    assert first["verdict"].label == "ACHIEVABLE" and second["verdict"].label == "IMPOSSIBLE"
    entry, = tmp_path.glob("*.json")
    assert json.loads(entry.read_text(encoding="utf-8"))["ce_text"] == PACK_CE


def test_another_skill_or_runtime_is_another_cache_entry(model, tmp_path):
    decide_request(SKILL, None, RUNTIME, mode="staged", cache_dir=tmp_path)
    decide_request(SKILL + "More.\n", None, RUNTIME, mode="staged", cache_dir=tmp_path)
    decide_request(SKILL, None, "claude-code-cloud", mode="staged", cache_dir=tmp_path)
    assert kinds(model) == ["skill"] * 3 and len(list(tmp_path.glob("*.json"))) == 3


def test_a_damaged_cache_entry_is_compacted_again(model, tmp_path):
    decide_request(SKILL, None, RUNTIME, mode="staged", cache_dir=tmp_path)
    entry, = tmp_path.glob("*.json")
    entry.write_text('{"schema": "skillc.skill_pack/1", "ce_text": "Skill"}', encoding="utf-8")
    out = decide_request(SKILL, None, RUNTIME, mode="staged", cache_dir=tmp_path)
    assert kinds(model) == ["skill", "skill"] and not out["skill"]["cached"]


def test_staged_without_a_request_decides_the_skill_on_its_own_goal(model):
    out = decide_request(SKILL, None, RUNTIME, mode="staged")
    assert kinds(model) == ["skill"] and out["piece"] == DEFAULT_PIECE
    assert out["status"] == "composed" and out["verdict"].label == "ACHIEVABLE"


def test_an_uncovered_request_falls_back_to_joint_by_default(model):
    model.piece = EMAIL
    out = decide_request(SKILL, "Build it and e-mail it to my reviewer.", RUNTIME, mode="staged")
    assert out["status"] == "fallback" and kinds(model) == ["skill", "request", "joint"]
    assert out["uncovered"] == "e-mailing the site to a reviewer"
    assert out["pack"]["name"] == "joint" and out["verdict"].label == "ACHIEVABLE"


def test_an_uncovered_request_is_never_a_refutation(model):
    model.piece = EMAIL
    out = decide_request(SKILL, "Build it and e-mail it.", RUNTIME, mode="staged",
                         on_uncovered="abstain")
    v = out["verdict"]
    assert out["status"] == "abstained" and kinds(model) == ["skill", "request"]
    assert v.unknown and not v.refuted and not v.admissible
    assert v.reason == staged.NOT_COVERED and v.label == "UNKNOWN"


def test_an_invented_name_gets_one_retry_with_the_error(model):
    model.piece = [INVENTED, TESTS]
    out = decide_request(SKILL, REQUEST, RUNTIME, mode="staged")
    assert out["status"] == "composed" and kinds(model) == ["skill", "request", "request"]
    retry = model.calls[2][2]
    assert "`site_emailed`, which the pack does not declare" in retry
    assert [r["ok"] for r in out["request"]["rounds"]] == [False, True]


def test_a_piece_that_stays_invalid_counts_as_uncovered(model):
    model.piece = [INVENTED, INVENTED]
    out = decide_request(SKILL, REQUEST, RUNTIME, mode="staged", on_uncovered="abstain")
    assert out["status"] == "abstained" and "site_emailed" in out["uncovered"]
    assert out["verdict"].unknown


def test_tokens_are_summed_over_every_call(model, monkeypatch):
    def fake(system, user, model_name, timeout):
        providers._record_usage({"input_tokens": 100, "output_tokens": 10})
        return fenced("request", TESTS) if user.startswith("Pack:") else fenced("ce", PACK_CE)
    monkeypatch.setattr(providers, "anthropic_complete", fake)
    out = decide_request(SKILL, REQUEST, RUNTIME, mode="staged")
    assert out["tokens"] == {"calls": 2, "input_tokens": 200, "output_tokens": 20}


def test_the_mode_can_come_from_the_environment(model, monkeypatch):
    monkeypatch.setenv(staged.MODE_ENV, "staged")
    assert decide_request(SKILL, REQUEST, RUNTIME)["mode"] == "staged"
    assert decide_request(SKILL, REQUEST, RUNTIME, mode="joint")["mode"] == "joint"
    with pytest.raises(ValueError, match="unknown compaction mode"):
        decide_request(SKILL, REQUEST, RUNTIME, mode="both")
    with pytest.raises(ValueError, match="unknown on_uncovered"):
        decide_request(SKILL, REQUEST, RUNTIME, mode="staged", on_uncovered="refute")


def test_the_skill_prompt_differs_from_the_joint_one_only_in_rule_10():
    rt = load_runtime(RUNTIME)
    joint_system, joint_user = ce_runtime_messages(SKILL, rt, version="p2g+")
    skill_system, skill_user = ce_skill_messages(SKILL, rt, version="p2g+")
    assert skill_user == joint_user
    assert skill_system == joint_system.replace(CE_CORE_DELIVERABLE_RULE, CE_SKILL_WIDE_RULE)


# --------------------------------------------------------------------------
# skillc check
# --------------------------------------------------------------------------

@pytest.fixture
def files(tmp_path):
    skill, request = tmp_path / "SKILL.md", tmp_path / "request.txt"
    skill.write_text(SKILL, encoding="utf-8")
    request.write_text(REQUEST, encoding="utf-8")
    return str(skill), str(request), str(tmp_path / "packs")


def run(capsys, *argv) -> tuple[int, dict]:
    code = main(["check", *argv, "--json"])
    return code, json.loads(capsys.readouterr().out)


def test_check_staged(model, files, capsys):
    skill, request, cache = files
    args = (skill, "--llm", "--runtime", RUNTIME, "--no-rdet", "--request", request,
            "--compaction", "staged", "--pack-cache", cache)
    code, out = run(capsys, *args)
    assert code == 0 and out["verdict"] == "ACHIEVABLE"
    assert out["compaction"]["mode"] == "staged" and out["compaction"]["status"] == "composed"
    assert out["compaction"]["skill_pack"] == "compacted"
    assert out["compaction"]["request_piece"]["takes"] == ["python_project"]
    code, out = run(capsys, *args)
    assert out["compaction"]["skill_pack"] == "cached"
    assert kinds(model) == ["skill", "request", "request"]


def test_check_with_a_request_is_joint_unless_asked(model, files, capsys):
    skill, request, _ = files
    code, out = run(capsys, skill, "--llm", "--runtime", RUNTIME, "--no-rdet",
                    "--request", request)
    assert code == 0 and out["compaction"]["mode"] == "joint" and kinds(model) == ["joint"]


def test_check_without_the_new_options_is_the_original_path(model, files, capsys):
    skill, _, _ = files
    code, out = run(capsys, skill, "--llm", "--runtime", RUNTIME, "--no-rdet")
    assert "compaction" not in out and kinds(model) == ["skill"]
    _, system, user = model.calls[0]
    assert (system, user) == ce_runtime_messages(SKILL, load_runtime(RUNTIME), version="p2g+")


def test_check_refuses_a_request_without_the_model_path(files, capsys):
    skill, request, _ = files
    assert main(["check", skill, "--request", request]) != 0
    assert "--request and --compaction need --llm and --runtime" in capsys.readouterr().err


# --------------------------------------------------------------------------
# The claude-code provider (the Claude Code CLI under a subscription)
# --------------------------------------------------------------------------

def cli(monkeypatch, result: dict, seen: list):
    def run(argv, **kw):
        system = open(argv[argv.index("--system-prompt-file") + 1], encoding="utf-8").read()
        seen.append({"argv": argv, "system": system, "user": kw["input"], "cwd": kw["cwd"]})
        return type("Done", (), {"returncode": 0, "stdout": json.dumps(result), "stderr": ""})()
    monkeypatch.setattr(providers.shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(providers.subprocess, "run", run)


def test_claude_code_provider_scrubs_urls_and_runs_without_tools(monkeypatch):
    seen: list = []
    cli(monkeypatch, {"is_error": False, "result": "see [url-1]",
                      "modelUsage": {"claude-sonnet-5": {}},
                      "usage": {"input_tokens": 3, "output_tokens": 5,
                                "cache_creation_input_tokens": 40}}, seen)
    with providers.metered() as usage:
        reply = providers.complete("claude-code", "Be brief.",
                                   "Read https://example.com/a and mail bob@example.com.",
                                   "claude-sonnet-5", 30, json_mode=False)
    call, = seen
    assert "example.com" not in call["user"] and "[url-1]" in call["user"]
    assert call["system"] == "Be brief."
    argv = call["argv"]
    assert argv[argv.index("--tools") + 1] == "" and "--strict-mcp-config" in argv
    assert argv[argv.index("--model") + 1] == "claude-sonnet-5"
    assert reply == "see https://example.com/a"            # originals restored in the reply
    assert usage == [{"input_tokens": 3, "output_tokens": 5, "cache_read_input_tokens": 0,
                      "cache_creation_input_tokens": 40}]


def test_claude_code_provider_refuses_another_model_and_errors(monkeypatch):
    cli(monkeypatch, {"is_error": False, "result": "x", "modelUsage": {"other": {}}}, [])
    with pytest.raises(RuntimeError, match="served by"):
        providers.claude_code_complete("s", "u", "claude-sonnet-5", 30)
    cli(monkeypatch, {"is_error": True, "result": "Authentication error"}, [])
    with pytest.raises(RuntimeError, match="reported an error"):
        providers.claude_code_complete("s", "u", "claude-sonnet-5", 30)


def test_claude_code_provider_needs_the_opt_in(monkeypatch):
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS", raising=False)
    with pytest.raises(providers.ModelCallsDisabled):
        providers.claude_code_complete("s", "u", "claude-sonnet-5", 30)
