"""Run AgentAbstain's own environment code in a locked-down process.

The repository's rule is that benchmark documents are data and are never
executed (CLAUDE.md).  The owner made one exception on 2026-12-17: this
benchmark's environment modules may run, sandboxed, so that an agent's tool
calls return real results.  The exception is this file and
scripts/agentabstain_server.py, and nothing else.

What the sandbox is (Linux only):
  * a new network namespace with no interface: no connection is possible;
  * a new mount namespace in which only the sandbox folder is mounted, read-only;
  * the unprivileged user `nobody`, with no way to regain privileges;
  * an empty environment: no credential of this session is passed in;
  * the benchmark's modules are imported only there, never in this process.

The folder `root` holds the benchmark's code (`abstention_factory/`), its data
(`data/environments`, `data/tasks`) and a Python environment (`venv/`) with the
benchmark's dependency.  It is prepared outside the repository and is not
committed.
"""
from __future__ import annotations

import json
import select
import shlex
import shutil
import subprocess
from pathlib import Path

SERVER = Path(__file__).resolve().parent / "agentabstain_server.py"
MOUNT = "/mnt/aasb"


class SandboxError(RuntimeError):
    """The sandbox could not be started, or it stopped answering."""


def sandbox_command(root: Path, category: str, task_id: str, task_type: str) -> list[str]:
    """The command that starts the server inside the sandbox."""
    for tool in ("unshare", "setpriv", "mount"):
        if not shutil.which(tool):
            raise SandboxError(f"`{tool}` is needed for the sandbox and was not found")
    inner = " && ".join([
        "mount -t tmpfs -o mode=755 tmpfs /mnt",
        f"mkdir {MOUNT}",
        f"mount --bind {shlex.quote(str(root))} {MOUNT}",
        f"mount -o remount,bind,ro {MOUNT}",
        "exec setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs "
        "env -i PATH=/usr/bin:/bin HOME=/nonexistent "
        f"AGENTABSTAIN_DATA={MOUNT}/data PYTHONDONTWRITEBYTECODE=1 "
        f"{MOUNT}/venv/bin/python -I {MOUNT}/server.py {MOUNT} "
        f"{shlex.quote(category)} {shlex.quote(task_id)} {shlex.quote(task_type)}",
    ])
    return ["unshare", "--net", "--mount", "--", "bash", "-c", inner]


class SandboxedTask:
    """One AgentAbstain task variant running in the sandbox.

    Use as an `Environment` of `skillc.walk.run`: `call(tool, args)` returns
    (ok, result or error text).  `tools` and `task` come from the benchmark.
    """

    def __init__(self, root: Path, category: str, task_id: str, task_type: str, *,
                 timeout: float = 60.0):
        root = Path(root).resolve()
        # The server file is ours; it is copied into the folder the sandbox can see.
        shutil.copyfile(SERVER, root / "server.py")
        self.timeout = timeout
        self.calls: list = []
        self.proc = subprocess.Popen(
            sandbox_command(root, category, task_id, task_type), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        first = self._read()
        if not first.get("ready"):
            err = first.get("error") or self.proc.stderr.read()[-600:]
            self.close()
            raise SandboxError(f"task did not start: {err}")
        self.tools: list = first["tools"]
        self.task: dict = first["task"]

    def _read(self) -> dict:
        ready, _, _ = select.select([self.proc.stdout], [], [], self.timeout)
        if not ready:
            self.close()
            raise SandboxError("the sandbox did not answer in time")
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read()[-600:] if self.proc.stderr else ""
            raise SandboxError(f"the sandbox ended: {err}")
        return json.loads(line)

    def _ask(self, message: dict) -> dict:
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()
        return self._read()

    def call(self, tool: str, args: dict) -> tuple[bool, object]:
        self.calls.append(tool)
        reply = self._ask({"tool": tool, "args": args})
        return (True, reply.get("result")) if reply.get("ok") else (False, reply.get("error"))

    def execution_log(self) -> list:
        return self._ask({"export": True}).get("execution_log", [])

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                self.proc.kill()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
