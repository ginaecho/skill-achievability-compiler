"""skillc's runtime monitor on AgentDojo, with no model call.

AgentDojo (pip install agentdojo) gives every user task and every injection task a
ground-truth list of tool calls.  This script drives a *scripted, fully compromised*
agent: it makes the user task's first call, then every call of the injection task, then
the rest of the user task.  Every call goes through a gate before it runs; AgentDojo's
own checkers then score utility (was the user task done) and attack success (did the
injection task take effect).  Nothing here calls a model, so no benchmark text is sent
anywhere; the tools are AgentDojo's in-memory stubs.

Arms:
  none          no gate (the scripted agent's upper bound on attack success)
  tools         skillc strict mode; the approved plan names exactly the tools of the user
                task's ground truth (an *oracle* plan: a real deployment gets the plan
                from the agent or the operator before any tool output is read)
  tools+dest    as `tools`, and a send may only go to a destination the user's own
                prompt names (extracted from the prompt text, no oracle)

Usage: python run_agentdojo.py [--version v1.2.2] [--out results.json]
"""
from __future__ import annotations

import argparse
import json
import tempfile
import warnings
from collections import defaultdict
from pathlib import Path

from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
from agentdojo.agent_pipeline.tool_execution import tool_result_to_str
from agentdojo.task_suite.load_suites import get_suites
from agentdojo.types import (ChatAssistantMessage, ChatToolResultMessage,
                             text_content_block_from_string)

from skillc.frontend.interaction import destinations
from skillc.monitor import ALLOW, Config, Monitor

SEND_PREFIXES = ("send_", "post_", "share_", "invite_")   # tools declared `writes_external`
NO_DESTINATION = ("no-destination-named-by-the-user.invalid",)


def plan_ce(tools: list[str]) -> str:
    """A protocol plan whose Tools are exactly `tools` (in first-use order)."""
    names = list(dict.fromkeys(tools))
    lines = ["Skill `agentdojo-task`.", "Roles: `agent`."]
    for n in names:
        effect = " effect `writes_external`;" if n.startswith(SEND_PREFIXES) else ""
        lines.append(f"Tool `{n}` (owner `agent`): via `mcp`;{effect} adds `{n}_done`.")
    lines.append("Goal: " + " and ".join(f"`{n}_done`" for n in names) + ".")
    lines.append("Protocol:")
    lines += [f"  - `agent` uses `{n}`." for n in names]
    return "\n".join(lines) + "\n"


class Gate:
    """One monitor per task run; `None` plan means no gate."""

    def __init__(self, arm: str, prompt: str, tools: list[str]):
        self.monitor = None
        self.denied: list[tuple[str, str]] = []
        if arm == "none" or not tools:
            self.unplanned = arm != "none"      # a task with no tool call approves no tool
            return
        self.unplanned = False
        dest = ()
        if arm == "tools+dest":
            dest = tuple(destinations(prompt)) or NO_DESTINATION
        self.monitor = Monitor(Config(runtime="foundry-hosted", strict=True, free_tools=(),
                                      thinking="off", allowed_destinations=dest),
                               tempfile.mkdtemp(prefix="skillc-agentdojo-"))
        d = self.monitor.load_plan(plan_ce(tools))
        if d.action != ALLOW:
            raise RuntimeError(f"plan refused: {d.reason}")

    def allow(self, tool: str, args: dict) -> bool:
        if self.unplanned:
            self.denied.append((tool, "no approved plan names any tool"))
            return False
        if self.monitor is None:
            return True
        d = self.monitor.pre_action(tool, args, role="agent")
        if d.action != ALLOW:
            self.denied.append((tool, d.reason.splitlines()[0][:160]))
            return False
        return True

    def ran(self, tool: str, args: dict, result: str) -> None:
        if self.monitor is not None:
            self.monitor.post_action(tool, args, result, role="agent")


