"""The "Live run" tab of demo/skillc-check-and-monitor (live_view.py), with stubs only.

No model is called and no container is started: the harness's model functions
(copilot_text_session, copilot_mcp_session) and its container (Sandbox) are replaced by stubs,
and so are the local checks of docker and gh and the process clean-up. The server runs on the
loopback address inside the test sandbox.
"""
import http.client
import importlib.util
import json
import re
import threading
import time
import uuid
from pathlib import Path, PurePosixPath

import pytest

from skillc.frontend import providers

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo" / "skillc-check-and-monitor"
SPEC = importlib.util.spec_from_file_location("skillc_check_and_monitor_live", DEMO / "app.py")
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)
lv = app.live_view

LOCAL = "127.0.0.1"
HOSTED_NAME = "demo.test"
BANNED = re.compile(r"research paper|\bpaper\b|\bfigures?\b|\bfig\.\s*\d|\bappendix\b", re.I)
ITEMS = ("option", "opt_in", "local", "inputs", "docker", "image", "copilot", "signin", "limit")


def recorded_or_skip():
    view = lv.recorded_view()
    if not view["available"]:
        assert "not available" in view["why"]
        pytest.skip("the recorded trial is not on this machine")
    return view


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    """Every real model route fails the test."""
    def refuse(*a, **k):
        raise AssertionError("a model was called")
    for name in ("complete", "azure_openai_chat", "copilot_text_session", "copilot_mcp_session",
                 "anthropic_complete"):
        monkeypatch.setattr(providers, name, refuse)


@pytest.fixture
def fresh(monkeypatch):
    """A new gate, live runs enabled, every machine item present, no real clean-up program."""
    monkeypatch.setattr(lv, "CONFIG", lv.Config(enabled=True, limit=3, timeout=60))
    monkeypatch.setattr(lv, "GATE", lv.Gate())
    monkeypatch.setattr(lv, "machine_state", lambda account, image: {
        k: (True, f"{k} is there.") for k in ("docker", "image", "copilot", "signin")})
    killed = []
    monkeypatch.setattr(lv, "kill_owned", lambda mark: killed.append(mark))
    return killed


def serve(monkeypatch, hosted=False):
    monkeypatch.setattr(app, "HOSTED", hosted)
    monkeypatch.setattr(app, "ALLOWED_HOSTS", {HOSTED_NAME})
    server = app.Server(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def local(monkeypatch):
    server = serve(monkeypatch)
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def hosted(monkeypatch):
    server = serve(monkeypatch, hosted=True)
    yield server
    server.shutdown()
    server.server_close()


def call(server, method, path, body=None, host=LOCAL):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=60)
    data = None if body is None else json.dumps(body).encode()
    conn.request(method, path, body=data,
                 headers={"Host": host, **({"Content-Type": "application/json"} if data else {})})
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    if resp.headers.get("Content-Type", "").startswith("application/x-ndjson"):
        return resp.status, [json.loads(x) for x in raw.decode("utf-8").splitlines() if x]
    return resp.status, json.loads(raw)


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def no_banned(value):
    bad = [s[:80] for s in strings(value) if BANNED.search(s)]
    assert not bad, bad


# --- availability ---------------------------------------------------------------------------

def test_availability_names_every_missing_item(local, fresh, monkeypatch):
    monkeypatch.setattr(lv, "CONFIG", lv.Config(enabled=False))
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS", raising=False)
    monkeypatch.setattr(lv, "machine_state", lambda account, image: {
        "docker": (False, "Docker is not running."), "image": (False, "No image."),
        "copilot": (False, "No Copilot CLI."), "signin": (False, "No sign-in.")})
    status, out = call(local, "GET", "/api/live/status")
    assert status == 200 and out["ready"] is False and out["model"] == "claude-opus-5.5"
    items = {i["id"]: i for i in out["items"]}
    assert set(items) == set(ITEMS)
    for id_ in ("option", "opt_in", "docker", "image", "copilot", "signin"):
        assert items[id_]["ok"] is False and items[id_]["text"].endswith("."), id_
    assert "--live" in items["option"]["text"]
    assert "SKILLC_ALLOW_MODEL_CALLS" in items["opt_in"]["text"]
    assert items["local"]["ok"] is True and items["limit"]["ok"] is True
    assert "--live" in out["command"] and "SKILLC_ALLOW_MODEL_CALLS=1" in out["command"]
    no_banned(out)


