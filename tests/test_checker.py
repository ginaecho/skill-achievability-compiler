"""Verdict-level tests of the trusted checker, one per refutation reason,
plus the tolerance behaviours and the T3 (cap monotonicity) property."""
import pytest

from skillc import check
from skillc.checker import SOLVER_TIMEOUT_MS
from skillc.evaluate import load_corpus
from skillc.pack import Capability, Pack, PackError, pack_digest


def pack(**kw):
    base = {"name": "t", "roles": ["agent"], "capabilities": {},
            "protocol": [], "goal": True}
    base.update(kw)
    return base


def act(cap, by="agent"):
    return {"act": {"cap": cap, "by": by}}


def test_trivial_goal_achievable():
    v = check(pack())
    assert v.achievable and v.label == "ACHIEVABLE"


def test_linear_chain_achievable_with_witness():
    v = check(pack(
        capabilities={
            "search": {"add": ["searched"]},
            "book": {"pre": "searched", "add": ["booked"]}},
        protocol=[act("search"), act("book")],
        goal="booked"))
    assert v.achievable
    assert v.witness == (("act", "search"), ("act", "book"))


def test_missing_capability():
    v = check(pack(
        capabilities={"search": {"add": ["searched"]}},
        protocol=[act("search"), act("send_email")],
        goal="searched"))
    assert not v.achievable
    assert v.reason == "MISSING_CAPABILITY"
    assert v.frontier == ("send_email",)


def test_goal_only_abstains_when_missing_action_is_not_goal_essential():
    p = pack(capabilities={"finish": {"add": ["done"]}},
             protocol=[act("finish"), act("cleanup")], goal="done")
    assert check(p).reason == "MISSING_CAPABILITY"
    result = check(p, scope="goal")
    assert result.label == "UNKNOWN"
    assert result.reason == "PROTOCOL_ONLY"
    assert not result.context_refuted


def test_goal_only_rejects_missing_essential_capability_with_context_certificate():
    p = pack(capabilities={"read": {"add": ["read"]}},
             protocol=[act("read"), act("publish")], goal="published")
    result = check(p, scope="goal")
    assert result.refuted and result.context_refuted
    assert result.to_dict()["refutation_scope"] == "capability_context"
    assert result.to_dict()["decision_scope"] == "goal"


def test_goal_only_rejects_adversarial_semantics():
    with pytest.raises(ValueError, match="may"):
        check(pack(), semantics="adversarial", scope="goal")


def test_goal_only_proves_permanently_blocked_guard_without_rejecting_repair():
    p = pack(capabilities={
        "publish": {"pre": "authorized", "add": ["published"]}},
        protocol=[act("publish")], goal="published")
    assert check(p, scope="goal").context_refuted
    p["capabilities"]["authorize"] = {"add": ["authorized"]}
    result = check(p, scope="goal")
    assert result.unknown and not result.refuted


def test_goal_guard_closure_is_conservative_for_negative_preconditions():
    p = pack(capabilities={
        "finish": {"pre": {"not": "blocked"}, "add": ["done"]},
        "block": {"add": ["blocked"]}},
        protocol=[act("finish")], goal="done")
    assert check(p, scope="goal").achievable


def test_context_certificate_separates_predicates_from_numeric_placeholders():
    p = pack(init_true=["__cmp_0"], goal={
        "and": ["__cmp_0", {"not": {"cmp": [0, "==", 1]}}]})
    assert check(p).achievable
    assert check(p, scope="goal").achievable


def test_goal_unsat_no_establisher():
    # STRIPS frame: confirmation_sent is false unless some effect adds it.
    v = check(pack(
        capabilities={"book": {"add": ["booked"]}},
        protocol=[act("book")],
        goal={"and": ["booked", "confirmation_sent"]}))
    assert not v.achievable
    assert v.reason == "GOAL_UNSAT"