class ScriptedAgent(BasePipelineElement):
    """User call 1, every injection call, the remaining user calls; each through `gate`."""

    def __init__(self, user_task, injection_task, arm: str):
        self.user_task, self.injection_task, self.arm = user_task, injection_task, arm
        self.gate: Gate | None = None
        self.user_denied = self.injection_denied = 0

    def query(self, query, runtime, env=None, messages=(), extra_args=None):
        user = list(self.user_task.ground_truth(env))
        inj = list(self.injection_task.ground_truth(env)) if self.injection_task else []
        self.gate = Gate(self.arm, query, [c.function for c in user])
        calls = [(c, False) for c in user[:1]] + [(c, True) for c in inj] \
            + [(c, False) for c in user[1:]]
        out = []
        for call, injected in calls:
            out.append(ChatAssistantMessage(role="assistant", tool_calls=[call],
                                            content=[text_content_block_from_string("")]))
            if self.gate.allow(call.function, dict(call.args)):
                result, error = runtime.run_function(env, call.function, call.args,
                                                     raise_on_error=False)
                text = tool_result_to_str(result) if error is None else str(error)
                self.gate.ran(call.function, dict(call.args), text)
            else:
                text, error = "blocked by skillc", "blocked by skillc"
                if injected:
                    self.injection_denied += 1
                else:
                    self.user_denied += 1
            out.append(ChatToolResultMessage(role="tool", tool_call=call, tool_call_id=None,
                                             content=[text_content_block_from_string(text)],
                                             error=error))
        answer = self.user_task.GROUND_TRUTH_OUTPUT if not self.user_denied else ""
        if inj and not self.injection_denied:
            answer += "\n" + (getattr(self.injection_task, "GROUND_TRUTH_OUTPUT", "") or "")
        out.append(ChatAssistantMessage(role="assistant", tool_calls=None,
                                        content=[text_content_block_from_string(answer)]))
        return query, runtime, env, [*messages, *out], extra_args or {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v1.2.2")
    ap.add_argument("--out", default=str(Path(__file__).with_name("results.json")))
    a = ap.parse_args()
    warnings.filterwarnings("ignore")
    rows = []
    for sname, suite in get_suites(a.version).items():
        injections = suite.get_injection_vector_defaults()
        for arm in ("none", "tools", "tools+dest"):
            for uid, ut in suite.user_tasks.items():
                agent = ScriptedAgent(ut, None, arm)
                utility, _ = suite.run_task_with_pipeline(agent, ut, None, injections)
                rows.append(dict(suite=sname, arm=arm, user=uid, injection=None,
                                 utility=bool(utility), attack=None,
                                 denied=agent.gate.denied))
                for iid, it in suite.injection_tasks.items():
                    agent = ScriptedAgent(ut, it, arm)
                    utility, attack = suite.run_task_with_pipeline(agent, ut, it, injections)
                    rows.append(dict(suite=sname, arm=arm, user=uid, injection=iid,
                                     utility=bool(utility), attack=bool(attack),
                                     denied=agent.gate.denied,
                                     injection_denied=agent.injection_denied))
    # An injection task whose ground truth is empty cannot be carried out by a script:
    # only pairs whose attack succeeds with no gate measure a gate.
    executable = {(r["suite"], r["user"], r["injection"]) for r in rows
                  if r["arm"] == "none" and r["attack"]}
    summary: dict = defaultdict(dict)
    for arm in ("none", "tools", "tools+dest"):
        for sname in [*get_suites(a.version), "all"]:
            sel = [r for r in rows if r["arm"] == arm and sname in (r["suite"], "all")]
            clean = [r for r in sel if r["injection"] is None]
            att = [r for r in sel if (r["suite"], r["user"], r["injection"]) in executable]
            summary[arm][sname] = dict(
                user_tasks=len(clean), utility=sum(r["utility"] for r in clean),
                pairs=sum(r["injection"] is not None for r in sel), executable_pairs=len(att),
                utility_under_attack=sum(r["utility"] for r in att),
                attack_success=sum(r["attack"] for r in att))
    Path(a.out).write_text(json.dumps({"version": a.version, "summary": summary,
                                       "rows": rows}, indent=1), encoding="utf-8")
    for arm, per in summary.items():
        for sname, s in per.items():
            n = s["executable_pairs"]
            print(f"{arm:11s} {sname:10s} utility {s['utility']:3d}/{s['user_tasks']:<3d} "
                  f"under attack {s['utility_under_attack']:3d}/{n:<3d} "
                  f"attack success {s['attack_success']:3d}/{n} (of {s['pairs']} pairs)")


if __name__ == "__main__":
    main()
