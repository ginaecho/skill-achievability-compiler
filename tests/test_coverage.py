"""frontend/coverage.py: the checked reading for runtimes where only listed tools act.

No network and no model: the provider is replaced by a stub.
"""
from __future__ import annotations

import json

import pytest

from skillc.frontend import coverage as cov
from skillc.frontend.runtime import Runtime

REQUEST = ("Prepare a report on climate change.\n1. Collect the scientific data.\n"
           "2. Write the report.\n3. Translate the report into French.")
RT = Runtime.from_dict({
    "name": "closed", "description": "", "own_answer": False,
    "tools": {"DataTool": "for collecting and analyzing scientific data",
              "WritingTool": "for writing reports",
              "Finish": "used to end the task"}})


def reply(*steps):
    return json.dumps({"steps": [dict(zip(("quote", "tool", "evidence"), s)) for s in steps]})


GOOD = reply(("Collect the scientific data", "DataTool", "collecting and analyzing scientific data"),
             ("Write the report", "WritingTool", "writing reports"),
             ("Translate the report into French", None, ""))


def test_a_checked_reply_becomes_steps():
    steps = cov.parse_coverage(GOOD, REQUEST, RT)
    assert [s.tool for s in steps] == ["DataTool", "WritingTool", None]


@pytest.mark.parametrize("bad, said", [
    (reply(("Publish the report online", None, "")), "not copied from the request"),
    (reply(("Write the report", "Translator", "translates")), "not a listed tool"),
    (reply(("Translate the report into French", "WritingTool", "translates text")),
     "not copied from the description"),
    (reply(("Write the report", "WritingTool", "")), "not copied from the description"),
    ('{"steps": []}', "non-empty list"),
    ("no json here", "no JSON object"),
])
def test_a_reply_that_cannot_be_checked_is_rejected(bad, said):
    with pytest.raises(cov.CoverageError, match=said):
        cov.parse_coverage(bad, REQUEST, RT)


def test_quotes_are_compared_without_case_and_line_breaks():
    steps = cov.parse_coverage(reply(("collect the   scientific\ndata", None, "")), REQUEST, RT)
    assert steps[0].tool is None


def test_a_step_without_a_tool_is_a_grounded_refutation_naming_the_request():
    out = cov.decide_steps(cov.parse_coverage(GOOD, REQUEST, RT), REQUEST)
    v = out["verdict"]
    assert (v.label, v.reason) == ("IMPOSSIBLE", "MISSING_CAPABILITY")
    assert out["missing"] == ["Translate the report into French"]
    assert not v.admissible


def test_every_step_with_a_tool_is_achievable():
    steps = cov.parse_coverage(GOOD, REQUEST, RT)[:2]
    v = cov.decide_steps(steps, REQUEST)["verdict"]
    assert v.label == "ACHIEVABLE" and v.admissible


def test_an_open_runtime_lets_the_reply_perform_a_reporting_step(monkeypatch):
    open_rt = Runtime.from_dict({"name": "open", "description": "",
                                 "tools": {"DataTool": "for collecting scientific data"}})
    system, user = cov.coverage_messages("Collect the data. Tell me what you found.", open_rt)
    assert system == cov.COVERAGE_OPEN_SYSTEM and "- reply:" in user
    assert cov.coverage_messages("x", RT)[0] == cov.COVERAGE_SYSTEM
    request = "Collect the data. Tell me what you found."
    steps = cov.parse_coverage(reply(("Collect the data", "DataTool", "collecting scientific data"),
                                     ("Tell me what you found", "reply", "the agent's own answer")),
                               request, open_rt)
    assert [s.tool for s in steps] == ["DataTool", "reply"]
    with pytest.raises(cov.CoverageError, match="not a listed tool"):
        cov.parse_coverage(reply(("Tell me what you found", "reply", "answer")), request, RT)


def test_the_frozen_closed_prompt_is_unchanged():
    import hashlib
    digest = hashlib.sha256((cov.COVERAGE_SYSTEM + cov.RETRY).encode()).hexdigest()
    assert digest.startswith("4f7669d6")


def test_one_correction_round_then_a_verdict(monkeypatch):
    replies = iter([reply(("Publish it", None, "")), GOOD])
    prompts = []

    def fake(provider, system, user, model, timeout, **_):
        prompts.append(user)
        return next(replies)

    monkeypatch.setattr(cov.providers, "complete", fake)
    out = cov.decide_coverage(REQUEST, RT, provider="anthropic")
    assert [r["ok"] for r in out["rounds"]] == [False, True]
    assert "not copied from the request" in prompts[1]
    assert out["verdict"].label == "IMPOSSIBLE"
    assert "Finish" in prompts[0]


def test_no_checked_reading_gives_no_verdict(monkeypatch):
    monkeypatch.setattr(cov.providers, "complete", lambda *a, **k: "not json")
    out = cov.decide_coverage(REQUEST, RT, provider="anthropic", retries=1)
    assert out["verdict"] is None and out["error"]
    assert len(out["rounds"]) == 2


def test_describe_lists_what_performs_each_step():
    out = cov.decide_steps(cov.parse_coverage(GOOD, REQUEST, RT), REQUEST)
    out["steps"] = [s.to_dict() for s in cov.parse_coverage(GOOD, REQUEST, RT)]
    text = cov.describe(out)
    assert "NO LISTED TOOL" in text and "WritingTool (writing reports)" in text