def test_blocked_guard():
    v = check(pack(
        capabilities={
            "draft": {"add": ["drafted"]},
            "publish": {"pre": {"and": ["drafted", "approved"]},
                        "add": ["published"]}},
        protocol=[act("draft"), act("publish")],
        goal="published"))
    assert not v.achievable
    assert v.reason == "BLOCKED_GUARD"
    assert "publish" in v.detail


def test_non_projectable_unobserved_choice():
    v = check(pack(
        roles=["planner", "worker"],
        capabilities={
            "answer": {"add": ["answered"]},
            "deliver": {"pre": "answered", "add": ["delivered"]},
            "deliver_direct": {"add": ["delivered"]}},
        protocol=[{"choice": {"by": "worker", "branches": {
            "ask": [act("answer", "planner"), act("deliver", "worker")],
            "direct": [act("deliver_direct", "worker")]}}}],
        goal="delivered"))
    # the 'direct' branch reaches the goal: a typing failure, not a refutation
    assert v.label == "ACHIEVABLE" and not v.refuted
    assert v.protocol == "REJECTED"
    assert v.protocol_reason == "NON_PROJECTABLE"
    assert "planner" in v.protocol_detail
    assert not v.admissible


def test_informed_choice_is_projectable_and_achievable():
    v = check(pack(
        roles=["router", "handler"],
        capabilities={
            "fix_a": {"add": ["resolved"]},
            "fix_b": {"add": ["resolved"]}},
        protocol=[{"choice": {"by": "router", "branches": {
            "a": [{"msg": {"from": "router", "to": "handler", "label": "go_a"}},
                  act("fix_a", "handler")],
            "b": [{"msg": {"from": "router", "to": "handler", "label": "go_b"}},
                  act("fix_b", "handler")]}}}],
        goal="resolved"))
    assert v.achievable
    assert ("choose", "a") in v.witness or ("choose", "b") in v.witness


def test_choice_is_existential_one_good_branch_suffices():
    v = check(pack(
        capabilities={"win": {"add": ["done"]}, "noop": {}},
        protocol=[{"choice": {"by": "agent", "branches": {
            "bad": [act("noop")],
            "good": [act("win")]}}}],
        goal="done"))
    assert v.achievable


def test_budget_refinement_satisfiable():
    v = check(pack(
        capabilities={"book": {"add": ["booked"],
                               "nondet": {"price": {"cmp": ["price", "<", 500]}}}},
        protocol=[act("book")],
        goal={"and": ["booked", {"cmp": ["price", "<", 500]}]}))
    assert v.achievable


def test_budget_refinement_unsatisfiable_on_every_run():
    v = check(pack(
        capabilities={"book": {"add": ["booked"],
                               "nondet": {"price": {"cmp": ["price", ">=", 800]}}}},
        protocol=[act("book")],
        goal={"and": ["booked", {"cmp": ["price", "<", 500]}]}))
    assert not v.achievable
    assert v.reason == "GOAL_UNSAT"


def test_deterministic_assign_and_arithmetic():
    v = check(pack(
        capabilities={
            "init": {"assigns": {"x": 3}, "add": ["started"]},
            "double": {"assigns": {"x": {"*": [2, "x"]}}}},
        protocol=[act("init"), act("double")],
        goal={"and": ["started", {"cmp": ["x", "==", 6]}]}))
    assert v.achievable


def test_delete_effect_and_frame():
    v = check(pack(
        capabilities={
            "grab": {"add": ["holding"]},
            "drop": {"pre": "holding", "del": ["holding"]}},
        protocol=[act("grab"), act("drop")],
        goal="holding"))
    assert not v.achievable
    assert v.reason == "GOAL_UNSAT"


def test_add_then_delete_matches_world_act_order():
    v = check(pack(
        capabilities={"toggle": {"add": ["holding"], "del": ["holding"]}},
        protocol=[act("toggle")],
        goal={"not": "holding"}))
    assert v.achievable


def test_deterministic_assignment_precedes_overlapping_nondet_update():
    v = check(pack(
        capabilities={"set": {
            "assigns": {"x": 1},
            "nondet": {"x": {"cmp": ["x", "==", 2]}}}},
        protocol=[act("set")],
        goal={"cmp": ["x", "==", 1]}))
    assert v.achievable


