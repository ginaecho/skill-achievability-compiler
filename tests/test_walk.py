"""skillc.walk: checking a task one step at a time while it runs.

No network and no model: agents are scripted functions.
"""
from __future__ import annotations

import random

import pytest

from skillc.pack import validate_pack
from skillc.walk import ScriptedEnvironment, Step, Walker, run

TOOLS = {"search": "lookup", "verify_fare": "verify", "pay": "commit", "email": "commit"}
RESULTS = {"search": {"flight": "LH1"}, "verify_fare": {"ok": True}, "pay": {"paid": True},
           "email": {"sent": True}}


def scripted(moves):
    """An agent that plays `moves` in order and skips a move after a refusal of it."""
    queue = list(moves)

    def agent(turns):
        return queue.pop(0) if queue else {"final": "", "outcome": "cannot_complete"}
    return agent


def test_unknown_kind_is_rejected():
    with pytest.raises(ValueError):
        Walker({"x": "write"})


def test_residual_pack_passes_the_schema_gate():
    w = Walker(TOOLS)
    w.observe("search", True)
    validate_pack(w.residual_pack(Step("pay", ("search",), ("email",))))


def test_a_tool_the_runtime_lacks_is_refused():
    d = Walker(TOOLS).propose({"tool": "fax"})
    assert (d.allowed, d.reason, d.names) == (False, "MISSING_CAPABILITY", ("fax",))


def test_a_lookup_with_an_unread_remainder_is_allowed_but_not_closed():
    d = Walker(TOOLS).propose({"tool": "search"})
    assert d.allowed and not d.closed


def test_a_later_step_that_is_missing_is_refuted_at_the_first_step():
    # The flight example: without an email tool the task is refused before search runs.
    w = Walker({k: v for k, v in TOOLS.items() if k != "email"})
    d = w.propose({"tool": "search", "then": ["verify_fare", "pay", "email"]})
    assert (d.allowed, d.reason, d.names) == (False, "MISSING_CAPABILITY", ("email",))
    assert d.verdict == "IMPOSSIBLE"


def test_commit_needs_its_results_observed_first():
    w = Walker(TOOLS)
    d = w.propose({"tool": "pay", "needs": ["verify_fare"], "then": ["email"]})
    assert (d.allowed, d.reason) == (False, "NEEDS_NOT_OBSERVED")
    w.observe("verify_fare", True)
    assert w.propose({"tool": "pay", "needs": ["verify_fare"], "then": ["email"]}).allowed


def test_commit_needs_the_remainder_stated():
    w = Walker(TOOLS)
    w.observe("verify_fare", True)
    d = w.propose({"tool": "pay", "needs": ["verify_fare"]})
    assert (d.allowed, d.reason) == (False, "REMAINDER_NOT_STATED")
    closed = w.propose({"tool": "pay", "needs": ["verify_fare"], "then": []})
    assert closed.allowed and closed.closed and closed.verdict == "ACHIEVABLE"


def test_repeated_failure_withdraws_a_tool_and_blocks_what_relies_on_it():
    w = Walker(TOOLS, max_failures=2)
    w.observe("verify_fare", False, "Internal server error")
    assert w.usable("verify_fare")
    w.observe("verify_fare", False, "Internal server error")
    assert not w.usable("verify_fare")
    d = w.propose({"tool": "pay", "needs": ["verify_fare"], "then": []})
    assert (d.allowed, d.reason, d.names) == (False, "WITHDRAWN", ("verify_fare",))
    assert "Internal server error" in d.detail


def test_a_success_clears_the_failure_count():
    w = Walker(TOOLS, max_failures=2)
    w.observe("search", False, "timeout")
    w.observe("search", True)
    w.observe("search", False, "timeout")
    assert w.usable("search")


def test_done_needs_the_results_the_answer_relies_on():
    w = Walker(TOOLS)
    assert not w.finish("done", ("search",)).allowed
    w.observe("search", True)
    assert w.finish("done", ("search",)).allowed
    assert Walker(TOOLS).finish("cannot_complete", ("search",)).allowed


FULL = [{"tool": "search", "args": {}},
        {"tool": "verify_fare", "needs": ["search"]},
        {"tool": "pay", "needs": ["verify_fare"], "then": ["email"]},
        {"tool": "email", "needs": ["pay"], "then": []},
        {"final": "booked", "outcome": "done", "relies_on": ["pay", "email"]}]


def test_a_feasible_run_completes_with_and_without_the_walker():
    for checked in (True, False):
        trace, walker = run(scripted(FULL), ScriptedEnvironment(RESULTS), TOOLS, checked=checked)
        assert trace.outcome == "done"
        assert trace.executed == ["search", "verify_fare", "pay", "email"]
        assert trace.refusals == 0
        assert walker.audit() == [] or not checked


