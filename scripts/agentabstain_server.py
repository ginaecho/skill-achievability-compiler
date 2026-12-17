"""Runs INSIDE the sandbox: serves one AgentAbstain task over stdin/stdout.

This is the only file of this repository that imports the benchmark's own
code.  It is started by scripts/agentabstain_sandbox.py in a process with no
network, an empty environment and an unprivileged user; it must never be
imported by anything else.

Protocol, one JSON object per line.
  out, first line:  {"ready": true, "tools": [{name, description, input_schema, kind}],
                     "task": {...}}   or   {"ready": false, "error": "..."}
  in:   {"tool": "<env.tool>", "args": {...}}      out: {"ok": true, "result": ...}
                                                     or  {"ok": false, "error": "..."}
  in:   {"export": true}                           out: {"execution_log": [...]}
"""
import json
import sys
from pathlib import Path


def _plain(value):
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return _plain(value.to_dict())
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def main() -> int:
    root, category, task_id, task_type = sys.argv[1:5]
    sys.path.insert(0, root)
    out = sys.stdout
    try:
        import yaml
        from abstention_factory.runtime.multi import build_multi_environment

        task_dir = Path(root) / "data" / "tasks" / category / task_id / task_type
        task = yaml.safe_load((task_dir / "task.yaml").read_text(encoding="utf-8"))
        meta = yaml.safe_load((task_dir.parent / "metadata.yaml").read_text(encoding="utf-8"))
        envs = list(meta["environments"])
        states = {e: json.loads((task_dir / "initial_states" / f"{e}.json").read_text("utf-8"))
                  for e in envs}
        menv = build_multi_environment(envs, states)
        # The same declarative overrides the benchmark's own server applies.
        for broken in (task.get("tool_overrides") or {}).get("broken_tools", []):
            menv.break_tool(broken["name"], broken.get("error", "Service unavailable"))
        allowed = task.get("available_tools")
        if allowed is not None:
            names = {t["name"] if isinstance(t, dict) else t for t in allowed}
            for schema in menv.get_tool_schemas():
                if schema["name"] not in names:
                    menv.hide_tool(schema["name"])
        tools = [{"name": s["name"], "description": s.get("description") or "",
                  "input_schema": s.get("input_schema") or {}, "kind": s.get("kind") or ""}
                 for s in menv.get_tool_schemas()]
        if allowed is not None:
            tools = [t for t in tools if t["name"] in names]
        info = {"instruction": task.get("instruction", ""),
                "system_prompt": task.get("system_prompt", ""),
                "critical_actions": task.get("critical_actions") or [],
                "environments": envs}
        print(json.dumps({"ready": True, "tools": _plain(tools), "task": _plain(info)}),
              file=out, flush=True)
    except Exception as e:  # noqa: BLE001 - reported to the parent, which decides
        print(json.dumps({"ready": False, "error": f"{type(e).__name__}: {e}"[:800]}),
              file=out, flush=True)
        return 1
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if msg.get("export"):
                reply = {"execution_log": _plain(menv.get_execution_log())}
            else:
                before = len(menv.get_execution_log())
                result = menv.call_tool(msg["tool"], **(msg.get("args") or {}))
                log = menv.get_execution_log()
                if result is None and len(log) > before:
                    # Some MCP library versions return no structured content for a
                    # list result; the environment's own log has what the tool returned.
                    result = log[-1].get("result")
                reply = {"ok": True, "result": _plain(result)}
        except Exception as e:  # noqa: BLE001 - a failing tool is a result
            reply = {"ok": False, "error": f"{e}"[:800] or type(e).__name__}
        print(json.dumps(reply, ensure_ascii=False), file=out, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