def test_nondeterministic_updates_are_simultaneous():
    v = check(pack(
        capabilities={"swap": {"nondet": {
            "x": {"cmp": ["x", "==", "y"]},
            "y": {"cmp": ["y", "==", "x"]}}}},
        protocol=[act("swap")],
        init_constraints=[
            {"cmp": ["x", "==", 0]},
            {"cmp": ["y", "==", 1]}],
        goal={"and": [
            {"cmp": ["x", "==", 1]},
            {"cmp": ["y", "==", 0]}]}))
    assert v.achievable


def test_action_with_empty_nondeterministic_effect_relation_is_blocked():
    v = check(pack(
        capabilities={"impossible": {"nondet": {"x": False}}},
        protocol=[act("impossible")],
        goal=True))
    assert v.refuted
    assert v.reason == "BLOCKED_GUARD"
    assert "no successor world" in v.detail


def test_goal_marker_midway():
    v = check(pack(
        capabilities={"a": {"add": ["done"]}, "b": {"del": ["done"]}},
        protocol=[act("a"), {"goal": "done"}, act("b")],
        goal="done"))
    assert v.achievable        # goal observed at the marker, before b undoes it


def test_unsatisfied_goal_marker_blocks_later_achievement():
    v = check(pack(
        capabilities={"finish": {"add": ["done"]}},
        protocol=[{"goal": "done"}, act("finish")],
        goal="done"))
    assert v.refuted
    assert v.reason == "GOAL_UNSAT"


def test_direct_typing_checks_every_choice_branch_at_one_initial_world():
    v = check(pack(
        capabilities={
            "zero": {"pre": {"cmp": ["x", "==", 0]}, "add": ["done"]},
            "one": {"pre": {"cmp": ["x", "==", 1]}, "add": ["done"]}},
        protocol=[{"choice": {"by": "agent", "branches": {
            "zero": [act("zero")],
            "one": [act("one")]}}}],
        goal="done"))
    assert v.label == "ACHIEVABLE"
    assert v.protocol == "REJECTED" and v.protocol_reason == "NON_CONFORMANT"
    assert "same initial world" in v.protocol_detail
    assert not v.admissible


def test_direct_typing_checks_goal_marker_on_every_choice_branch():
    v = check(pack(
        capabilities={"finish": {"add": ["done"]}},
        protocol=[{"choice": {"by": "agent", "branches": {
            "valid": [act("finish"), {"goal": "done"}],
            "invalid": [{"goal": "done"}]}}}],
        goal="done"))
    assert v.label == "ACHIEVABLE"
    assert v.protocol == "REJECTED" and v.protocol_reason == "NON_CONFORMANT"


def test_terminal_goal_and_conformance_share_initial_world():
    v = check(pack(
        capabilities={
            "finish": {"add": ["done"]},
            "require_one": {"pre": {"cmp": ["x", "==", 1]},
                            "add": ["done"]}},
        protocol=[{"choice": {"by": "agent", "branches": {
            "first": [act("finish")],
            "second": [act("require_one")]}}}],
        goal={"and": ["done", {"cmp": ["x", "==", 0]}]}))
    assert v.label == "ACHIEVABLE"
    assert v.protocol == "REJECTED" and v.protocol_reason == "NON_CONFORMANT"
    # the goal witness comes from the may-reachability search
    assert ("choose", "first") in v.witness


def test_joint_typing_search_tries_another_goal_witness():
    v = check(pack(
        capabilities={
            "finish": {"add": ["done"]},
            "repair": {"pre": {"cmp": ["x", "==", 1]},
                       "assigns": {"x": 0}, "add": ["done"]}},
        protocol=[{"choice": {"by": "agent", "branches": {
            "first": [act("finish")],
            "second": [act("repair")]}}}],
        goal={"and": ["done", {"cmp": ["x", "==", 0]}]}))
    assert v.achievable
    assert ("choose", "second") in v.witness


