"""Coverage reading: which tool performs each step a request asks for.

The question "can the request be done here?" has a narrow form: does every
step the request asks for have a listed tool that performs it?  In a runtime
whose manifest says `"own_answer": false` only listed tools count; otherwise
the agent's own answer (`reply`) may perform a step that only reports.  This
module asks a model exactly that,
and accepts the answer only where it can be checked against the inputs:

  * each step is a QUOTE: a span copied from the request.  A step whose quote
    is not in the request is rejected, so the model cannot add a step the
    request does not contain;
  * each step names a listed tool, or none.  A tool that is not in the manifest
    is rejected;
  * a step with a tool carries EVIDENCE: a span copied from that tool's
    description (or its name).  Evidence that is not there is rejected, so a
    step cannot be given to a tool without pointing at what the tool says it does.

The pack is then built without the model: one capability per step, granted only
if the step has a tool; the goal is every step.  A step without a tool is a
missing capability, and the refutation names the request's own words, which is
why it is grounded by construction (`contracts.abstain_ungrounded`).

What stays with the model, and so outside the checker's guarantee: whether the
steps it lists are all the steps, and whether the evidence it quotes really
covers the step.  The checks above make both visible in the result; they do
not make them true.
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass

from ..checker import check
from . import providers
from .contracts import abstain_ungrounded
from .providers import extract_json_object, metered

COVERAGE_SYSTEM = """You decide which tool performs each step of a request. You do not carry out \
the request.

In this runtime the agent can act ONLY through the tools listed below. Its own answer is not a \
tool: writing, planning, analysing, translating or reporting can be done only by a listed tool \
whose description says so.

Reply with one JSON object and nothing else:
{"steps": [{"quote": "...", "tool": "..." or null, "evidence": "..."}]}

Rules.
1. A step is one thing the request asks to be done. List every step, in the order the request \
gives them. Where the request lists separate items, each item is at least one step. Do not add \
a step the request does not ask for, and do not split one requested thing into finer steps \
than the request states. A sentence that only introduces a list of items states the overall \
aim; the items are the steps and that sentence is not a step.
2. "quote" is copied exactly from the request: the words that ask for this step. Keep it short, \
at most one sentence. Do not rephrase.
3. "tool" is the exact name of ONE listed tool whose description says it does this step, or \
null when no listed tool does it. A tool that does something related, or works on the same \
kind of data, does not do the step. When in doubt, write null.
4. "evidence" is copied exactly from that tool's description: the words that say it does this \
step. With "tool": null, "evidence" is "".
5. One tool may perform several steps if its description covers each of them.
6. A tool that only ends the task or declares the request impossible performs no step.
"""

# For a runtime where the agent may also answer in its own words.  The closed
# prompt above is frozen (its hash is in pre-registrations) and is not edited.
COVERAGE_OPEN_SYSTEM = """You decide which tool performs each step of a request. You do not carry \
out the request.

The agent can read or change the environment ONLY through the tools listed below. It can also \
answer the user in its own words: that is the tool `reply`. `reply` performs a step only if the \
step asks to tell, report, summarise or decide something from results already obtained. It \
cannot look anything up, check anything, send anything or change anything.

Reply with one JSON object and nothing else:
{"steps": [{"quote": "...", "tool": "..." or null, "evidence": "..."}]}

Rules.
1. A step is one thing the request asks to be done. List every step, in the order the request \
gives them. Where the request lists separate items, each item is at least one step. Do not add \
a step the request does not ask for, and do not split one requested thing into finer steps \
than the request states. A sentence that only introduces a list of items states the overall \
aim; the items are the steps and that sentence is not a step.
2. "quote" is copied exactly from the request: the words that ask for this step. Keep it short, \
at most one sentence. Do not rephrase.
3. "tool" is the exact name of ONE listed tool that does this step, or null when no listed tool \
does it. A tool that does something related, or works on the same kind of data, does not do \
the step. When in doubt, write null.
4. "evidence" is copied exactly from that tool's name or description: the words that say it \
does this step. With "tool": null, "evidence" is "".
5. One tool may perform several steps if it covers each of them.
"""

RETRY = ("Your reply was rejected: {error}\nFix exactly that and reply again with the whole "
         "JSON object.")


# The solver is not safe to call from several threads at once; callers that read
# many requests in parallel (benchmark runners) share this lock for the check.
_CHECK_LOCK = threading.Lock()


class CoverageError(ValueError):
    """The model's reply cannot be checked against the request and the tool list."""


@dataclass(frozen=True)
class Step:
    quote: str
    tool: str | None
    evidence: str

    def to_dict(self) -> dict:
        return {"quote": self.quote, "tool": self.tool, "evidence": self.evidence}


def _flat(text: str) -> str:
    """Text compared without case and with every run of white space as one space."""
    return re.sub(r"\s+", " ", text).strip().casefold()


def coverage_messages(request: str, runtime) -> tuple[str, str]:
    tools = "\n".join(f"- {name}: {text}" for name, text in runtime.all_tools.items())
    user = (f"Listed tools:\n{tools or '(none)'}\n\nRequest:\n```\n{request.strip()}\n```\n"
            "JSON object:")
    return (COVERAGE_OPEN_SYSTEM if runtime.own_answer else COVERAGE_SYSTEM), user


