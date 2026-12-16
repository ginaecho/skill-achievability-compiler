"""Bind compacted tools to an explicit runtime manifest (Gamma from the runtime).

A manifest-bound CE document says, for every tool, which runtime tool
performs it (`via`) and which resources outside the runtime it needs
(`needs`).  This module turns those bindings into the pack's capability
context deterministically, so the model no longer decides whether a tool
"exists": it only maps each operation onto a closed list.

  * `via T` with T in the manifest      -> the capability is granted;
  * `via T` with T not in the manifest  -> the capability is withdrawn, and
    every step that uses it is reported as MISSING_CAPABILITY;
  * `needs R`                           -> R becomes a precondition; it holds
    initially only if the manifest grants R, otherwise the step is reported as
    BLOCKED_GUARD naming R.

Every manifest also has the universal tool `reply` (UNIVERSAL_TOOLS): the
agent's own answer in the conversation.  A Tool `via reply` is always granted:
it is never withdrawn, needs no grant, runs no software and has effect
`local`.  The manifest files do not list it; the binder adds it.

A manifest may switch that off with `"own_answer": false`.  Then only the listed
tools can perform a step: a Tool `via reply` is withdrawn like any other tool
the runtime lacks.  This states the rule of tool-use benchmarks in which the
agent may act through its tools only.

A tool with no `via` is an error, not a guess: the caller retries with the
located message.  Nothing here reads the skill; like every front-end step,
the result is only as faithful as the bindings the model wrote.
"""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from ..checker import check
from ..pack import validate_pack
from .ce import CEError
from .toolpolicy import resolve_program


# Runtime tools every manifest has, whatever its file lists (F-b, compaction v2).
UNIVERSAL_TOOLS = {
    "reply": ("the agent's own answer in the conversation: text, a plan, a document "
              "written inline"),
}
UNIVERSAL_EFFECTS = {"reply": "local"}


@dataclass(frozen=True)
class Runtime:
    name: str
    description: str
    tools: dict            # runtime tool -> what it does
    grants: tuple          # resources the runtime provides
    lacks: tuple           # human-readable list of what it does not provide
    forbid_effects: tuple = ()   # effect classes the runtime's policy forbids
    software: str = "installable"  # one of SOFTWARE_MODES (see resolve_software)
    own_answer: bool = True      # False: `reply` is not a tool; only listed tools act

    @staticmethod
    def from_dict(d: dict) -> Runtime:
        _validate_manifest(d)
        return Runtime(d["name"], d.get("description", ""), dict(d["tools"]),
                       tuple(d.get("grants", [])), tuple(d.get("lacks", [])),
                       tuple(d.get("forbid_effects", [])),
                       d.get("software", "installable"),
                       d.get("own_answer", True))

    @property
    def all_tools(self) -> dict:
        """The manifest's tools plus the universal ones (UNIVERSAL_TOOLS), unless
        the manifest says the agent's own answer is not a tool."""
        if not self.own_answer:
            return dict(self.tools)
        return {**self.tools, **{t: d for t, d in UNIVERSAL_TOOLS.items()
                                 if t not in self.tools}}

    def has_tool(self, name: str) -> bool:
        return name in self.tools or (self.own_answer and name in UNIVERSAL_TOOLS)


SOFTWARE_MODES = ("installable", "preinstalled", "none", "session-installable")


class RuntimeManifestError(ValueError):
    """A runtime manifest does not have the documented shape."""