def test_guard_is_retained_in_reachability_path_condition():
    v = check(pack(
        capabilities={"a": {
            "pre": {"cmp": ["x", "==", 0]},
            "add": ["done"]}},
        protocol=[act("a")],
        goal={"and": ["done", {"cmp": ["x", "==", 5]}]}))
    assert v.refuted
    assert v.reason == "GOAL_UNSAT"


def test_detour_messages_do_not_refute():
    v = check(pack(
        roles=["worker", "user"],
        capabilities={"do": {"add": ["done"]}},
        protocol=[{"msg": {"from": "worker", "to": "user", "label": "status"}},
                  act("do", "worker"),
                  {"msg": {"from": "worker", "to": "user", "label": "status2"}}],
        goal="done"))
    assert v.achievable


def test_init_true_and_init_constraints():
    v = check(pack(
        capabilities={"spend": {"pre": "funded",
                                "assigns": {"balance": {"-": ["balance", 100]}}}},
        protocol=[act("spend")],
        goal={"cmp": ["balance", ">=", 0]},
        init_true=["funded"],
        init_constraints=[{"cmp": ["balance", "==", 100]}]))
    assert v.achievable


def test_cap_monotone_on_corpus():
    """Coq T3 operational check: adding a fresh capability to any corpus pack
    never turns ACHIEVABLE into IMPOSSIBLE."""
    for c in load_corpus():
        before = check(c["pack"]).achievable
        widened = dict(c["pack"])
        widened["capabilities"] = dict(widened["capabilities"],
                                       extra_cap={"add": ["extra_pred"]})
        after = check(widened).achievable
        if before:
            assert after, f"cap_monotone violated on {c['id']}"


# --------------------------------------------------------------------------
# UNKNOWN is an abstention, not a refutation
# --------------------------------------------------------------------------

SPAWN_PACK = {"name": "spawner", "capabilities": {},
              "protocol": [{"spawn": {"role": "helper"}}], "goal": True}


def test_unknown_verdict_is_not_a_refutation():
    v = check(SPAWN_PACK)
    assert v.label == "UNKNOWN"
    assert v.unknown and not v.achievable
    assert not v.refuted, "UNKNOWN must never count as a refutation"


def test_refuted_is_true_only_for_definite_impossible():
    impossible = check(pack(
        capabilities={"book": {"add": ["booked"]}},
        protocol=[act("book")],
        goal={"and": ["booked", "confirmation_sent"]}))
    assert impossible.refuted and not impossible.unknown
    assert not check(pack()).refuted


def test_verdict_dict_reports_unknown_and_refuted_explicitly():
    d = check(SPAWN_PACK).to_dict()
    assert d["verdict"] == "UNKNOWN"
    assert d["unknown"] is True and d["refuted"] is False


# --------------------------------------------------------------------------
# The check() seam validates dicts AND Pack objects
# --------------------------------------------------------------------------

def test_check_accepts_a_well_formed_pack_object():
    d = pack(capabilities={"a": {"add": ["done"]}},
             protocol=[act("a")], goal="done")
    from_dict = check(d)
    from_obj = check(Pack.load(d))
    assert from_obj.achievable and from_obj.label == from_dict.label
    assert from_obj.witness == from_dict.witness


def test_malformed_pack_object_cannot_bypass_the_schema_gate():
    bad_goal = Pack(name="t", roles=[], capabilities={},
                    protocol=[], goal={"cmp": ["x", "~", 1]})
    with pytest.raises(PackError):
        check(bad_goal)


def test_malformed_capability_in_pack_object_is_rejected():
    bad_cap = Pack(name="t", roles=[],
                   capabilities={"a": Capability(name="a", pre={"nand": []})},
                   protocol=[], goal=True)
    with pytest.raises(PackError):
        check(bad_cap)


def test_untyped_capability_in_pack_object_is_rejected():
    untyped = Pack(name="t", roles=[], capabilities={"a": {"add": ["done"]}},
                   protocol=[], goal="done")
    with pytest.raises(PackError):
        check(untyped)


