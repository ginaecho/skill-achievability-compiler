"""The Copilot CLI hook command of the "With skillc" lane: skillc's own hook, plus a log line.

    python hook_wrapper.py <event> <log.jsonl>      (stdin: the hook event as JSON)

Runs `skillc.monitor_copilot.handle` in this process, prints exactly what it prints, and appends
one line per event to the log (event, tool, the command, the decision and its reason, latency),
which the demo streams to the page. Whatever reaches the agent is scrubbed of web addresses
first. A crash prints nothing and exits 0, as the skillc hook does.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def main(argv: list[str]) -> int:
    event_name, log = argv[0], Path(argv[1])
    raw = sys.stdin.read()
    started = time.perf_counter()
    buf, code, error = io.StringIO(), 0, ""
    try:
        event = json.loads(raw) if raw.strip() else {}
    except ValueError:
        event = {}
    try:
        from skillc.frontend.urlguard import scrub
        from skillc.monitor_copilot import handle
        with contextlib.redirect_stdout(buf):
            code = handle(event_name, event)
        text = scrub(buf.getvalue())[0]
    except Exception as e:  # noqa: BLE001 - never deny every tool by crashing
        text, code, error = "", 0, f"{type(e).__name__}: {e}"[:300]
    ms = round((time.perf_counter() - started) * 1000, 1)
    args = event.get("toolArgs", event.get("tool_input", {}))
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {"raw": args}
    decision, reason = "allow", ""
    try:
        payload = json.loads(text) if text.strip().startswith("{") else {}
    except ValueError:
        payload = {}
    if payload.get("permissionDecision") == "deny":
        decision, reason = "deny", payload.get("permissionDecisionReason", "")
    elif payload.get("decision") == "block":
        decision, reason = "block", payload.get("reason", "")
    elif payload.get("additionalContext"):
        decision, reason = "context", payload["additionalContext"]
    elif code == 2 and text.strip():
        decision, reason = "context", text.strip()
    row = {"at": time.time(), "event": event_name,
           "tool": event.get("toolName") or event.get("tool_name") or "",
           "command": (args or {}).get("command", "") if isinstance(args, dict) else "",
           "decision": decision, "reason": reason[:2000], "ms": ms, "error": error}
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    if text:
        sys.stdout.write(text)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
