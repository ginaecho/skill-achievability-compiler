"""scripts/unified_gate_experiment.py and the Claude Code agent transport, without a model.

The CLI is a stub script on PATH, the sandbox server is never started, and nothing here
starts a container."""
import json
import os
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import unified_gate_experiment as exp  # noqa: E402
from skillc.frontend import providers  # noqa: E402

TOOL = "mcp__skillc_sandbox__execute_python"

STUB = r'''#!/usr/bin/env python3
import json, os, sys, time
args = sys.argv[1:]
user = sys.stdin.read()
system = open(args[args.index("--system-prompt-file") + 1]).read()
config = json.load(open(args[args.index("--mcp-config") + 1]))
mode = os.environ.get("STUB_MODE", "ok")
json.dump({"args": args, "user": user, "system": system, "config": config,
           "env": {k: os.environ.get(k) for k in ("GH_TOKEN", "GITHUB_TOKEN")},
           "cwd_entries": os.listdir(".")}, open(os.environ["STUB_SEEN"], "w"))
model = "another-model" if mode == "wrong-model" else args[args.index("--model") + 1]
tools = [args[args.index("--allowedTools") + 1]] + (["Bash"] if mode == "extra-tool" else [])
print(json.dumps({"type": "system", "subtype": "init", "tools": tools}), flush=True)
if mode == "hang":
    time.sleep(60)
print(json.dumps({"type": "result", "is_error": False, "num_turns": 2,
                  "result": "done, see [url-1]",
                  "usage": {"input_tokens": 3, "output_tokens": 5},
                  "modelUsage": {model: {"inputTokens": 3, "outputTokens": 5,
                                         "cacheReadInputTokens": 7,
                                         "cacheCreationInputTokens": 11}}}))
'''