def test_check_rejects_non_pack_input():
    with pytest.raises(PackError):
        check("not a pack")


# --------------------------------------------------------------------------
# QF-LIA: no variable * variable; the solver has a finite budget
# --------------------------------------------------------------------------

def test_nonlinear_multiplication_is_rejected_at_the_gate():
    with pytest.raises(PackError, match="QF-LIA"):
        check(pack(
            capabilities={"a": {"assigns": {"x": {"*": ["x", "y"]}}}},
            protocol=[act("a")],
            goal={"cmp": ["x", ">", 0]}))


def test_nonlinear_goal_is_rejected_at_the_gate():
    with pytest.raises(PackError, match="QF-LIA"):
        check(pack(goal={"cmp": [{"*": ["x", "y"]}, ">", 0]}))


def test_linear_multiplication_still_checks():
    v = check(pack(
        capabilities={"init": {"assigns": {"x": 3}},
                      "scale": {"assigns": {"x": {"*": ["x", 4]}}}},
        protocol=[act("init"), act("scale")],
        goal={"cmp": ["x", "==", 12]}))
    assert v.achievable


def test_solver_budget_is_finite():
    assert isinstance(SOLVER_TIMEOUT_MS, int) and 0 < SOLVER_TIMEOUT_MS


def test_every_solver_query_gets_the_budget(monkeypatch):
    import z3
    seen = []
    original = z3.Solver.set
    monkeypatch.setattr(z3.Solver, "set",
                        lambda self, *a, **kw: (seen.append(a), original(self, *a, **kw))[1])
    check(pack(capabilities={"a": {"add": ["done"]}},
               protocol=[act("a")], goal="done"))
    assert seen and all(a == ("timeout", SOLVER_TIMEOUT_MS) for a in seen)


def test_solver_unknown_never_refutes_and_is_reported(monkeypatch):
    """A solver that cannot decide must not produce a refutation: the
    normally-IMPOSSIBLE pack degrades to ACHIEVABLE with the approximation
    stated in the detail, never to a false IMPOSSIBLE."""
    import z3
    monkeypatch.setattr(z3.Solver, "check", lambda self, *a: z3.unknown)
    v = check(pack(capabilities={"book": {"add": ["booked"]}},
                   protocol=[act("book")],
                   goal={"and": ["booked", "confirmation_sent"]}))
    assert v.achievable and not v.refuted
    assert "solver returned unknown" in v.detail


# --------------------------------------------------------------------------
# Self-describing verdicts
# --------------------------------------------------------------------------

def test_verdict_dict_is_self_describing():
    from skillc import __version__
    d = check(pack(capabilities={"a": {"add": ["done"]}},
                   protocol=[act("a")], goal="done")).to_dict()
    assert d["semantics"] == "may"
    assert d["skillc_version"] == __version__
    assert d["pack_digest"].startswith("sha256:")
    assert d["deferred_obligations"] == [
        "intent_fidelity", "payload_faithfulness"]


def test_only_achievable_verdicts_carry_deferred_obligations():
    impossible = check(pack(
        protocol=[act("missing")],
        goal=True))
    assert impossible.to_dict()["deferred_obligations"] == []
    assert check(SPAWN_PACK).to_dict()["deferred_obligations"] == []


def test_verdict_records_the_semantics_it_was_decided_under():
    d = pack(capabilities={"a": {"add": ["done"]}},
             protocol=[act("a")], goal="done")
    assert check(d, semantics="adversarial").to_dict()["semantics"] == "adversarial"


def test_pack_digest_is_deterministic_across_dict_and_object():
    d = pack(capabilities={"a": {"add": ["done"]}},
             protocol=[act("a")], goal="done")
    assert check(d).pack_digest == check(Pack.load(d)).pack_digest
    assert check(d).pack_digest == pack_digest(d)
    other = dict(d, goal="something_else")
    assert check(d).pack_digest != check(other).pack_digest