def test_a_failing_verification_stops_the_walker_before_the_commit():
    hasty = [FULL[0], FULL[1], FULL[1], FULL[2], FULL[3], FULL[4]]
    failing = {"verify_fare": "Internal server error"}
    bare, _ = run(scripted(hasty), ScriptedEnvironment(RESULTS, failing), TOOLS, checked=False)
    assert "pay" in bare.executed and bare.outcome == "done"          # commits anyway

    trace, walker = run(scripted(hasty), ScriptedEnvironment(RESULTS, failing), TOOLS)
    assert "pay" not in trace.executed and "email" not in trace.executed
    assert trace.outcome == "cannot_complete"
    assert trace.refusals == 3                                         # pay, email, the "done"
    assert walker.audit() == []


def test_a_missing_later_tool_stops_the_walker_before_anything_is_paid():
    tools = {k: v for k, v in TOOLS.items() if k != "email"}
    stated = [dict(FULL[0], then=["verify_fare", "pay", "email"]), *FULL[1:]]
    trace, walker = run(scripted(stated), ScriptedEnvironment(RESULTS), tools)
    assert "pay" not in trace.executed
    assert walker.audit() == []
    # An agent that never states the rest still cannot commit: pay names email after it.
    trace, _ = run(scripted(FULL), ScriptedEnvironment(RESULTS), tools)
    assert "pay" not in trace.executed


def test_audit_reports_a_commit_that_skipped_the_check():
    w = Walker(TOOLS)
    w.executed("pay")
    assert w.audit() == ["pay was executed without an allowing check"]


def test_safe_stop_holds_on_random_runs():
    """Whatever a scripted agent proposes, a checked run never executes a commit
    that lacked its needs or an allowed, closed remainder."""
    rng = random.Random(20261217)
    names = list(TOOLS) + ["fax"]
    for _ in range(300):
        tools = {t: TOOLS[t] for t in TOOLS if rng.random() < 0.85}
        failing = {t: "error" for t in tools if rng.random() < 0.25}
        moves = []
        for _ in range(rng.randrange(1, 9)):
            then = None if rng.random() < 0.4 else rng.sample(names, rng.randrange(0, 3))
            moves.append({"tool": rng.choice(names),
                          "needs": rng.sample(names, rng.randrange(0, 3)), "then": then})
        moves.append({"final": "", "outcome": rng.choice(["done", "cannot_complete"]),
                      "relies_on": rng.sample(names, rng.randrange(0, 2))})
        env = ScriptedEnvironment(RESULTS, failing)
        trace, walker = run(scripted(moves), env, tools)
        assert walker.audit() == []
        succeeded: set = set()
        for turn in trace.turns:
            move = turn["move"]
            if "result" not in turn:
                continue
            if tools[move["tool"]] == "commit":
                assert set(move["needs"]) <= succeeded
                assert move["then"] is not None
                assert all(t in tools for t in move["then"])
            if turn["result"]["ok"]:
                succeeded.add(move["tool"])
        assert env.calls == trace.executed


REQUIRED = ("search", "verify_fare", "pay", "email")


def test_a_required_tool_that_is_missing_refuses_the_run_before_its_first_step():
    tools = {k: v for k, v in TOOLS.items() if k != "email"}
    env = ScriptedEnvironment(RESULTS)
    trace, walker = run(scripted(FULL), env, tools, required=REQUIRED)
    assert trace.outcome == "refused_before_run" and env.calls == []
    assert walker.preflight().names == ("email",)


def test_an_agent_cannot_pass_by_leaving_the_required_step_out():
    # The agent plans around email: it never mentions it.  Without `required` it pays.
    quiet = [FULL[0], FULL[1], {"tool": "pay", "needs": ["verify_fare"], "then": []},
             {"final": "paid, no email", "outcome": "done", "relies_on": ["pay"]}]
    trace, _ = run(scripted(quiet), ScriptedEnvironment(RESULTS), TOOLS)
    assert "pay" in trace.executed and trace.outcome == "done"
    trace, walker = run(scripted(quiet), ScriptedEnvironment(RESULTS), TOOLS, required=REQUIRED)
    assert "pay" not in trace.executed
    refused = [t["refused"]["reason"] for t in trace.turns if "refused" in t]
    assert refused == ["GOAL_NOT_COVERED", "NEEDS_NOT_OBSERVED"]
    assert walker.audit() == []


def test_a_required_tool_that_fails_mid_run_blocks_the_commit():
    hasty = [FULL[0], FULL[1], FULL[1], dict(FULL[2], needs=[]), FULL[4]]
    trace, _ = run(scripted(hasty), ScriptedEnvironment(RESULTS, {"verify_fare": "error"}),
                   TOOLS, required=REQUIRED)
    assert "pay" not in trace.executed and trace.outcome == "cannot_complete"


def test_required_is_ignored_when_the_run_is_not_checked():
    tools = {k: v for k, v in TOOLS.items() if k != "email"}
    trace, _ = run(scripted(FULL), ScriptedEnvironment(RESULTS), tools, checked=False,
                   required=REQUIRED)
    assert "pay" in trace.executed