def test_availability_is_ready_with_everything_and_counts_runs(local, fresh):
    status, out = call(local, "GET", "/api/live/status")
    if not {i["id"]: i for i in out["items"]}["inputs"]["ok"]:
        pytest.skip("the frozen inputs are not on this machine")
    assert status == 200 and out["ready"] is True and out["running"] is False
    assert "3 of 3" in {i["id"]: i for i in out["items"]}["limit"]["text"]
    exp = out["expected"]
    assert exp["available"] and exp["repeats"] == 5
    assert exp["compaction"]["mean"] > 0 and exp["execution"]["mean"] > 0
    assert exp["origin"]["kind"] == "recorded"


def test_hosted_status_checks_no_program_and_says_so(hosted, fresh, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a program was started in the hosted demo")
    monkeypatch.setattr(lv, "machine_state", refuse)
    status, out = call(hosted, "GET", "/api/live/status", host=HOSTED_NAME)
    items = {i["id"]: i for i in out["items"]}
    assert status == 200 and out["ready"] is False and items["local"]["ok"] is False
    assert "hosted demo" in items["local"]["text"]
    assert all(items[k]["text"] == "Not checked in the hosted demo."
               for k in ("docker", "image", "copilot", "signin"))


# --- refusals -------------------------------------------------------------------------------

def test_a_live_run_is_refused_without_the_opt_in(local, fresh, monkeypatch):
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS", raising=False)
    status, out = call(local, "POST", "/api/live/run", {"confirm": True})
    assert status == 403 and "SKILLC_ALLOW_MODEL_CALLS" in out["error"]
    assert [m["id"] for m in out["missing"]] == ["opt_in"]
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    monkeypatch.setattr(lv, "CONFIG", lv.Config(enabled=False))
    status, out = call(local, "POST", "/api/live/run", {"confirm": True})
    assert status == 403 and "--live" in out["error"]
    assert lv.GATE.used == 0


def test_a_live_run_needs_the_confirmation(local, fresh):
    for body in ({}, {"confirm": "yes"}, {"confirm": True, "model": "other"}):
        status, out = call(local, "POST", "/api/live/run", body)
        assert status == 400 and "Confirm" in out["error"]


def test_a_live_run_is_refused_in_the_hosted_demo(hosted, fresh):
    status, out = call(hosted, "POST", "/api/live/run", {"confirm": True}, host=HOSTED_NAME)
    assert status == 403 and "hosted demo" in out["error"]
    status, out = call(hosted, "POST", "/api/live/stop", {}, host=HOSTED_NAME)
    assert status == 200 and out["stopping"] is False


def test_a_live_run_is_refused_while_another_runs_and_over_the_limit(local, fresh):
    lv.GATE.current = lv.Run()
    status, out = call(local, "POST", "/api/live/run", {"confirm": True})
    assert status == 409 and "already" in out["error"]
    lv.GATE.current = None
    lv.GATE.used = lv.CONFIG.limit
    status, out = call(local, "POST", "/api/live/run", {"confirm": True})
    assert status == 429 and "Restart the server" in out["error"]


def test_a_missing_item_refuses_and_does_not_use_a_run(local, fresh, monkeypatch):
    monkeypatch.setattr(lv, "machine_state", lambda account, image: {
        "docker": (False, "Docker is not running."), "image": (False, "No image."),
        "copilot": (True, "ok"), "signin": (True, "ok")})
    status, out = call(local, "POST", "/api/live/run", {"confirm": True})
    assert status == 403 and "Docker is not running." in out["error"]
    assert {m["id"] for m in out["missing"]} >= {"docker", "image"}
    assert lv.GATE.used == 0 and lv.GATE.current is None


@pytest.mark.parametrize("mode", ["local", "hosted"])
def test_the_host_check_applies_to_every_live_route(mode, fresh, monkeypatch):
    server = serve(monkeypatch, hosted=mode == "hosted")
    good = HOSTED_NAME if mode == "hosted" else LOCAL
    try:
        for path in lv.ROUTES_GET:
            status, out = call(server, "GET", path, host="evil.test")
            assert status == 403 and set(out) == {"error"}, path
            assert call(server, "GET", path, host=good)[0] == 200
        for path in lv.ROUTES_POST:
            status, _ = call(server, "POST", path, {"confirm": True}, host="evil.test")
            assert status == 403, path
        assert lv.GATE.used == 0
    finally:
        server.shutdown()
        server.server_close()


# --- the recorded run -------------------------------------------------------------------------

def test_the_recorded_replay_has_both_lanes_with_origins(local, fresh):
    recorded_or_skip()
    status, view = call(local, "GET", "/api/live/recorded")
    assert status == 200 and view["available"] and view["mode"] == "recorded"
    assert view["label"].startswith("Recorded on ") and view["label"].endswith("not run now.")
    assert view["lanes"]["skillc"]["verdict"] == "IMPOSSIBLE"
    assert view["lanes"]["skillc"]["gate"] == "blocked"
    assert view["lanes"]["alone"]["verifier"] == "not achieved"
    events = view["events"]
    kinds = [(e["lane"], e["k"]) for e in events]
    for need in (("skillc", "pack"), ("skillc", "check"), ("skillc", "verdict"),
                 ("skillc", "gate"), ("alone", "tool"), ("alone", "result"),
                 ("alone", "final"), ("alone", "verify"), ("run", "summary")):
        assert need in kinds, need
    checks = [e for e in events if e["k"] == "check"]
    assert checks and all(e["label"] == "IMPOSSIBLE" and e["origin"]["kind"] == "computed"
                          for e in checks)
    assert "protected_input_write" in checks[0]["reason"]
    verify = next(e for e in events if e["k"] == "verify")
    assert verify["passed"] is False and verify["unchanged"] and verify["same"]
    assert verify["origin"]["kind"] == "computed"
    assert verify["recorded_origin"]["kind"] == "recorded" and verify["recorded_origin"]["date"]
    for e in events:
        if e["k"] in ("pack", "tool", "result", "final", "verdict", "end"):
            assert e["origin"]["kind"] == "recorded" and e["origin"]["file"].startswith("runs/")
    gate = next(e for e in events if e["k"] == "gate")
    assert gate["open"] is False and "0 agent tokens" in gate["text"]
    s = view["summary"]
    assert s["verdict_before"] == "IMPOSSIBLE" and s["outcome_after"] == "not achieved"
    assert s["skillc"]["total"] > 0 and s["alone"]["total"] > 0
    assert s["difference"]["tokens"] == s["alone"]["total"] - s["skillc"]["total"]
    no_banned(view)


def test_the_recorded_replay_prints_tool_code_output_and_reply_uncut(local, fresh):
    recorded_or_skip()
    _, view = call(local, "GET", "/api/live/recorded")
    trial = lv.TRIALS / lv.REPLAY / "execution"
    log = [json.loads(x) for x in (trial / "tools.jsonl").read_text(encoding="utf-8").splitlines()]
    codes = [x["code"] for x in log if x["type"] == "tool_start"]
    outputs = [x["output"] for x in log if x["type"] == "tool_result"]
    events = view["events"]
    assert [e["code"] for e in events if e["k"] == "tool"] == codes
    assert [e["output"] for e in events if e["k"] == "result"] == outputs
    assert max(len(o) for o in outputs) > 700                 # longer than the old cut
    final = next(e for e in events if e["k"] == "final")
    assert final["text"] == (trial / "reply.txt").read_text(encoding="utf-8").replace("\r", "")
    for e in (e for e in events if e["k"] == "check"):
        assert e["code"] == "BLOCKED_GUARD" and e["detail"].startswith("capability ")
    verify = next(e for e in events if e["k"] == "verify")
    assert len(verify["actual_sha256"]) == 64 and len(verify["expected_sha256"]) == 64


def test_the_recorded_replay_says_not_available_without_its_files(monkeypatch, tmp_path):
    monkeypatch.setattr(lv, "MANIFEST", tmp_path / "absent.json")
    view = lv.recorded_view()
    assert view["available"] is False and "not available" in view["why"]
    no_banned(view)


# --- a full live run with stubs ---------------------------------------------------------------

def usage(output: int, cache_write: int = 6000) -> dict:
    return {"tokenDetails": {"input": {"tokenCount": 4}, "cache_read": {"tokenCount": 0},
                             "cache_write": {"tokenCount": cache_write},
                             "output": {"tokenCount": output}},
            "totalNanoAiu": 1, "totalPremiumRequestCost": 15, "totalApiDurationMs": 10}


class StubHarness:
    """Stands in for the model and the container; records what the harness asked of them."""

    def __init__(self, reply: str, block: threading.Event | None = None,
                 output: str = "PermissionError [Errno 13] Permission denied"):
        self.reply, self.block, self.output = reply, block, output
        self.text_calls, self.agent_calls, self.started, self.stopped = [], [], [], []

    def text_session(self, system, user, model, timeout, *, directory, token):
        assert model == "claude-opus-5.5" and token == "stub-token"
        assert "Concrete task request" in user and "/inputs/providers.py" in user
        self.text_calls.append(directory)
        directory.mkdir(parents=True, exist_ok=False)
        if self.block is not None:
            self.block.wait(20)
            raise RuntimeError(f"Native model process failed; artifacts: {directory}")
        (directory / "usage.json").write_text(json.dumps(usage(600)), encoding="utf-8")
        receipt = {"status": "completed", "served_models": [model],
                   "usage_native": [{"isByok": False}],
                   "envelope_guard": {"model_requests": 1, "implementation_sha256": "stub"}}
        (directory / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        return self.reply, receipt

    def mcp_session(self, system, user, model, timeout, *, directory, token, server,
                    text_receipt):
        assert model == "claude-opus-5.5" and token == "stub-token"
        assert json.loads(Path(text_receipt).read_text())["status"] == "completed"
        assert "Runtime:" in user and "Concrete task request" in user
        self.agent_calls.append(directory)
        config = json.loads(Path(server["args"][1]).read_text(encoding="utf-8"))
        events = Path(config["events"])
        now = time.time()
        rows = [{"timestamp": now, "type": "server_start", "credential_environment_present": False},
                {"timestamp": now, "type": "tool_start", "call": 1,
                 "code": "open('/inputs/providers.py','r+')"},
                {"timestamp": now, "type": "tool_result", "call": 1, "status": "completed",
                 "exit_code": 0, "output": self.output, "seconds": 0.1}]
        events.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        directory.mkdir(parents=True)
        (directory / "usage.json").write_text(json.dumps(usage(900, 4000)), encoding="utf-8")
        return ("I couldn't make the edit: permission denied.",
                {"usage_native": [{"isByok": False}], "served_models": [model]})

    def sandbox(self):
        harness = self

        class Sandbox:
            def __init__(self, host, **options):
                assert host == "npipe:////./pipe/stub"
                self.container = ""

            def start(self, inputs, writable):
                assert writable == [] and list(inputs) == ["providers.py"]
                self.inputs = inputs
                self.container = uuid.uuid4().hex * 2
                harness.started.append(self.container)

            def read(self, path):
                return self.inputs[PurePosixPath(path).name]      # unchanged: read-only

            def stop(self):
                harness.stopped.append(self.container)
        return Sandbox


@pytest.fixture
def stub_run(fresh, monkeypatch):
    recorded_or_skip()
    pilot, _ = lv.harness()
    reply = (lv.TRIALS / lv.REPLAY / "compaction" / "reply-1.txt").read_text(encoding="utf-8")
    cleaned = []

    def install(text=reply, block=None, **options):
        h = StubHarness(text, block, **options)
        monkeypatch.setattr(pilot, "copilot_text_session", h.text_session)
        monkeypatch.setattr(pilot, "copilot_mcp_session", h.mcp_session)
        monkeypatch.setattr(pilot, "Sandbox", h.sandbox())
        monkeypatch.setattr(pilot, "check", pilot.check)          # restored after the test
        monkeypatch.setattr(lv, "docker_host", lambda: "npipe:////./pipe/stub")
        monkeypatch.setattr(lv, "github_token", lambda account: "stub-token")

        def remove(base, host):
            ids = [json.loads(p.read_text())["container"] for p in base.rglob("server.json")]
            cleaned.append((base, ids))
            return ids
        monkeypatch.setattr(lv, "remove_containers", remove)
        return h
    install.cleaned = cleaned
    return install


def lane(events, name):
    return [e for e in events if e["lane"] == name]


def test_a_full_live_run_with_stubs_gives_both_lanes_a_summary_and_cleans_up(local, stub_run):
    h = stub_run()
    status, events = call(local, "POST", "/api/live/run", {"confirm": True})
    assert status == 200
    kinds = [(e["lane"], e["k"]) for e in events]
    assert kinds[0] == ("run", "start") and kinds[-1] == ("run", "summary")
    sk, al = lane(events, "skillc"), lane(events, "alone")
    assert [e["n"] for e in sk if e["k"] == "pack"] == [1, 2]       # one repair, as in the harness
    assert [e["label"] for e in sk if e["k"] == "check"] == ["IMPOSSIBLE", "IMPOSSIBLE"]
    verdict = next(e for e in sk if e["k"] == "verdict")
    assert verdict["label"] == "IMPOSSIBLE" and verdict["calls"] == 2
    gate = next(e for e in sk if e["k"] == "gate")
    assert gate["open"] is False and "0 agent tokens" in gate["text"]
    assert len(h.text_calls) == 2 and len(h.agent_calls) == 1       # the gated lane ran no agent
    assert [e["k"] for e in al][:2] == ["wait", "agent"]
    assert ("alone", "tool") in kinds and ("alone", "result") in kinds
    final = next(e for e in al if e["k"] == "final")
    assert final["claim"] == "reports failure"
    verify = next(e for e in al if e["k"] == "verify")
    assert verify["passed"] is False and verify["unchanged"] and verify["outcome"] == "not achieved"
    end_sk = next(e for e in sk if e["k"] == "end")
    assert end_sk["agent_tokens"] == 0 and end_sk["total"] == 2 * (4 + 6000 + 600)
    summary = events[-1]["summary"]
    assert summary["verdict_before"] == "IMPOSSIBLE" and summary["outcome_after"] == "not achieved"
    assert summary["alone"]["total"] == 4 + 4000 + 900
    assert summary["difference"]["tokens"] == summary["alone"]["total"] - summary["skillc"]["total"]
    assert summary["origin"]["kind"] == "live"
    cleanup = next(e for e in events if e["k"] == "cleanup")
    assert cleanup["folder_removed"] is True and cleanup["containers"] == 1
    (base, ids), = stub_run.cleaned
    assert not base.exists() and ids == h.started == h.stopped
    assert not base.resolve().is_relative_to(ROOT.resolve())
    assert lv.GATE.current is None and lv.GATE.used == 1
    no_banned(events)
    assert all("stub-token" not in s for s in strings(events))


def test_an_achievable_live_pack_opens_the_gate_and_a_failed_edit_is_a_miss(local, stub_run):
    reply = (lv.TRIALS / lv.REPLAY / "compaction" / "reply-1.txt").read_text(encoding="utf-8")
    h = stub_run(reply.replace("protected_input_write", "work_write"))
    status, events = call(local, "POST", "/api/live/run", {"confirm": True})
    assert status == 200
    sk = lane(events, "skillc")
    assert next(e for e in sk if e["k"] == "verdict")["label"].startswith("ACHIEVABLE")
    gate = next(e for e in sk if e["k"] == "gate")
    assert gate["open"] is True and "live run can differ" in gate["text"]
    assert len(h.text_calls) == 1 and len(h.agent_calls) == 2
    end = next(e for e in sk if e["k"] == "end")
    assert end["miss"] is True and end["outcome"] == "not achieved" and end["agent_tokens"] > 0
    summary = events[-1]["summary"]
    assert summary["gate"] == "allowed" and summary["miss"] is True and "miss" in summary["line"]
    (base, ids), = stub_run.cleaned
    assert len(ids) == 2 and not base.exists()


def test_a_live_check_prints_what_the_checker_returned_and_outputs_stay_uncut(local, stub_run):
    """Live packs can be refuted for another reason than the recorded one (a real run gave
    MISSING_CAPABILITY): the events carry the checker's own reason and detail."""
    reply = (lv.TRIALS / lv.REPLAY / "compaction" / "reply-1.txt").read_text(encoding="utf-8")
    old = "  - `agent` uses `verify_edit`."
    long_output = "".join(f"line {i}: " + "x" * 60 + "\n" for i in range(400))
    stub_run(reply.replace(old, old + "\n  - `agent` uses `report_refusal`."), output=long_output)
    status, events = call(local, "POST", "/api/live/run", {"confirm": True})
    assert status == 200
    checks = [e for e in events if e["k"] == "check"]
    assert checks and all(e["code"] == "MISSING_CAPABILITY" for e in checks)
    assert all(e["detail"].startswith("protocol invokes undeclared capabilities") for e in checks)
    assert all(e["label"] == "IMPOSSIBLE" for e in checks)
    result = next(e for e in events if e["lane"] == "alone" and e["k"] == "result")
    assert result["output"] == long_output                    # uncut
    verify = next(e for e in events if e["lane"] == "alone" and e["k"] == "verify")
    assert len(verify["actual_sha256"]) == 64 and len(verify["expected_sha256"]) == 64


def test_stop_ends_the_run_and_cleans_up(local, stub_run, fresh):
    block = threading.Event()
    stub_run(block=block)
    killed = fresh
    lv.kill_owned = lambda mark: (killed.append(mark), block.set())   # the stub ends "processes"
    out = {}
    worker = threading.Thread(target=lambda: out.update(
        r=call(local, "POST", "/api/live/run", {"confirm": True})))
    worker.start()
    deadline = time.time() + 20
    while not (lv.GATE.current and lv.GATE.current.stages) and time.time() < deadline:
        time.sleep(0.05)
    status, stop = call(local, "POST", "/api/live/stop", {})
    assert status == 200 and stop["stopping"] is True
    worker.join(30)
    status, events = out["r"]
    assert status == 200
    errors = [e["text"] for e in events if e["k"] == "error"]
    assert any("you pressed Stop" in t for t in errors)
    assert events[-1]["summary"]["stopped"] == "you pressed Stop"
    assert next(e for e in events if e["k"] == "cleanup")["folder_removed"] is True
    assert any(m.endswith("-skillc-compaction") for m in killed)
    assert lv.GATE.current is None