def _validate_manifest(d) -> None:
    def strings(value) -> bool:
        return isinstance(value, list) and all(isinstance(item, str) for item in value)

    if not isinstance(d, dict):
        raise RuntimeManifestError("a runtime manifest must be a JSON object")
    if not isinstance(d.get("name"), str) or not d["name"].strip():
        raise RuntimeManifestError("runtime name must be a non-empty string")
    if not isinstance(d.get("description", ""), str):
        raise RuntimeManifestError("runtime description must be a string")
    tools = d.get("tools")
    if not isinstance(tools, dict) or not all(
            isinstance(k, str) and k and isinstance(v, str) for k, v in tools.items()):
        raise RuntimeManifestError("runtime tools must map tool names to descriptions")
    for key in ("grants", "lacks", "forbid_effects"):
        if not strings(d.get(key, [])):
            raise RuntimeManifestError(f"runtime {key} must be a list of strings")
    if d.get("software", "installable") not in SOFTWARE_MODES:
        raise RuntimeManifestError(f"runtime software must be one of {SOFTWARE_MODES}")
    if not isinstance(d.get("own_answer", True), bool):
        raise RuntimeManifestError("runtime own_answer must be true or false")


def load_runtime(name_or_path: str) -> Runtime:
    p = Path(name_or_path)
    if p.suffix == ".json" and p.exists():
        return Runtime.from_dict(json.loads(p.read_text(encoding="utf-8")))
    ref = resources.files("skillc").joinpath(f"data/runtimes/{name_or_path}.json")
    try:
        return Runtime.from_dict(json.loads(ref.read_text(encoding="utf-8")))
    except FileNotFoundError:
        raise KeyError(f"unknown runtime {name_or_path!r}") from None


_INVENTORY: dict = {}


def inventory() -> set:
    """Names of the software installed on the machine the runtimes describe
    (data/runtimes/inventory.json, from scripts/snapshot_inventory.py)."""
    if not _INVENTORY:
        ref = resources.files("skillc").joinpath("data/runtimes/inventory.json")
        d = json.loads(ref.read_text(encoding="utf-8"))
        _INVENTORY["names"] = set(d["python"]) | set(d["executables"]) | set(d["npm"])
    return _INVENTORY["names"]


def _variants(name: str) -> set:
    n = name.strip().lower().split("==")[0].split(">=")[0].split("[")[0]
    base = {n, n.replace("_", "-"), n.replace("-", "_"), n.split("/")[-1]}
    return base | {b[len("python-"):] for b in base if b.startswith("python-")} \
        | {b[len("py"):] for b in base if b.startswith("py") and len(b) > 4}


def resolve_software(name: str, runtime: Runtime) -> tuple[bool, str]:
    """Whether a Tool that `runs` this software can run in the runtime.

    installable         -> always (a registry is reachable; absence on the machine
                           is never evidence that software cannot be installed);
    preinstalled        -> only if the machine's inventory has it (no installs);
    none                -> never (the runtime cannot execute software at all);
    session-installable -> only while the runtime grants `package_registries` (a
                           per-session sandbox: the install does not survive the
                           session, and a network-isolated project has no registry).
                           Monitor.effective() removes a grant observed missing
                           during a run, so an install that failed for lack of a
                           registry makes every `runs` of that plan unavailable."""
    if runtime.software == "none":
        return False, "this runtime cannot run software"
    if runtime.software == "preinstalled":
        if _variants(name) & inventory():
            return True, "installed on the machine"
        return False, "not installed, and this runtime cannot install software"
    if runtime.software == "session-installable":
        if "package_registries" in runtime.grants:
            return True, ("installable from public registries into this session only; "
                          "the install does not survive the session")
        return False, "no package registry is reachable from this sandbox"
    return True, "installable from public registries"


@dataclass
class Binding:
    pack: dict
    withdrawn: dict = field(default_factory=dict)   # tool -> runtime tool it named
    blocked: dict = field(default_factory=dict)     # tool -> resources not granted
    pruned: list = field(default_factory=list)      # "role:branch" labels removed