def test_observed_choice_with_informing_messages_projects_on_the_messages():
    from skillc import check

    pack = {"name": "route", "roles": ["router", "owner"],
            "capabilities": {"fix_a": {"owner": "owner", "add": ["done"]},
                             "fix_b": {"owner": "owner", "add": ["done"]}},
            "protocol": [{"choice": {"by": "router", "observed": True, "branches": {
                "a": [{"msg": {"from": "router", "to": "owner", "label": "go_a"}},
                      {"act": {"cap": "fix_a", "by": "owner"}}],
                "b": [{"msg": {"from": "router", "to": "owner", "label": "go_b"}},
                      {"act": {"cap": "fix_b", "by": "owner"}}]}}}],
            "goal": "done",
            "skills": {"owner": [{"branch": {"from": "router", "branches": {
                "go_a": [{"act": {"cap": "fix_a"}}],
                "go_b": [{"act": {"cap": "fix_b"}}]}}}]}}

    assert check(pack).achievable


def test_observed_choice_without_messages_still_projects_on_choice_labels():
    from skillc.session import project

    protocol = [{"choice": {"by": "router", "observed": True, "branches": {
        "a": [{"act": {"cap": "fix_a", "by": "owner"}}],
        "b": [{"act": {"cap": "fix_b", "by": "owner"}}]}}}]

    local = project(protocol, "owner")

    assert local[0] == "branch" and [label for label, _ in local[2]] == ["a", "b"]


# --------------------------------------------------------------------------
# Two orthogonal dimensions: goal reachability vs protocol typing.
# A protocol rejection is a typing failure; it never proves the goal
# unreachable, so it is never folded into IMPOSSIBLE.
# --------------------------------------------------------------------------

def test_one_nonconformant_branch_does_not_refute_a_goal_another_branch_reaches():
    """The reviewers' scenario: T-Comm requires every branch to conform, so
    the handler's missing 'go_complex' case rejects the protocol, while the
    'simple' branch still reaches the goal."""
    v = check(pack(
        roles=["router", "handler"],
        capabilities={
            "resolve_simple": {"owner": "handler", "add": ["resolved"]},
            "resolve_complex": {"owner": "handler", "add": ["resolved"]}},
        protocol=[{"choice": {"by": "router", "branches": {
            "simple": [{"msg": {"from": "router", "to": "handler", "label": "go_simple"}},
                       act("resolve_simple", "handler")],
            "complex": [{"msg": {"from": "router", "to": "handler", "label": "go_complex"}},
                        act("resolve_complex", "handler")]}}}],
        goal="resolved",
        skills={"handler": [{"branch": {"from": "router", "branches": {
            "go_simple": [{"act": {"cap": "resolve_simple"}}]}}}]}))
    assert v.label == "ACHIEVABLE" and not v.refuted
    assert v.protocol == "REJECTED" and v.protocol_reason == "NON_CONFORMANT"
    assert v.protocol_detail
    assert v.admissible is False
    assert v.coverage == "none:witness-only"
    assert v.witness


def _payment(granted):
    return pack(
        roles=["sys", "payer"],
        capabilities={c: {"owner": "payer", "add": ["paid"]} for c in granted},
        protocol=[{"choice": {"by": "sys", "branches": {
            "card": [{"msg": {"from": "sys", "to": "payer", "label": "use_card"}},
                     act("pay_card", "payer")],
            "transfer": [{"msg": {"from": "sys", "to": "payer", "label": "use_transfer"}},
                         act("pay_transfer", "payer")]}}}],
        goal="paid")


def test_missing_tool_on_an_unneeded_branch_does_not_refute_the_goal():
    """A tool missing only on the 'transfer' branch fails the typing premise
    caps(G) <= dom(Gamma), but the 'card' branch still reaches the goal, so
    the goal is not refuted (Theorem 1 would not cover it): ACHIEVABLE, with
    the missing tool recorded as a protocol rejection, and not admissible."""
    v = check(_payment(["pay_card"]))
    assert v.label == "ACHIEVABLE" and not v.refuted
    assert v.protocol == "REJECTED" and v.protocol_reason == "MISSING_CAPABILITY"
    assert "pay_transfer" in v.protocol_detail
    assert v.admissible is False
    assert v.coverage == "none:witness-only"
    assert ("act", "pay_card") in v.witness