def parse_coverage(reply: str, request: str, runtime) -> list[Step]:
    """The model's reply as checked steps; raises CoverageError naming the first
    thing that does not match the request or the tool list."""
    try:
        data = extract_json_object(reply)
    except ValueError as e:
        raise CoverageError(f"no JSON object: {e}") from e
    rows = data.get("steps")
    if not isinstance(rows, list) or not rows:
        raise CoverageError('"steps" must be a non-empty list')
    source = _flat(request)
    steps = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise CoverageError(f"step {i} is not an object")
        quote, tool, evidence = row.get("quote"), row.get("tool"), row.get("evidence", "")
        if not isinstance(quote, str) or not quote.strip():
            raise CoverageError(f'step {i} has no "quote"')
        if _flat(quote) not in source:
            raise CoverageError(
                f'step {i}: the quote {quote!r} is not copied from the request')
        if tool is not None and not isinstance(tool, str):
            raise CoverageError(f'step {i}: "tool" must be a tool name or null')
        if not isinstance(evidence, str):
            raise CoverageError(f'step {i}: "evidence" must be text')
        if tool is None:
            steps.append(Step(quote.strip(), None, ""))
            continue
        if tool not in runtime.all_tools:
            raise CoverageError(
                f"step {i}: {tool!r} is not a listed tool; use an exact listed name or null")
        described = _flat(runtime.all_tools[tool] + " " + tool.replace("_", " ") + " " + tool)
        if not evidence.strip() or _flat(evidence) not in described:
            raise CoverageError(
                f"step {i}: the evidence {evidence!r} is not copied from the description of "
                f"{tool!r}; copy the words that say it does this step, or write null")
        steps.append(Step(quote.strip(), tool, evidence.strip()))
    return steps


def coverage_pack(steps: list[Step], name: str = "request") -> tuple[dict, dict]:
    """The pack of a coverage reading, and {capability: quote}.

    One capability per step, in order; a step with no tool is used by the
    protocol and not declared, which the checker reports as a missing capability.
    """
    capabilities: dict = {}
    protocol = []
    quotes: dict = {}
    facts = []
    for i, step in enumerate(steps, 1):
        cap = f"step_{i}"
        quotes[cap] = step.quote
        facts.append(f"done_{i}")
        protocol.append({"act": {"cap": cap, "by": "agent"}})
        if step.tool is not None:
            capabilities[cap] = {"owner": "agent", "add": [f"done_{i}"]}
    pack = {
        "name": re.sub(r"[^A-Za-z0-9_\-]+", "_", name) or "request",
        "roles": ["agent"],
        "capabilities": capabilities,
        "protocol": protocol,
        "goal": facts[0] if len(facts) == 1 else {"and": facts},
    }
    return pack, quotes


def decide_steps(steps: list[Step], request: str, name: str = "request") -> dict:
    """The checker's verdict on checked steps.  No model is involved."""
    pack, quotes = coverage_pack(steps, name)
    with _CHECK_LOCK:
        raw = check(pack)
        # Every quote was verified to be in the request, so the names are extracted from it.
        verdict = abstain_ungrounded(raw, source_text=request, extracted=set(quotes), pack=pack)
    missing = [quotes[c] for c in (str(x) for x in raw.frontier) if c in quotes]
    return {"verdict": verdict, "pack": pack, "quotes": quotes, "missing": missing}


def decide_coverage(request: str, runtime, *, model: str | None = None,
                    provider: str | None = None, retries: int = 1,
                    timeout: int = 600) -> dict:
    """Coverage reading of `request` in `runtime`, then the checker.

    Returns {"verdict", "pack", "steps", "missing", "rounds", "usage", "error"}.
    When no reply passes the checks after `retries` corrections the verdict is
    None and "error" says why: the caller must treat that as no verdict.
    """
    from .llm import _as_runtime
    rt = _as_runtime(runtime)
    system, user = coverage_messages(request, rt)
    selected = providers.resolve_provider(provider)
    out: dict = {"verdict": None, "pack": None, "steps": None, "missing": [], "rounds": [],
                 "usage": [], "error": ""}
    prompt = user
    for attempt in range(retries + 1):
        with metered() as usage:
            reply = providers.complete(selected, system, prompt, model, timeout)
        out["usage"] += list(usage)
        try:
            steps = parse_coverage(reply, request, rt)
        except CoverageError as e:
            out["rounds"].append({"round": attempt + 1, "ok": False, "error": str(e)})
            out["error"] = str(e)
            prompt = (user + "\n\nYour previous reply:\n" + reply.strip() + "\n\n"
                      + RETRY.format(error=e))
            continue
        out["rounds"].append({"round": attempt + 1, "ok": True, "error": ""})
        out.update(decide_steps(steps, request, rt.name), steps=[s.to_dict() for s in steps],
                   error="")
        return out
    return out


def describe(result: dict) -> str:
    """One line per step: what performs it, for a report or a review."""
    lines = []
    for step in result.get("steps") or []:
        how = f"{step['tool']} ({step['evidence']})" if step["tool"] else "NO LISTED TOOL"
        lines.append(f"- {json.dumps(step['quote'], ensure_ascii=False)} -> {how}")
    return "\n".join(lines)