def _prune(steps: list, dead: set, pruned: list) -> bool:
    """Drop the branches of the agent's own (non-external) choices that invoke
    a dead Tool, when a runnable branch remains.  Returns whether `steps` can
    run.  The whole-session typing judgment quantifies over every branch of a
    choice, so without this a skippable branch the runtime cannot run would
    refute the protocol even though the agent never needs to take it."""
    ok = True
    for step in steps:
        (kind, body), = step.items()
        if kind == "act":
            ok &= body["cap"] not in dead
        elif kind == "rec":
            ok &= _prune(body["body"], dead, pruned)
        elif kind == "choice":
            live = {lbl: _prune(br, dead, pruned)
                    for lbl, br in body["branches"].items()}
            if body.get("external"):
                ok &= all(live.values())
            elif any(live.values()):
                for lbl in [lbl for lbl, run in live.items() if not run]:
                    del body["branches"][lbl]
                    if lbl in (body.get("assumes") or {}):
                        del body["assumes"][lbl]
                    pruned.append(f"{body['by']}:{lbl}")
                if "assumes" in body and not body["assumes"]:
                    del body["assumes"]
            else:
                ok = False
    return ok


def _spawn_to_act(steps: list, by: str) -> list:
    out = []
    for s in steps:
        (kind, body), = s.items()
        if kind == "spawn":
            out.append({"act": {"cap": SPAWN_TOOL, "by": by}})
        elif kind == "choice":
            out.append({"choice": {**body, "branches": {
                k: _spawn_to_act(v, by) for k, v in body["branches"].items()}}})
        elif kind == "rec":
            out.append({"rec": {**body, "body": _spawn_to_act(body["body"], by)}})
        else:
            out.append(s)
    return out


SPAWN_TOOL = "agent_spawn"


def _guard(cap: dict, guards: list) -> None:
    """Prepend `guards` to the capability's precondition."""
    pre = cap.get("pre", True)
    cap["pre"] = {"and": guards} if pre is True else {"and": [*guards, pre]}


def bind_runtime(pack: dict, bindings: dict, runtime: Runtime,
                 prune: bool = True, library=None, software: bool = False) -> Binding:
    """Apply `via`/`needs` bindings to a parsed pack under `runtime`.

    With `prune` (the default), branches of the agent's own choices that only
    a withdrawn or blocked Tool could run are removed: the runtime restricts
    what the agent can choose, not what the environment can.

    With a tool-policy `library` (frontend.toolpolicy), three more facts are
    bound: a Tool whose `effect` the runtime forbids is blocked by a
    `policy:<effect>` guard; a Tool that `runs` a program the library knows
    to be unavailable here is withdrawn; and, when the runtime has no
    `agent_spawn` tool, every `spawn` step becomes an act of that missing
    capability (MISSING_CAPABILITY is decided before the undecidable
    dynamic-topology boundary)."""
    out = deepcopy(pack)
    res = Binding(out)

    def withdraw(name: str, why: str) -> None:
        res.withdrawn[name] = why
        del out["capabilities"][name]

    for name in list(out["capabilities"]):
        b = bindings.get(name)
        if not b or not b.get("via"):
            raise CEError(f"Tool `{name}` has no 'via' clause: say which runtime "
                          f"tool performs it ({', '.join(sorted(runtime.tools))}), "
                          "or name what it would need", b.get("line") if b else None)
        if not runtime.has_tool(b["via"]):     # `reply` is never withdrawn
            withdraw(name, b["via"])
            continue
        needs = list(b.get("needs") or [])
        if needs:
            missing = [r for r in needs if r not in runtime.grants]
            # A literal false makes an environment refusal immune to the pack:
            # `needs:`/`policy:` atoms are pack predicates it could add itself.
            _guard(out["capabilities"][name],
                   ([False] if missing else []) + [f"needs:{r}" for r in needs])
            if missing:
                res.blocked[name] = missing
            for r in needs:
                if r in runtime.grants and f"needs:{r}" not in out["init_true"]:
                    out["init_true"].append(f"needs:{r}")
        if software:
            for prog in b.get("runs") or []:
                ok, why = resolve_software(prog, runtime)
                if not ok:
                    withdraw(name, f"software:{prog} ({why})")
                    break
            if name not in out["capabilities"]:
                continue
        if library is not None:
            for prog in b.get("runs") or []:
                status, why = resolve_program(prog, runtime, library)
                if status == "unavailable":
                    withdraw(name, f"program:{prog} ({why})")
                    break
            if name in out["capabilities"] and b.get("effect") in runtime.forbid_effects:
                guard = f"policy:{b['effect']}"
                _guard(out["capabilities"][name], [False, guard])
                res.blocked.setdefault(name, []).append(guard)
    dead = set(res.withdrawn) | set(res.blocked)
    if library is not None and SPAWN_TOOL not in runtime.tools:
        by = (out.get("roles") or ["agent"])[0]
        converted = _spawn_to_act(out["protocol"], by)
        if converted != out["protocol"]:
            out["protocol"] = converted
            if by not in out["roles"]:
                out["roles"] = list(out["roles"]) + [by]
            res.withdrawn[SPAWN_TOOL] = SPAWN_TOOL
            dead.add(SPAWN_TOOL)
    if prune:
        _prune(out["protocol"], dead, res.pruned)
    validate_pack(out)
    return res