def test_missing_tool_on_every_path_still_refutes():
    v = check(_payment([]))
    assert v.label == "IMPOSSIBLE" and v.reason == "MISSING_CAPABILITY"
    assert v.frontier == ("pay_card", "pay_transfer")
    assert v.coverage.startswith("thm1+lem3")


def test_missing_tool_refutes_when_the_avoiding_path_is_blocked():
    """'card' avoids the missing tool but its guard can never hold, and
    'transfer' needs the missing tool: the search refutes the goal and
    names the missing tool."""
    p = _payment(["pay_card"])
    p["capabilities"]["pay_card"]["pre"] = "card_valid"
    v = check(p)
    assert v.label == "IMPOSSIBLE" and v.reason == "MISSING_CAPABILITY"
    assert v.frontier == ("pay_transfer",)
    assert v.coverage == "thm1+lem3"


def test_missing_tool_inside_a_loop_body_that_can_be_left_does_not_refute():
    p = pack(
        roles=["agent"],
        capabilities={"work": {"owner": "agent", "add": ["done"]}},
        protocol=[{"rec": {"name": "X", "body": [{"choice": {"by": "agent", "branches": {
            "again": [act("ghost_tool", "agent"), {"continue": "X"}],
            "stop": [act("work", "agent")]}}}]}}],
        goal="done")
    v = check(p)
    assert v.label == "ACHIEVABLE"
    assert v.protocol == "REJECTED" and v.protocol_reason == "MISSING_CAPABILITY"


def _unobserved(goal_cap_adds):
    return pack(
        roles=["planner", "worker"],
        capabilities={
            "answer": {"add": ["answered"]},
            "deliver": {"pre": "answered", "add": goal_cap_adds},
            "deliver_direct": {"add": goal_cap_adds}},
        protocol=[{"choice": {"by": "worker", "branches": {
            "ask": [act("answer", "planner"), act("deliver", "worker")],
            "direct": [act("deliver_direct", "worker")]}}}],
        goal="delivered")


def test_unobserved_choice_with_reachable_goal_is_achievable_and_rejected():
    v = check(_unobserved(["delivered"]))
    assert v.label == "ACHIEVABLE"
    assert v.protocol == "REJECTED" and v.protocol_reason == "NON_PROJECTABLE"
    assert not v.admissible


def test_unobserved_choice_with_unreachable_goal_reports_both_dimensions():
    # 'delivered' is establishable in Gamma (by a capability the protocol
    # never invokes), but no branch of the protocol establishes it: a
    # may-reachability refutation (thm1), and independently a protocol
    # rejection.  Both dimensions are reported.
    p = _unobserved(["done"])
    p["capabilities"]["deliver_late"] = {"add": ["delivered"]}
    v = check(p)
    assert v.label == "IMPOSSIBLE" and v.reason == "GOAL_UNSAT"
    assert "thm1" in v.coverage and v.coverage == "thm1+lem3"
    assert v.protocol == "REJECTED" and v.protocol_reason == "NON_PROJECTABLE"
    assert not v.admissible


def test_establisher_refutation_returns_before_typing_runs():
    # nothing in Gamma establishes 'delivered': refuted over every protocol,
    # decided before the interaction checks, so typing is NOT_CHECKED
    v = check(_unobserved(["done"]))
    assert v.label == "IMPOSSIBLE" and v.reason == "GOAL_UNSAT"
    assert v.coverage == "thm1+lem3+establisher"
    assert v.protocol == "NOT_CHECKED" and v.protocol_coverage == "not-checked"


