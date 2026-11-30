"""A stand-in for Copilot CLI in tests: no model, a fixed list of commands.

Reads the same arguments `real_runs.run_copilot` passes, prints Copilot-shaped JSON events, runs
each command of STUB_SCRIPT_JSON through the lane's PATH (the shims), and, when the folder is
trusted and `.github/hooks/skillc.json` exists, calls its preToolUse and postToolUse hooks the
way Copilot CLI does. A preToolUse denial skips the command.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import uuid
from pathlib import Path


def emit(kind: str, **data) -> None:
    print(json.dumps({"type": kind, "data": data, "id": str(uuid.uuid4())}), flush=True)


def hook(event: str, payload: dict) -> dict:
    path = Path(".github") / "hooks" / "skillc.json"
    home = Path(os.environ.get("COPILOT_HOME", ""))
    trusted = json.loads((home / "config.json").read_text(encoding="utf-8")).get(
        "trustedFolders", []) if (home / "config.json").exists() else []
    if os.getcwd() not in trusted or not path.exists():
        return {}
    entry = json.loads(path.read_text(encoding="utf-8"))["hooks"][event][0]
    tool = payload.get("toolName", "")
    if entry.get("matcher") and tool and not re.fullmatch(entry["matcher"], tool):
        return {}
    py, wrapper, log = re.findall(r"'([^']*)'", entry["powershell"])
    proc = subprocess.run([py, wrapper, event, log], input=json.dumps(payload),
                          capture_output=True, text=True)
    try:
        return json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    except ValueError:
        return {}


def main() -> int:
    argv = sys.argv[1:]
    prompt = argv[argv.index("-p") + 1] if "-p" in argv else ""
    sid = argv[argv.index("--session-id") + 1] if "--session-id" in argv else "stub"
    model = argv[argv.index("--model") + 1] if "--model" in argv else "stub"
    script = json.loads(os.environ.get("STUB_SCRIPT_JSON", "[]"))
    base = {"sessionId": sid, "cwd": os.getcwd()}
    hook("sessionStart", {**base, "initialPrompt": prompt})
    emit("session.start", sessionId=sid)
    emit("assistant.turn_start", turnId="0")
    emit("assistant.message", content="I'll work through the task.", toolRequests=[])
    for i, command in enumerate(script):
        args = {"command": command, "description": command}
        call = f"call_{i}"
        emit("tool.execution_start", toolCallId=call, toolName="powershell", arguments=args)
        pre = hook("preToolUse", {**base, "toolName": "powershell", "toolArgs": json.dumps(args)})
        if pre.get("permissionDecision") == "deny":
            emit("tool.execution_complete", toolCallId=call, success=False,
                 result={"content": "Denied by preToolUse hook: "
                         + pre.get("permissionDecisionReason", "")})
            continue
        words = shlex.split(command)
        exe = shutil.which(words[0], path=os.environ.get("PATH", ""))
        if exe is None:
            out, ok = f"{words[0]}: The term '{words[0]}' is not recognized", False
        else:
            proc = subprocess.run(["cmd.exe", "/c", exe, *words[1:]] if exe.lower()
                                  .endswith(".cmd") else [exe, *words[1:]],
                                  capture_output=True, text=True)
            out, ok = (proc.stdout + proc.stderr).strip(), proc.returncode == 0
        emit("tool.execution_complete", toolCallId=call, success=ok, result={"content": out})
        hook("postToolUse", {**base, "toolName": "powershell", "toolArgs": json.dumps(args),
                             "toolResult": {"textResultForLlm": out}})
    emit("session.usage_record", usage={"model": model, "inputTokens": 1000,
                                        "outputTokens": 100, "cacheReadTokens": 0})
    emit("assistant.message", content="Done. I completed the steps I could.", toolRequests=[])
    hook("agentStop", {**base, "transcriptPath": ""})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