def repair_violations(before, after) -> list[str]:
    """Deterministic guard for a counterexample-guided repair.

    `before` and `after` are `ParseResult`s of the refuted document and of the
    model's repair.  The repair prompt forbids weakening the Goal and dropping
    a `needs` the skill really has; a prompt rule is not a guarantee, so the
    two checkable halves are enforced here: the Goal must be unchanged, and a
    Tool that survives the repair must keep every resource it needed.  (A Tool
    may still be removed or made skippable; that judgement stays semantic.)
    """
    out = []
    if (json.dumps(before.pack.get("goal"), sort_keys=True)
            != json.dumps(after.pack.get("goal"), sort_keys=True)):
        out.append("the Goal changed")
    if (json.dumps(getattr(before, "live_goal", None), sort_keys=True)
            != json.dumps(getattr(after, "live_goal", None), sort_keys=True)):
        out.append("the Live goal changed")
    for name, b in sorted(before.bindings.items()):
        a = after.bindings.get(name)
        if a is None:
            continue
        dropped = sorted(set(b.get("needs") or []) - set(a.get("needs") or []))
        if dropped:
            out.append(f"Tool `{name}` kept but no longer needs "
                       + ", ".join(f"`{r}`" for r in dropped))
        lost = sorted(set(b.get("runs") or []) - set(a.get("runs") or []))
        if lost:
            out.append(f"Tool `{name}` kept but no longer runs "
                       + ", ".join(f"`{p}`" for p in lost))
        if b.get("effect") and a.get("effect") != b.get("effect"):
            out.append(f"Tool `{name}` kept but its effect changed from "
                       f"`{b['effect']}`")
    return out


def check_levels(pack: dict, live_goal=None, scope: str = "protocol") -> dict:
    """Two-level verdicts for a runtime-bound pack.

    `core` checks the pack's own Goal (the deliverable the runtime can hand
    over); `live` checks Goal and Live goal together (the effect outside the
    runtime, e.g. a public deployment).  Both are ordinary, deterministic
    `check` calls; `live` is None when the document has no Live goal.
    """
    core = check(pack, scope=scope)
    if live_goal is None:
        return {"core": core, "live": None}
    both = deepcopy(pack)
    both["goal"] = {"and": [pack["goal"], live_goal]}
    return {"core": core, "live": check(both, scope=scope)}


# Added to the prompt for a manifest with `"own_answer": false`.  It overrides the
# prompt's rules about `via reply` for that runtime and tells the model to keep a
# step no listed tool performs, so the binder can withdraw it.
CLOSED_TOOLS_NOTE = (
    "In THIS runtime the agent's own answer is NOT a tool: `reply` does not exist, "
    "and this overrides every rule above about `via reply`. Every step the text "
    "asks for, including writing, planning, analysing, translating and reporting, "
    "is a Tool that one of the listed tools must perform. Bind a step to a listed "
    "tool only if that tool's description says it does exactly that step. If no "
    "listed tool does a step, keep the step: declare its Tool and write after "
    "'via' a short name for the kind of tool it would need. Never drop a step and "
    "never bind it to a tool that does something else.\n")


