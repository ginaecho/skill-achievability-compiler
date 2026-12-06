"""Typed needs (compaction prompt P2g+t): a Tool names the concrete thing it
depends on as `kind:name`, and the runtime manifest decides whether it is there.

No model is called: the CE documents below stand for what a model would write."""
from __future__ import annotations

import pytest

from skillc.checker import check
from skillc.frontend import prompts
from skillc.frontend.ce import parse_ce_detailed
from skillc.frontend.runtime import bind_runtime, is_typed_need, load_runtime, typed_need
from skillc.frontend.urlguard import find_urls

RUNTIMES = ("claude-code-cloud", "developer-sandbox", "offline-workstation", "office-assistant")


def pack(tool_clauses: str) -> str:
    return ("Skill `t`.\nRoles: `agent`, `user`.\n"
            f"Tool `work` (owner `agent`): {tool_clauses}; adds `done`.\n"
            "Initially true: none.\nGoal: `done`.\nProtocol:\n  - `agent` uses `work`.\n")


def decide(tool_clauses: str, runtime: str):
    parsed = parse_ce_detailed(pack(tool_clauses))
    bound = bind_runtime(parsed.pack, parsed.bindings, load_runtime(runtime))
    return check(bound.pack), bound


def test_only_kind_colon_name_is_a_typed_need():
    assert is_typed_need("program:docker") and is_typed_need("egress:npm registry")
    assert not is_typed_need("aws_account") and not is_typed_need("policy:writes_external")
    assert not is_typed_need("program:") and not is_typed_need("needs:shell")


@pytest.mark.parametrize("clauses, runtime, achievable", [
    # a daemon the manifest says is missing
    ("via `bash`; needs `program:docker`", "claude-code-cloud", False),
    # a registry the allow-list opens, and a program installable from it
    ("via `bash`; needs `program:pytest`, `egress:PyPI`", "claude-code-cloud", True),
    # no network of any kind: a named service is unreachable even without a host
    ("via `bash`; needs `egress:npm registry`", "offline-workstation", False),
    ("via `bash`; needs `egress:Maven Central`", "offline-workstation", False),
    # the manifest is silent about the host: unknown never blocks
    ("via `bash`; needs `egress:Maven Central`", "developer-sandbox", True),
    # hardware, platform, account, connector and a named agent tool
    ("via `bash`; needs `hardware:GPU`", "claude-code-cloud", False),
    ("via `bash`; needs `platform:macOS`", "developer-sandbox", False),
    ("via `bash`; needs `account:Cloudflare`", "developer-sandbox", False),
    ("via `web_search`; needs `connector:perplexity`", "office-assistant", False),
    ("via `ask_user`; needs `tool:joyride_request_human_input`", "claude-code-cloud", False),
    # the runtime's search tool is itself the access to the public web
    ("via `web_search`; needs `egress:public web search`", "claude-code-cloud", True),
    ("via `web_fetch`; needs `egress:FRED database`", "claude-code-cloud", False),
    # a connector the runtime does have
    ("via `notion`; needs `connector:notion`", "claude-code-cloud", True),
])
def test_the_manifest_decides_a_typed_need(clauses, runtime, achievable):
    verdict, bound = decide(clauses, runtime)
    assert (verdict.label == "ACHIEVABLE") is achievable, (verdict.label, bound.typed)
    assert bool(bound.blocked) is not achievable


def test_a_grant_name_is_still_decided_by_the_grants():
    assert decide("via `bash`; needs `package_registries`", "claude-code-cloud")[0].label == "ACHIEVABLE"
    assert decide("via `bash`; needs `aws_account`", "claude-code-cloud")[0].label != "ACHIEVABLE"


def test_a_forbidden_effect_blocks_the_tool_without_a_policy_library():
    verdict, bound = decide("via `bash`; effect `writes_external`", "developer-sandbox")
    assert verdict.label != "ACHIEVABLE"
    assert bound.blocked == {"work": ["policy:writes_external"]}
    assert decide("via `bash`; effect `local`", "developer-sandbox")[0].label == "ACHIEVABLE"


def test_closed_allow_list_local_hosts_and_file_tool_aliases():
    cloud, offline = load_runtime("claude-code-cloud"), load_runtime("offline-workstation")
    # only the allow-listed hosts are open in the cloud session
    assert typed_need("egress:FRED database", cloud)[0] == "unavailable"
    assert typed_need("egress:PyPI", cloud)[0] == "available"
    assert typed_need("egress:npm registry", cloud)[0] == "available"
    assert typed_need("egress:apt", cloud)[0] == "available"
    assert typed_need("egress:Maven Central", cloud)[0] == "unavailable"
    assert typed_need("egress:GitHub", cloud)[0] == "available"
    # the machine itself is not egress, even with no network
    assert typed_need("egress:localhost dev server", offline)[0] == "available"
    # a program the manifest says nothing about is unknown, which does not block
    assert typed_need("program:php", offline)[0] == "unknown"
    # another product's name for the file editor
    assert typed_need("tool:StrReplace", offline)[0] == "available"
    assert typed_need("tool:joyride_request_human_input", offline)[0] == "unavailable"


@pytest.mark.parametrize("runtime", RUNTIMES)
def test_the_typed_prompt_adds_rule_15_and_carries_no_link(runtime):
    rt = load_runtime(runtime)
    plain, _ = prompts.ce_runtime_messages("prose", rt, version="p2g+")
    typed, _ = prompts.ce_runtime_messages("prose", rt, version="p2g+t")
    skill, _ = prompts.ce_skill_messages("prose", rt, version="p2g+t")
    request, _ = prompts.request_messages("Skill `a`.", "do it", rt, version="p2g+t")
    assert "15. Name what each Tool depends on" not in plain
    for text in (typed, skill):
        assert "15. Name what each Tool depends on" in text and "needs `kind:name`" in text
    assert "7. This rule replaces what rule 4 says about 'needs'" in request
    assert prompts.request_messages("Skill `a`.", "do it", rt)[0] in \
        (prompts.REQUEST_SYSTEM + prompts.runtime_note(rt, universal=True),)
    # the runtime's own description may name hosts (the provider guard scrubs
    # them); the text this version adds must not
    for text in (prompts.CE_TYPED_NEEDS_RULE, prompts.CE_TYPED_NEEDS_DOC):
        assert not find_urls(text)