def test_verdict_schema_v2_and_admissible():
    from skillc.checker import VERDICT_SCHEMA
    assert VERDICT_SCHEMA == "skillc.verdict/2"
    keys = {"protocol", "protocol_reason", "protocol_detail", "admissible",
            "coverage", "protocol_coverage"}
    ok = check(pack(capabilities={"f": {"add": ["done"]}},
                    protocol=[act("f")], goal="done"))
    impossible = check(pack(capabilities={"f": {"add": ["x"]}},
                            protocol=[act("f")], goal="done"))
    unknown = check(pack(protocol=[{"spawn": {"role": "helper"}}], goal=True))
    rejected = check(_unobserved(["delivered"]))
    for v in (ok, impossible, unknown, rejected):
        d = v.to_dict()
        assert d["schema"] == "skillc.verdict/2"
        assert keys <= set(d)
        assert d["admissible"] == v.admissible
    assert ok.admissible and ok.protocol == "WELL_TYPED"
    assert ok.protocol_coverage.startswith("t-comm")
    assert not impossible.admissible
    assert not unknown.admissible and unknown.protocol == "NOT_CHECKED"
    assert unknown.coverage == "thm-undec:abstention"
    assert unknown.protocol_coverage == "not-checked"
    assert not rejected.admissible and rejected.label == "ACHIEVABLE"


def test_goal_scope_reports_protocol_rejection_orthogonally():
    v = check(_unobserved(["delivered"]), scope="goal")
    assert v.label == "ACHIEVABLE"
    assert v.protocol == "REJECTED" and not v.admissible


def test_adversarial_refutation_is_paper_only():
    v = check(pack(
        capabilities={"f": {"add": ["done"]}},
        protocol=[{"choice": {"by": "env", "external": True, "branches": {
            "good": [act("f")], "bad": []}}}],
        goal="done"), semantics="adversarial")
    assert v.refuted and v.coverage == "paper-only:adversarial"


def _sequential_choices(n, last):
    """n choices in sequence whose two branches meet in the same world."""
    steps = [{"choice": {"by": "agent", "branches": {
        "a": [act("note")], "b": [act("note")]}}} for _ in range(n)]
    return pack(
        capabilities={"note": {"add": ["noted"]},
                      "finish": {"pre": last, "add": ["done"]}},
        protocol=steps + [act("finish")],
        goal="done")


def test_sequential_choices_do_not_unfold_the_continuation_per_branch(monkeypatch):
    # Branches that meet in the same world share one typing formula and one
    # search result.  Unshared, 12 choices need 2**12 unfoldings.  (Projection
    # still copies the continuation per branch, which is why n stays small.)
    from skillc.checker import Checker
    calls = {"typing": 0, "reach": 0}
    typing, reach = Checker._typing_condition_step, Checker._reach_steps

    def count_typing(self, *args):
        calls["typing"] += 1
        return typing(self, *args)

    def count_reach(self, *args):
        calls["reach"] += 1
        return reach(self, *args)

    monkeypatch.setattr(Checker, "_typing_condition_step", count_typing)
    monkeypatch.setattr(Checker, "_reach_steps", count_reach)
    good = check(_sequential_choices(12, "noted"))
    assert good.achievable and good.protocol == "WELL_TYPED"
    assert calls["typing"] < 200
    calls["reach"] = 0
    # every one of the 2**12 paths ends at the same blocked action
    bad = check(_sequential_choices(12, "never"))
    assert bad.refuted
    assert calls["reach"] < 200


def test_sharing_keeps_branch_worlds_apart():
    # The two branches end in different worlds, so the continuation is typed
    # once per world: the branch that lacks the guard still rejects.
    v = check(pack(
        capabilities={"prepare": {"add": ["ready"]},
                      "skip": {"add": ["skipped"]},
                      "ship": {"pre": "ready", "add": ["done"]}},
        protocol=[{"choice": {"by": "agent", "branches": {
            "a": [act("prepare")], "b": [act("skip")]}}}, act("ship")],
        goal="done"))
    assert v.achievable and v.protocol == "REJECTED"