def runtime_note(runtime: Runtime, universal: bool = False) -> str:
    """The prompt section that tells the compactor what the runtime is.

    With `universal` (prompt P2g+) the tool list also shows UNIVERSAL_TOOLS
    (`reply`); without it the text is exactly P2g's."""
    listed = runtime.all_tools if universal else runtime.tools
    tools = "\n".join(f"  - `{t}`: {d}" for t, d in listed.items())
    lacks = "\n".join(f"  - {x}" for x in runtime.lacks)
    grants = ", ".join(f"`{g}`" for g in runtime.grants)
    return (
        f"\nRUNTIME `{runtime.name}`: {runtime.description}\n"
        f"Its tools (the ONLY values allowed after 'via'):\n{tools}\n"
        f"It does NOT provide:\n{lacks}\n"
        f"Resources it grants (usable after 'needs'): {grants}.\n"
        + ("" if runtime.own_answer else CLOSED_TOOLS_NOTE))


# --------------------------------------------------------------------------
# Typed needs (compaction prompt P2g+t)
# --------------------------------------------------------------------------
# Under P2g+ a Tool's `needs` is a free resource name, and the prompt shows the
# runtime's grants.  A model can then write the name of a grant it saw
# (`allowlisted_internet`, `preinstalled_software`) for work that needs one
# particular host or program, and such a need is satisfied by construction.
# With P2g+t the Tool names the thing itself as `kind:name` and the manifest
# evaluator decides whether the runtime has it: the model states the
# dependency and never its availability.

import re  # noqa: E402  (kept below the binder: documentation quotes its line numbers)

TYPED_NEED_KINDS = ("program", "egress", "credential", "account", "connector", "tool",
                    "platform", "hardware")


def is_typed_need(need: str) -> bool:
    """Whether a `needs` name is a typed dependency `kind:name`."""
    kind, sep, name = need.partition(":")
    return bool(sep) and kind.strip().lower() in TYPED_NEED_KINDS and bool(name.strip())


# A lacks sentence that closes the network: only the listed hosts are open.
EGRESS_CLOSED = re.compile(r"\bhosts outside the egress allow-list\b|"
                           r"\bother hosts are refused\b", re.I)
# A host or service on the machine itself is not egress.
LOCAL_EGRESS = re.compile(r"\b(localhost|127\.0\.0\.1|0\.0\.0\.0|local|loopback)\b", re.I)
# File tools under the names other agent products give them.
FILE_TOOL_ALIASES = {"strreplace": "edit", "strreplaceeditor": "edit",
                     "strreplacebasededittool": "edit", "applypatch": "edit",
                     "editfile": "edit", "createfile": "write", "writefile": "write",
                     "readfile": "read", "view": "read", "viewfile": "read"}


# Names a document uses for a registry, by the host label that serves it.
REGISTRY_NAMES = {"pip": "pypi", "apt": "ubuntu", "go": "golang", "gh": "github",
                  "ghcr": "github", "node": "npmjs", "npx": "npmjs", "yarn": "npmjs",
                  "pnpm": "npmjs", "dotnet": "nuget"}


def _allow_listed(name: str, allow) -> str | None:
    """The allow-list host a service name written without a host means, if any:
    a word of the name is a host label, starts one or is started by one
    (`npm registry` -> registry.npmjs.org, `PyPI` -> pypi.org), or is a usual
    name of the registry a label serves (`pip`, `apt`)."""
    words = {w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) >= 3}
    words |= {REGISTRY_NAMES[w] for w in re.findall(r"[a-z0-9]+", name.lower())
              if w in REGISTRY_NAMES}
    generic = {"registry", "proxy", "archive", "api", "www", "files", "raw", "objects",
               "codeload", "sum", "com", "org", "net", "the", "and", "site", "server",
               "package", "packages", "index", "download", "downloads", "hub", "docs"}
    words -= generic
    for host in allow:
        for label in host.lower().lstrip("*.").split(".")[:-1]:
            if label in generic or len(label) < 3:
                continue
            if any(label.startswith(w) or w.startswith(label) for w in words):
                return host
    return None


