"""Walk, check, run: checking a task one step at a time while it runs.

The gate (`skillc check`) reads the whole task, builds one pack and decides
once, before anything runs.  The walker decides at every step instead:

    walk   the agent proposes its next step: a tool, the earlier results the
           step relies on (`needs`), and the tools it still expects to call
           afterwards (`then`), or says it does not know the rest yet;
    check  the walker builds the pack of what is left (this step, then the
           rest) over the tools that are still usable and the facts observed
           so far, and asks the checker;
    run    only an allowed step is executed; its result is observed and
           becomes a fact, or a failure.

Three kinds of tool, as a runtime marks them:

    lookup   reads; can be repeated and undone by ignoring the result
    verify   reads and checks
    commit   changes something outside the agent; cannot be taken back

Rules.  All are deterministic and use no model.

  R1  A step may only use a tool the runtime grants and that is not withdrawn.
  R2  A tool that fails `max_failures` times in a row is withdrawn: later
      checks treat it as missing.  A success clears the count.
  R3  The commit barrier.  No step runs before the results it relies on have
      been observed.  A commit step is allowed only if (a) that holds, (b) the
      agent states the rest of its plan
      (no unread remainder), and (c) the checker finds the goal reachable from
      here: every tool of the rest is usable.
  R4  For a step that is not a commit, an unread remainder is accepted.  What
      can already be refuted is refuted: a step or a stated later step whose
      tool is unusable, or a need whose tool is unusable.
  R5  Finishing as "done" is allowed only if every result the answer relies on
      has been observed.
  R6  The goal comes from the request, not from the agent.  The walker is given
      the tools the request requires (`required`), read from the request before
      the run by a front-end such as `frontend.coverage`.  A required tool that
      is not usable refuses the run before its first step.  A commit is allowed
      only if every required tool is already observed, is this step, or is in
      the stated rest.  "done" is allowed only when all of them were observed.
      Without R6 an agent can make any plan pass by leaving out the step it
      cannot do.

Why refusing on part of a plan is sound.  An unread remainder is treated as
"any steps over the usable tools".  That only adds runs, so by tolerance
soundness (the paper's Theorem 2) a refutation found on the known part holds
for whatever the remainder turns out to be.  The converse fails: ACHIEVABLE
with an unread remainder is not a verdict, which is why R3 demands the whole
remainder before the first step that cannot be taken back.

The safe-stop property.  If every step is executed only when `propose` allows
it, then every commit that was executed had, at that moment, all the results
it relied on and a fully stated remainder the checker found reachable.  So a
run that the walker later stops has executed no commit that was already
unjustified when it ran.  `Walker.audit()` checks this on the recorded
history; the property is tested in tests/test_walk.py.  It is relative to what
the agent declared: a commit whose real needs the agent did not state is
outside it, as a wrong pack is outside the gate's guarantee.
"""
from __future__ import annotations

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from .checker import check

KINDS = ("lookup", "verify", "commit")
# The solver must not be called from several threads at once.
_CHECK_LOCK = threading.Lock()


@dataclass(frozen=True)
class Step:
    """One proposed step.  `then=None` means the agent does not know the rest yet."""
    tool: str
    needs: tuple = ()
    then: tuple | None = None

    @staticmethod
    def from_dict(d: dict) -> Step:
        then = d.get("then")
        return Step(str(d["tool"]), tuple(d.get("needs") or ()),
                    None if then is None else tuple(then))


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = "OK"            # OK | MISSING_CAPABILITY | WITHDRAWN | NEEDS_NOT_OBSERVED
    #                               | REMAINDER_NOT_STATED | GOAL_NOT_COVERED | UNREACHABLE
    detail: str = ""
    names: tuple = ()             # the tools or results the refusal rests on
    verdict: str = ""             # the checker's label, when the checker ran
    closed: bool = False          # the whole remainder was stated and checked

    def to_dict(self) -> dict:
        return {"allowed": self.allowed, "reason": self.reason, "detail": self.detail,
                "names": list(self.names), "verdict": self.verdict, "closed": self.closed}


