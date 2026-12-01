"""scripts/question_frontend.py and question_eval.py, with stubbed model replies only."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


qf = _load("question_frontend")
qe = _load("question_eval")

GAS = ("The gas station is a 10-minute walk from my home. Driving takes 20 minutes because of "
       "traffic control. Should I walk or drive?")
CE = {name: (ROOT / "examples" / "controlled-english" / f"{name}.ce").read_text(encoding="utf-8")
      for name in ("gas_refuel", "gas_snack", "gas_snack_within_10")}
OPTS = [{"id": "walk", "text": "walk"}, {"id": "drive", "text": "drive"}]


def stub(purposes, worlds, log=None):
    """A model stand-in: step 1 returns `purposes`; step 2 the document for the purpose."""
    def complete(system, user, json_mode):
        if log is not None:
            log.append(user)
        if json_mode:
            return json.dumps({"options": OPTS, "purposes": purposes}), {"input_tokens": 10,
                                                                         "output_tokens": 5}
        purpose = re.search(r"Purpose: (.*)", user).group(1).strip()
        doc = worlds[purpose]
        return (doc if callable(doc) is False else doc(user)), {"input_tokens": 100,
                                                                "output_tokens": 50}
    return complete


def test_refuel_gives_drive():
    call = qf.Caller(complete=stub(["refuel the car"], {"refuel the car": CE["gas_refuel"]}))
    res = qf.answer_question(GAS, call=call)
    assert res["answer"] == "drive"
    cells = res["table"]["refuel the car"]
    assert cells["walk"]["verdict"] == "IMPOSSIBLE" and cells["walk"]["unmet"] == ["car_at_station"]
    assert cells["drive"]["verdict"] == "ACHIEVABLE" and cells["drive"]["quantities"] == {"minutes": 20}
    assert len(call.calls) == 2 and call.totals()["input_tokens"] == 110


def test_snack_as_second_purpose_gives_depends():
    worlds = {"refuel the car": CE["gas_refuel"], "buy a snack": CE["gas_snack"]}
    res = qf.answer_question(GAS, call=qf.Caller(complete=stub(list(worlds), worlds)))
    assert res["answer"] == "depends"
    assert res["by_purpose"] == {"refuel the car": "drive", "buy a snack": "walk"}
    assert "it depends" in res["explanation"]
    assert "car_at_station" in res["explanation"]


def test_snack_within_ten_minutes_gives_walk():
    worlds = {"buy a snack, there within 10 minutes": CE["gas_snack_within_10"]}
    res = qf.answer_question(GAS, call=qf.Caller(complete=stub(list(worlds), worlds)))
    assert res["answer"] == "walk"
    assert res["table"]["buy a snack, there within 10 minutes"]["drive"]["verdict"] == "IMPOSSIBLE"


def test_option_plans_keep_tools_goal_and_facts():
    from skillc.frontend.ce import compile_ce
    pack = compile_ce(CE["gas_refuel"])
    plans = qf.option_plans(pack, OPTS)
    assert [s["act"]["cap"] for s in plans["walk"]["protocol"]] == ["walk", "refuel"]
    assert [s["act"]["cap"] for s in plans["drive"]["protocol"]] == ["drive", "refuel"]
    for p in plans.values():
        assert p["capabilities"] == pack["capabilities"] and p["goal"] == pack["goal"]
        assert p["init_true"] == pack["init_true"]
    # steps around the choice are kept
    pre = {"act": {"cap": "walk", "by": "me"}}
    wrapped = {**pack, "protocol": [pre, *pack["protocol"]]}
    assert qf.option_plans(wrapped, OPTS)["drive"]["protocol"][0] == pre
    with pytest.raises(ValueError):
        qf.option_plans({**pack, "protocol": [pre]}, OPTS)
    assert qf.option_plans(pack, [*OPTS, {"id": "bus", "text": "bus"}])["bus"] is None


def _cell(v, minutes=None):
    return {"verdict": v, "reason": "", "unmet": [],
            "quantities": {} if minutes is None else {"minutes": minutes}}


@pytest.mark.parametrize("table, answer", [
    ({"p": {"a": _cell("ACHIEVABLE", 5), "b": _cell("IMPOSSIBLE")}}, "a"),
    ({"p": {"a": _cell("ACHIEVABLE", 5), "b": _cell("IMPOSSIBLE")},
      "q": {"a": _cell("ACHIEVABLE", 9), "b": _cell("ACHIEVABLE", 1)}}, "depends"),
    ({"p": {"a": _cell("ACHIEVABLE", 30), "b": _cell("ACHIEVABLE", 12)},
      "q": {"a": _cell("ACHIEVABLE", 30), "b": _cell("ACHIEVABLE", 12)}}, "b"),
    ({"p": {"a": _cell("ACHIEVABLE"), "b": _cell("ACHIEVABLE")}}, "equivalent"),
    ({"p": {"a": _cell("ACHIEVABLE", 4), "b": _cell("ACHIEVABLE", 4)}}, "equivalent"),
    ({"p": {"a": _cell("IMPOSSIBLE"), "b": _cell("IMPOSSIBLE")}}, "none"),
    ({"p": {"a": _cell("ACHIEVABLE", 5), "b": _cell("IMPOSSIBLE")},
      "q": {"a": _cell("ACHIEVABLE", 5), "b": _cell("ACHIEVABLE", 8)}}, "a"),
])
def test_answer_rule(table, answer):
    assert qf.decide(table)["answer"] == answer


def test_parse_failure_gets_one_located_retry():
    replies = iter(["```ce\nSkill `x`.\nRoles: `me`\n```", CE["gas_refuel"]])
    seen = []

    def complete(system, user, json_mode):
        seen.append(user)
        if json_mode:
            return json.dumps({"options": OPTS, "purposes": ["refuel the car"]}), {}
        return next(replies), {}

    res = qf.answer_question(GAS, call=qf.Caller(complete=complete))
    assert res["answer"] == "drive" and res["worlds"][0]["retried"]
    assert "rejected by the deterministic parser" in seen[-1] and "line" in seen[-1]


def test_baseline_answer_line_is_parsed():
    for reply, answer in (("Hmm.\nANSWER: Drive", "drive"), ("x\n**ANSWER:** depends.", "depends"),
                          ("no line", "parse_error")):
        b = qf.baseline(GAS, call=qf.Caller(complete=lambda s, u, j, r=reply: (r, {})))
        assert b["answer"] == answer
    assert qe.match_option("Drive.", ["walk", "drive"]) == "drive"
    assert qe.match_option("I would drive", ["walk", "drive"]) == "drive"
    assert qe.match_option("parse_error", ["walk", "drive"]) == "parse_error"


ITEM = {"id": "gas", "kind": "trap", "question": GAS, "options": ["walk", "drive"],
        "purpose": "refuel the car", "answer": "drive", "cue_option": "walk",
        "hidden_requirement": "the car must be at the station",
        "by_purpose": {"refuel the car": "drive"}}


def test_the_key_never_reaches_the_arms():
    seen = []

    def front(question, **kw):
        seen.append(("front", question, kw.keys()))
        return {"answer": "drive", "options": OPTS, "purposes": ["p"],
                "table": {"p": {"walk": _cell("IMPOSSIBLE"), "drive": _cell("ACHIEVABLE")}},
                "worlds": []}

    def base(question, **kw):
        seen.append(("base", question, kw.keys()))
        return {"answer": "walk", "reply": "ANSWER: walk"}

    row = qe.run_item(ITEM, "stub", frontend=front, base=base)
    shown = GAS + "\nOptions: " + "; ".join(ITEM["options"])   # the question and its options
    assert [s[1] for s in seen] == [shown, shown]
    assert all(set(s[2]) == {"call"} for s in seen)
    assert row["frontend"]["correct"] and not row["baseline"]["correct"]
    assert row["frontend"]["cue_refuted"] is True


def test_model_text_carries_no_key_field():
    log = []
    worlds = {"refuel the car": CE["gas_refuel"]}
    qe.run_item(ITEM, "stub", complete=stub(["refuel the car"], worlds, log))
    for user in log:
        assert ITEM["hidden_requirement"] not in user
        assert "cue_option" not in user and "by_purpose" not in user


def test_eval_report_on_stubbed_rows():
    worlds = {"refuel the car": CE["gas_refuel"]}
    rows = [qe.run_item(ITEM, "stub", complete=stub(["refuel the car"], worlds))]
    s = qe.summarize(rows)
    assert s["frontend"]["overall"]["correct"] == 1
    assert s["frontend"]["hidden_requirement_modeled"] == {"n": 1, "yes": 1}
    text = qe.report(s, rows, {"set": "x", "model": "stub", "repeats": 1, "items": 1,
                               "stamp": "t", "prompts_hash": qf.prompts_hash()})
    assert qf.prompts_hash() in text and "| trap |" in text


def test_failures_count_as_wrong():
    def boom(question, **kw):
        raise RuntimeError("model down")
    row = qe.run_item(ITEM, "stub", frontend=boom, base=boom)
    assert row["frontend"]["answer"] == "error" and not row["frontend"]["correct"]
    assert row["baseline"]["answer"] == "error" and not row["baseline"]["correct"]


def test_no_model_call_without_the_opt_in(monkeypatch):
    from skillc.frontend.providers import ModelCallsDisabled
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS", raising=False)
    with pytest.raises(qf.ModelUnavailable):
        qf.prepare_environment()
    with pytest.raises(ModelCallsDisabled):
        qf.Caller()("purposes", "s", "u", True)
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
    with pytest.raises(qf.ModelUnavailable):
        qf.prepare_environment()


def test_prompts_are_clean_and_hashed():
    from skillc.frontend.urlguard import find_urls
    for text in (qf.PURPOSES_SYSTEM, qf.WORLD_SYSTEM, qf.BASELINE_USER):
        assert find_urls(text) == []
    assert "gas" not in qf.WORLD_EXAMPLE.lower() and "car" not in qf.WORLD_EXAMPLE.lower().split()
    assert re.fullmatch(r"[0-9a-f]{64}", qf.prompts_hash())


# --- the Copilot subscription provider ----------------------------------------------------

def test_copilot_calls_go_through_the_guarded_session(tmp_path, monkeypatch):
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "test-token")
    seen = []

    def session(system, user, model, timeout, *, directory, token):
        seen.append((model, directory.name, token))
        return "ok", {"usage_native": [{"isByok": False, "inputTokens": 40, "outputTokens": 3}]}

    call = qf.Caller(provider="copilot", artifacts=tmp_path / "run", session=session)
    assert call.model == "gpt-6.2-sol"
    assert call("purposes", "s", "u", True) == "ok" and call("world", "s", "u", False) == "ok"
    assert seen == [("gpt-6.2-sol", "call-001", "test-token"),
                    ("gpt-6.2-sol", "call-002", "test-token")]
    assert call.totals()["input_tokens"] == 80 and call.totals()["output_tokens"] == 6
    assert "test-token" not in json.dumps([call.calls, call.receipts])


def test_copilot_refuses_a_session_that_is_not_the_subscription(tmp_path, monkeypatch):
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "test-token")

    def session(system, user, model, timeout, *, directory, token):
        return "ok", {"usage_native": [{"isByok": True}]}

    with pytest.raises(RuntimeError, match="subscription"):
        qf.Caller(provider="copilot", artifacts=tmp_path / "run", session=session)(
            "purposes", "s", "u", True)


def test_copilot_needs_the_cli_and_a_sign_in(monkeypatch):
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    monkeypatch.delenv("COPILOT_GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", "")
    monkeypatch.setattr(qf.shutil, "which", lambda name: None)
    with pytest.raises(qf.ModelUnavailable, match="Copilot CLI is not installed"):
        qf.prepare_environment("copilot")
    monkeypatch.setattr(qf.shutil, "which", lambda name: "/bin/x" if name == "copilot" else None)
    with pytest.raises(qf.ModelUnavailable, match="GitHub CLI"):
        qf.prepare_environment("copilot")
    with pytest.raises(qf.ModelUnavailable):
        qf.prepare_environment("no-such-provider")