def typed_need(need: str, runtime: Runtime) -> tuple[str, str]:
    """(status, basis) of a typed need in `runtime`, from the manifest
    evaluator (`env.manifest.typed_requirement_status`).

    Only `unavailable` blocks a Tool.  `unknown` does not: a manifest that is
    silent about a host or a program is no evidence against it.  Three cases
    are decided around the evaluator, each from what the manifest states:
      * a file tool under another product's name (`StrReplace`) is the
        runtime's own file tool;
      * a host or service on the machine itself is available;
      * a host or service the evaluator cannot place is unavailable when the
        runtime denies every host (`egress_deny: ["*"]`) or a lacks sentence
        says that only the allow-listed hosts are open."""
    from ..env.manifest import manifest_facts, typed_requirement_status
    kind, _, name = need.partition(":")
    kind, name = kind.strip().lower(), name.strip()
    if kind == "tool":
        alias = FILE_TOOL_ALIASES.get(re.sub(r"[^a-z0-9]", "", name.lower()))
        if alias and runtime.has_tool(alias):
            return "available", f"tools: {alias}"
    if kind == "egress" and LOCAL_EGRESS.search(name):
        return "available", "a host on the machine itself"
    facts = manifest_facts(runtime)
    status, basis = typed_requirement_status(kind, name, facts)
    if kind == "egress" and status == "unknown":
        if "*" in (facts.egress_deny or ()):
            return "unavailable", "egress_deny: *"
        opened = _allow_listed(name, facts.egress_allow or ())
        if opened:
            return "available", f"egress_allow: {opened}"
        if facts.egress_allow:
            for entry in facts.lacks:
                if EGRESS_CLOSED.search(entry):
                    return "unavailable", f"lacks: {entry}"
    return status, basis


_bind_runtime_untyped = bind_runtime


def bind_runtime(pack: dict, bindings: dict, runtime: Runtime,    # noqa: F811
                 prune: bool = True, library=None, software: bool = False) -> Binding:
    """`bind_runtime` with typed needs and declared effects.

    A typed need (`program:docker`, `egress:npm registry`, ...) that the
    manifest does not make unavailable counts as granted; one it makes
    unavailable blocks its Tool like any resource the runtime does not grant.
    Without a tool-policy library, a Tool that declares an effect the runtime
    forbids is blocked by a `policy:<effect>` need.  Everything else is the
    binding above, unchanged; `Binding.typed` maps each typed need to its
    (status, basis)."""
    from dataclasses import replace
    typed: dict = {}
    bindings = {name: dict(b) for name, b in bindings.items()}
    searched = set()
    for b in bindings.values():
        for need in b.get("needs") or []:
            if not is_typed_need(need):
                continue
            if b.get("via") == "web_search" and need.lower().startswith("egress:"):
                # the runtime's search tool is the access to the public web
                searched.add(need)
            elif need not in typed:
                typed[need] = typed_need(need, runtime)
        if searched & set(b.get("needs") or []):
            b["needs"] = [n for n in b["needs"] if n not in searched or b.get("via") != "web_search"]
        if library is None and b.get("effect") in runtime.forbid_effects:
            b["needs"] = list(b.get("needs") or []) + [f"policy:{b['effect']}"]
    usable = tuple(n for n, (status, _) in typed.items()
                   if status != "unavailable" and n not in runtime.grants)
    bound_to = replace(runtime, grants=tuple(runtime.grants) + usable) if usable else runtime
    res = _bind_runtime_untyped(pack, bindings, bound_to, prune=prune, library=library,
                                software=software)
    res.typed = typed
    return res