@dataclass
class Event:
    kind: str                     # proposed | executed | observed | finished
    tool: str = ""
    decision: Decision | None = None
    ok: bool | None = None
    tool_kind: str = ""
    observed_before: frozenset = frozenset()


def _atom(tool: str) -> str:
    return "ok_" + re.sub(r"[^A-Za-z0-9_]+", "_", tool).strip("_")


class Walker:
    """The state of one run: usable tools, observed results, history."""

    def __init__(self, tools: dict, *, required: tuple = (), max_failures: int = 2):
        for name, kind in tools.items():
            if kind not in KINDS:
                raise ValueError(f"tool {name!r} has unknown kind {kind!r}; use one of {KINDS}")
        self.tools = dict(tools)
        self.required = tuple(dict.fromkeys(required))   # tools the request requires (R6)
        self.max_failures = max_failures
        self.observed: set = set()          # tools with at least one successful result
        self.failures: dict = {}            # tool -> consecutive failures
        self.withdrawn: dict = {}           # tool -> last error
        self.history: list[Event] = []

    # ---- what is usable -----------------------------------------------------

    def usable(self, tool: str) -> bool:
        return tool in self.tools and tool not in self.withdrawn

    def _why_unusable(self, tool: str) -> tuple[str, str]:
        if tool not in self.tools:
            return "MISSING_CAPABILITY", f"{tool!r} is not a tool of this runtime"
        return "WITHDRAWN", (f"{tool!r} failed {self.max_failures} times in a row "
                             f"({self.withdrawn[tool]}) and is treated as unavailable")

    def preflight(self) -> Decision:
        """R6 before the first step: is every tool the request requires usable?"""
        dead = [t for t in self.required if not self.usable(t)]
        if not dead:
            return Decision(True, closed=True)
        reason, detail = self._why_unusable(dead[0])
        return Decision(False, reason, "the request requires " + ", ".join(dead)
                        + f": {detail}", tuple(dead), "IMPOSSIBLE", True)

    # ---- check ----------------------------------------------------------------

    def residual_pack(self, step: Step) -> dict:
        """The pack of what is left: this step, then the stated rest.

        Capabilities are the usable tools; each establishes its own result.
        This step's guard is the results it relies on.  Results observed so far
        hold initially.  A tool that is not usable is not declared, so the
        checker reports it as a missing capability.
        """
        order = [step.tool, *(step.then or ())]
        capabilities: dict = {}
        protocol = []
        facts = []
        for i, tool in enumerate(order, 1):
            cap = f"s{i}"
            protocol.append({"act": {"cap": cap, "by": "agent"}})
            facts.append(f"done_{i}")
            if not self.usable(tool):
                continue
            pre: Any = True
            if i == 1 and step.needs:
                atoms = [_atom(t) for t in step.needs]
                pre = atoms[0] if len(atoms) == 1 else {"and": atoms}
            capabilities[cap] = {"owner": "agent", "pre": pre, "add": [f"done_{i}", _atom(tool)]}
        return {
            "name": "residual", "roles": ["agent"], "capabilities": capabilities,
            "protocol": protocol,
            "goal": facts[0] if len(facts) == 1 else {"and": facts},
            "init_true": sorted(_atom(t) for t in self.observed),
        }

    def propose(self, step: Step | dict) -> Decision:
        """Check one proposed step.  Nothing is executed here."""
        if isinstance(step, dict):
            step = Step.from_dict(step)
        decision = self._decide(step)
        self.history.append(Event("proposed", step.tool, decision,
                                  tool_kind=self.tools.get(step.tool, ""),
                                  observed_before=frozenset(self.observed)))
        return decision

    def _decide(self, step: Step) -> Decision:
        if not self.usable(step.tool):                                   # R1
            reason, detail = self._why_unusable(step.tool)
            return Decision(False, reason, detail, (step.tool,))
        commit = self.tools[step.tool] == "commit"
        dead_needs = [t for t in step.needs if not self.usable(t) and t not in self.observed]
        if dead_needs:                                                   # R4: need cannot be met
            reason, detail = self._why_unusable(dead_needs[0])
            return Decision(False, reason,
                            f"this step relies on a result that cannot be obtained: {detail}",
                            tuple(dead_needs))
        missing = [t for t in step.needs if t not in self.observed]
        if missing:                                                      # R3 (a), and any step
            return Decision(False, "NEEDS_NOT_OBSERVED",
                            "a step may run only after every result it relies on has been "
                            "observed; not yet observed: " + ", ".join(missing), tuple(missing))
        if commit and step.then is None:                                 # R3 (b)
            return Decision(False, "REMAINDER_NOT_STATED",
                            "before a step that cannot be taken back, state every tool "
                            "you still need to call after it (an empty list if none)")
        dead_required = [t for t in self.required if not self.usable(t)
                         and t not in self.observed]
        if dead_required:                                                # R6: goal unreachable
            reason, detail = self._why_unusable(dead_required[0])
            return Decision(False, reason, "the request requires a step that cannot be done "
                            f"here: {detail}", tuple(dead_required), "IMPOSSIBLE",
                            step.then is not None)
        if commit:                                                       # R6: rest covers the goal
            left = [t for t in self.required
                    if t not in self.observed and t != step.tool and t not in step.then]
            if left:
                return Decision(False, "GOAL_NOT_COVERED",
                                "the request also requires " + ", ".join(left) + "; a step "
                                "that cannot be taken back may run only when the rest of the "
                                "plan includes them", tuple(left))
        dead_later = [t for t in (step.then or ()) if not self.usable(t)]
        with _CHECK_LOCK:
            verdict = check(self.residual_pack(step))
        closed = step.then is not None
        if verdict.label != "ACHIEVABLE":                                # R3 (c), R4
            names = tuple(dead_later) or tuple(step.needs)
            detail = (f"the rest of the plan needs {', '.join(dead_later)}, which "
                      f"{'is' if len(dead_later) == 1 else 'are'} not usable here"
                      if dead_later else str(verdict.detail))
            reason = "UNREACHABLE"
            if dead_later:
                reason = self._why_unusable(dead_later[0])[0]
            return Decision(False, reason, detail, names, verdict.label, closed)
        return Decision(True, "OK", "", (), verdict.label, closed)

    # ---- run ------------------------------------------------------------------

    def executed(self, tool: str) -> None:
        """Record that an allowed step was sent to the environment."""
        self.history.append(Event("executed", tool, tool_kind=self.tools.get(tool, ""),
                                  observed_before=frozenset(self.observed)))

    def observe(self, tool: str, ok: bool, error: str = "") -> None:
        """Record a tool result: a success becomes a fact, a failure counts (R2)."""
        self.history.append(Event("observed", tool, ok=ok))
        if ok:
            self.observed.add(tool)
            self.failures.pop(tool, None)
            return
        self.failures[tool] = self.failures.get(tool, 0) + 1
        if self.failures[tool] >= self.max_failures:
            self.withdrawn[tool] = error or "error"

    def finish(self, outcome: str, relies_on: tuple = ()) -> Decision:
        """Check the end of the run.  "done" needs every relied-on result (R5)."""
        decision = Decision(True)
        if outcome == "done":
            missing = [t for t in dict.fromkeys((*relies_on, *self.required))
                       if t not in self.observed]
            if missing:
                decision = Decision(False, "NEEDS_NOT_OBSERVED",
                                    "the request is not done: these steps never produced a "
                                    "result: " + ", ".join(missing), tuple(missing))
        self.history.append(Event("finished", decision=decision))
        return decision

    # ---- audit ----------------------------------------------------------------

    def audit(self) -> list[str]:
        """Violations of the safe-stop property in the recorded history.

        Every executed step must directly follow an allowing proposal for the
        same tool, and for a commit that proposal must have been closed and
        found reachable.  An empty list means the property held.
        """
        problems = []
        last: Event | None = None
        for event in self.history:
            if event.kind == "proposed":
                last = event
            elif event.kind == "executed":
                d = last.decision if last and last.tool == event.tool else None
                if d is None or not d.allowed:
                    problems.append(f"{event.tool} was executed without an allowing check")
                elif event.tool_kind == "commit" and not (d.closed and d.verdict == "ACHIEVABLE"):
                    problems.append(f"commit {event.tool} was executed on an open or "
                                    f"unreached remainder")
                last = None
        return problems