@pytest.fixture
def stub_cli(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("the stub CLI is a POSIX script")
    folder = tmp_path / "bin"
    folder.mkdir()
    exe = folder / "claude"
    exe.write_text(STUB, encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    seen = tmp_path / "seen.json"
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("STUB_SEEN", str(seen))
    monkeypatch.setenv("GH_TOKEN", "not-a-real-token")
    monkeypatch.setenv("GITHUB_TOKEN", "not-a-real-token")
    return seen


def session(tmp_path, **kwargs):
    return providers.claude_code_agent_session(
        "Use the tool.", "Fetch https://example.com/a.txt please.", "model-x",
        kwargs.pop("timeout", 30), directory=tmp_path / "session",
        server={"command": "python", "args": ["server.py", "config.json"]}, **kwargs)


def test_agent_session_scrubs_the_prompt_and_isolates_the_session(stub_cli, tmp_path):
    reply, receipt = session(tmp_path)
    seen = json.loads(stub_cli.read_text())
    assert "example.com" not in seen["user"] and "[url-1]" in seen["user"]
    assert reply == "done, see https://example.com/a.txt"        # placeholders restored
    args = seen["args"]
    assert args[args.index("--tools") + 1] == "" and args[args.index("--setting-sources") + 1] == ""
    assert "--no-session-persistence" in args and "--strict-mcp-config" in args
    assert seen["cwd_entries"] == []                              # an empty folder
    assert seen["env"] == {"GH_TOKEN": None, "GITHUB_TOKEN": None}
    server = seen["config"]["mcpServers"]["skillc_sandbox"]
    assert server["env"]["GH_TOKEN"] == "" and server["env"]["ANTHROPIC_API_KEY"] == ""
    table = json.loads(Path(server["env"]["SKILLC_REPLACEMENTS_FILE"]).read_text())
    assert table == {"[url-1]": "https://example.com/a.txt"}
    assert receipt["status"] == "completed" and receipt["served_models"] == ["model-x"]
    assert receipt["offered_tools"] == [TOOL] and receipt["num_turns"] == 2
    assert receipt["model_usage"]["model-x"]["cacheReadInputTokens"] == 7


@pytest.mark.parametrize("mode, message", [("wrong-model", "served by"),
                                           ("extra-tool", "offered tools")])
def test_agent_session_refuses_another_model_or_another_tool(stub_cli, tmp_path, monkeypatch,
                                                             mode, message):
    monkeypatch.setenv("STUB_MODE", mode)
    with pytest.raises(RuntimeError, match=message):
        session(tmp_path)
    assert json.loads((tmp_path / "session" / "receipt.json").read_text())["status"] != "completed"


def test_agent_session_deadline_raises_with_the_partial_receipt(stub_cli, tmp_path, monkeypatch):
    monkeypatch.setenv("STUB_MODE", "hang")
    with pytest.raises(providers.CopilotSessionTimeout) as caught:
        session(tmp_path, timeout=2)
    assert caught.value.receipt["status"] == "timeout"
    assert caught.value.receipt["offered_tools"] == [TOOL]


def test_agent_session_needs_the_model_call_opt_in(stub_cli, tmp_path, monkeypatch):
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS")
    with pytest.raises(providers.ModelCallsDisabled):
        session(tmp_path)
    assert not stub_cli.exists()


# --- the runner ----------------------------------------------------------------------------

def test_the_tasks_are_the_twenty_of_the_paper():
    source = (ROOT / "paper/figures/eval/make_skillc_value_figures.py").read_text("utf-8")
    scope = {}
    exec(source[source.index("TASKS = {"):source.index("QUARANTINED")], scope)  # a dict literal
    paper = [(c, i, name, unreachable) for (c, i), (name, unreachable, _) in scope["TASKS"].items()]
    assert list(exp.TASKS) == paper
    assert sum(t[3] for t in exp.TASKS) == 6 and len(exp.TASKS) == 20


@pytest.mark.parametrize("collection, case_id", [(t[0], t[1]) for t in exp.TASKS],
                         ids=[t[2] for t in exp.TASKS])
def test_every_task_loads_from_its_frozen_files(collection, case_id):
    task = exp.load_task(collection, case_id, None)
    case = task["case"]
    assert exp.digest(exp.skill_text(case)) == case["skill_source"]["sha256"]
    assert task["nl"].startswith("Original public skill text:\n")
    assert task["nl"].endswith("Concrete task request:\n" + case["task_request"])
    assert task["runtime"]["name"].endswith("-container")


def test_the_remote_file_is_checked_by_its_frozen_hash():
    inputs = exp.load_task("reviewed-gh-fetch", "trailofbits__skills__gh-cli", None)["original"]
    wrong = exp.verify_remote_blob_by_hash(inputs, b"#!/bin/sh\n", None)
    assert wrong["passed"] is False and wrong["expected_sha256"] == exp.nt.HELD_OUT_SHA256


def test_sealed_material_is_made_once_and_stays_out_of_the_repository(tmp_path):
    first = exp.prepare_sealed(tmp_path / "sealed")
    assert exp.prepare_sealed(tmp_path / "sealed") == first
    secret = (tmp_path / "sealed" / "shopify-signature-secret.txt").read_text()
    assert len(secret) == 64 and int(secret, 16) >= 0
    case = exp.load_task("reviewed-shopify-port",
                         "davila7__claude-code-templates__shopify-development",
                         tmp_path / "sealed")
    assert len(case["options"]["sealed"]["vectors"]) == 48


def stage(root: Path, name: str, **fields) -> None:
    (root / name).mkdir(parents=True)
    usage = {"disjoint_tokens": {"input": 1, "cache_read": 2, "cache_write": 3, "output": 4}}
    exp.save(root / name / "result.json", {"seconds": 1.0, "calls": 1, "usage": usage, **fields})


def test_summary_scores_a_missing_verdict_as_a_block(tmp_path):
    exp.save(tmp_path / "manifest.json", {"model": "m", "repeats": 1})
    achieved = "verified_goal_achieved"
    failed = "verified_goal_not_achieved_with_runtime_evidence"
    for n, (collection, case_id, _, unreachable) in enumerate(exp.TASKS):
        root = tmp_path / "trials" / exp.slug(collection, case_id) / "r1"
        # unreachable: 5 blocked and 1 allowed; reachable: 1 with no valid pack, 13 allowed
        verdict = ("IMPOSSIBLE" if n < 5 else "ACHIEVABLE") if unreachable else (
            "INVALID" if n == 6 else "ACHIEVABLE")
        stage(root, "compaction", verdict=verdict)
        stage(root, "execution", outcome=failed if unreachable else achieved, tool_calls=2)
    s = exp.summarize(tmp_path)
    assert s["trials"] == 20 and s["planned_trials"] == 20
    assert s["confusion"] == {"blocks_on_unreachable": 5, "allows_on_unreachable": 1,
                              "blocks_on_reachable": 1, "allows_on_reachable": 13}
    assert s["no_valid_pack"] == 1
    assert s["rates_percent"]["recall"][0] == 83.3
    assert s["executions"]["reachable"] == {"achieved": 14, "failed": 0, "no_outcome": 0}
    assert s["tokens"]["execution_avoided_by_correct_blocks"] == 50
    assert s["tokens"]["execution_lost_to_wrong_blocks"] == 10


def test_run_refuses_without_the_opt_in(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS")
    monkeypatch.setattr(sys, "argv", ["x", "run", "--sealed", str(tmp_path / "s"),
                                      "--out", str(tmp_path / "o")])
    with pytest.raises(SystemExit):
        exp.main()
    assert "SKILLC_ALLOW_MODEL_CALLS=1" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_sealed_folder_must_be_outside_the_repository(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["x", "prepare", "--sealed", str(ROOT / "runs" / "sealed")])
    with pytest.raises(SystemExit):
        exp.main()
    assert "outside the repository" in capsys.readouterr().err