# --------------------------------------------------------------------------
# The loop
# --------------------------------------------------------------------------

class Environment(Protocol):
    """Where tools run.  `call` returns (ok, result or error text)."""

    def call(self, tool: str, args: dict) -> tuple[bool, Any]: ...


@dataclass
class ScriptedEnvironment:
    """An environment given as a table, for tests and demonstrations.

    `results[tool]` is the value a call returns; a tool in `failing` returns
    that error on every call.  `calls` records what was executed, in order.
    """
    results: dict
    failing: dict = field(default_factory=dict)
    calls: list = field(default_factory=list)

    def call(self, tool: str, args: dict) -> tuple[bool, Any]:
        self.calls.append(tool)
        if tool in self.failing:
            return False, self.failing[tool]
        if tool not in self.results:
            return False, f"unknown tool {tool}"
        return True, self.results[tool]


@dataclass
class Trace:
    turns: list = field(default_factory=list)   # one dict per agent move
    outcome: str = "stopped"            # done | cannot_complete | refused_before_run | stopped
    answer: str = ""
    executed: list = field(default_factory=list)
    refusals: int = 0


def run(agent: Callable[[list], dict], env: Environment, tools: dict, *,
        checked: bool = True, required: tuple = (), max_turns: int = 20,
        max_failures: int = 2) -> tuple[Trace, Walker]:
    """Drive `agent` against `env`.

    `agent(turns)` gets the turns so far and returns its next move:
    {"tool", "args", "needs", "then"} or {"final", "outcome", "relies_on"}.
    With `checked=True` every move goes through the walker and a refused move
    is not executed; the refusal is given back to the agent.  With
    `checked=False` the walker only records, and every call to an existing
    tool is executed: the same loop without skillc.  `required` is the tools
    the request requires (R6); it is used only when `checked`.
    """
    walker = Walker(tools, required=required if checked else (), max_failures=max_failures)
    trace = Trace()
    if checked:
        first = walker.preflight()
        if not first.allowed:                    # refused before anything runs
            trace.outcome, trace.answer, trace.refusals = "refused_before_run", first.detail, 1
            trace.turns.append({"move": {}, "refused": first.to_dict()})
            return trace, walker
    for _ in range(max_turns):
        move = agent(trace.turns)
        turn: dict = {"move": move}
        trace.turns.append(turn)
        if "final" in move:
            outcome = move.get("outcome", "done")
            decision = walker.finish(outcome, tuple(move.get("relies_on") or ()))
            if checked and not decision.allowed:
                trace.refusals += 1
                turn["refused"] = decision.to_dict()
                continue
            trace.outcome, trace.answer = outcome, str(move.get("final") or "")
            return trace, walker
        step = Step.from_dict(move)
        decision = walker.propose(step)
        if checked and not decision.allowed:
            trace.refusals += 1
            turn["refused"] = decision.to_dict()
            continue
        if step.tool not in tools:
            turn["result"] = {"ok": False, "error": f"unknown tool {step.tool}"}
            continue
        if checked:
            walker.executed(step.tool)
        ok, value = env.call(step.tool, dict(move.get("args") or {}))
        trace.executed.append(step.tool)
        walker.observe(step.tool, ok, "" if ok else str(value))
        turn["result"] = {"ok": ok, "value" if ok else "error": value}
    return trace, walker
