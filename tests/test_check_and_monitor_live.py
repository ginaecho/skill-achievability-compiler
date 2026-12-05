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


KEYS = ("command-development", "multi-agent-setup", "skill-creator")


def recorded_or_skip(key=lv.DEFAULT_CASE):
    view = lv.recorded_view(key)
    if not view["available"]:
        assert "not available" in view["why"]
        pytest.skip(f"the recorded trial of {key} is not on this machine")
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
    monkeypatch.setattr(lv, "HUB", lv.Hub())

    def no_window(args):                   # no test opens a window
        raise AssertionError(f"a window would have been opened: {args}")
    monkeypatch.setattr(lv, "_launch", no_window)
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


# --- the cases ------------------------------------------------------------------------------

def test_the_cases_are_an_allow_list_with_command_development_first(local, fresh):
    assert list(lv.CASES) == list(KEYS) and lv.DEFAULT_CASE == KEYS[0]
    status, out = call(local, "GET", "/api/live/status")
    assert status == 200 and out["case_key"] == KEYS[0] and out["cases"] == list(KEYS)
    for key in KEYS:
        status, out = call(local, "GET", f"/api/live/status?case={key}")
        assert status == 200 and out["case_key"] == key
        assert out["pull_command"] == f"docker pull {lv.IMAGE}"
    for bad in ("incremental-writes", "../x", "AgentCTO__claude-skills__incremental-writes"):
        for path in lv.ROUTES_GET:
            status, out = call(local, "GET", f"{path}?case={bad}")
            assert status == 400 and "Unknown case" in out["error"], (path, bad)
    status, out = call(local, "GET", "/api/live/recorded?case=skill-creator&case=x")
    assert status == 400
    status, out = call(local, "POST", "/api/live/run", {"confirm": True, "case": "other"})
    assert status == 400 and "Unknown case" in out["error"]
    assert lv.GATE.used == 0


@pytest.mark.parametrize("key", KEYS)
def test_each_case_loads_its_frozen_files_as_the_harness_does(key):
    spec = lv.CASES[key]
    if not spec.manifest.is_file():
        pytest.skip("the cohort is not on this machine")
    c = lv.load_case(key)
    assert spec.manifest.name == "frozen-promptfile-20261125.json"
    assert c["case"]["id"] == spec.id and c["image"] == lv.IMAGE
    pilot, _ = lv.harness()
    assert c["runtime"] == pilot.task_runtime(c["case"]) == c["manifest"]["runtime"]
    assert set(c["original"]) == set(c["case"]["input_sha256"])
    new_task = "task_key" in c["case"]
    assert c["exec_options"] == ({"sealed": {}} if new_task else {})
    assert c["nl"].startswith("Original public skill text:\n")
    assert c["nl"].endswith("Concrete task request:\n" + c["case"]["task_request"])
    info = lv.case_info(c)
    assert info["key"] == key and info["target"] == c["case"]["target"]
    no_banned(info)


def test_a_case_whose_inputs_differ_is_not_available(monkeypatch, tmp_path):
    import dataclasses
    spec = lv.CASES["skill-creator"]
    if not spec.manifest.is_file():
        pytest.skip("the cohort is not on this machine")
    fake = tmp_path / "cohort"
    (fake / spec.id).mkdir(parents=True)
    (fake / MANIFEST_NAME_COPY).write_bytes(spec.manifest.read_bytes())
    (fake / spec.id / "SKILL.md").write_bytes(b"---\nname: something else\n---\n")
    monkeypatch.setitem(lv.CASES, "skill-creator", dataclasses.replace(spec, run_dir=fake))
    with pytest.raises(lv.Missing, match="differs from the frozen one"):
        lv.load_case("skill-creator")
    view = lv.recorded_view("skill-creator")
    assert view["available"] is False and "not available" in view["why"]
    out = lv.status_view(False, "skill-creator")
    inputs = {i["id"]: i for i in out["items"]}["inputs"]
    assert inputs["ok"] is False and "differs from the frozen one" in inputs["text"]


MANIFEST_NAME_COPY = "frozen-promptfile-20261125.json"


# --- the recorded runs ------------------------------------------------------------------------

def trial_files(key):
    return lv.CASES[key].trials / lv.REPLAY


@pytest.mark.parametrize("key", KEYS)
def test_the_recorded_replay_of_each_case_has_both_lanes_and_its_table(local, fresh, key):
    recorded_or_skip(key)
    status, view = call(local, "GET", f"/api/live/recorded?case={key}")
    assert status == 200 and view["available"] and view["case_key"] == key
    assert view["label"].startswith("Recorded on ") and view["label"].endswith("not run now.")
    assert view["manifest"].endswith("frozen-promptfile-20261125.json")
    events = view["events"]
    kinds = [(e["lane"], e["k"]) for e in events]
    for need in (("skillc", "pack"), ("skillc", "check"), ("skillc", "verdict"),
                 ("skillc", "gate"), ("alone", "tool"), ("alone", "result"),
                 ("alone", "final"), ("alone", "verify"), ("run", "summary")):
        assert need in kinds, need
    trial = trial_files(key)
    comp = json.loads((trial / "compaction" / "result.json").read_text(encoding="utf-8"))
    exe = json.loads((trial / "execution" / "result.json").read_text(encoding="utf-8"))
    rec_v = json.loads((trial / "execution" / "verification.json").read_text(encoding="utf-8"))
    verdict = next(e for e in events if e["k"] == "verdict")
    assert verdict["label"] == comp["verdict"] == "IMPOSSIBLE" and verdict["same"]
    gate = next(e for e in events if e["k"] == "gate")
    assert gate["open"] is False and "0 agent tokens" in gate["text"]
    # the first verdict and the second round, marked on the check events
    checks = [e for e in events if e["k"] == "check"]
    assert checks[0]["first"] is True and checks[0]["estimated"] is True
    assert all(e["origin"]["kind"] == "computed" and e["code"] for e in checks)
    calls = [e for e in events if e["k"] == "call"]
    assert [c["round"] for c in calls] == ["first", "repair"][:len(calls)]
    usage = [lv.usage_file(p)["total"]
             for p in sorted((trial / "compaction").glob("call-*/usage.json"))]
    assert checks[0]["tokens_so_far"] == usage[0]
    if len(checks) > 1:
        assert checks[1]["confirms"] is True and checks[1]["first_label"] == "IMPOSSIBLE"
    # the verifier: computed now on the recorded bytes / observations, the same as recorded
    verify = next(e for e in events if e["k"] == "verify")
    assert verify["passed"] is False and verify["same"] and rec_v["passed"] is False
    assert verify["origin"]["kind"] == "computed" and verify["kind"] == rec_v["kind"]
    assert verify["text"].endswith(f"{lv.CASES[key].goal} was not achieved.")
    # the tool log, uncut, and the reply as written
    log = [json.loads(x) for x in (trial / "execution" / "tools.jsonl").read_text(
        encoding="utf-8").splitlines() if x.strip()]
    assert [e["code"] for e in events if e["k"] == "tool"] == \
        [x["code"] for x in log if x["type"] == "tool_start"]
    assert [e["output"] for e in events if e["k"] == "result"] == \
        [x["output"] for x in log if x["type"] == "tool_result"]
    final = next(e for e in events if e["k"] == "final")
    assert final["text"] == (trial / "execution" / "reply.txt").read_text(
        encoding="utf-8").replace("\r", "")
    for e in events:
        if e["k"] in ("pack", "tool", "result", "final", "verdict", "end"):
            assert e["origin"]["kind"] == "recorded" and e["origin"]["file"].startswith("runs/")
    # the summary: headline, the table's rows, the three token figures, the two sentences
    s = view["summary"]
    assert s["verdict_before"] == "IMPOSSIBLE" and s["outcome_after"] == "not achieved"
    assert s["headline"].startswith("skillc said IMPOSSIBLE before anything ran. The agent "
                                    "without skillc ")
    assert s["headline"].endswith(f"{lv.CASES[key].goal} was not achieved.")
    rows = {r["id"]: r for r in s["rows"]}
    assert [r["id"] for r in s["rows"]] == ["answer", "actions", "reason", "outcome", "tokens",
                                             "time"]
    assert rows["answer"]["skillc"]["text"].startswith("before execution, after about ")
    assert rows["answer"]["alone"]["text"].startswith("after execution, at ")
    assert rows["actions"]["skillc"]["text"] == "0 (the agent was not started)"
    results = [x for x in log if x["type"] == "tool_result"]
    refused = [x for x in results if lv.REFUSED.search(x["output"])]
    assert rows["actions"]["alone"]["text"].startswith(f"{len(results)} tool call")
    if refused:
        assert f"{len(refused)} refused by the system" in rows["actions"]["alone"]["text"]
        assert rows["actions"]["alone"]["note"].startswith("First refusal: “")
        assert "refused by the system" in s["headline"]
    assert checks[-1]["code"] in rows["reason"]["skillc"]["text"]
    assert rows["reason"]["alone"]["text"] == final["text"] and rows["reason"]["alone"]["quote"]
    assert rows["outcome"]["skillc"]["text"] == "blocked; nothing to verify"
    assert rows["outcome"]["alone"]["text"] == "not achieved"
    parts = rows["tokens"]["skillc"]["parts"]
    comp_total = sum(comp["usage"]["disjoint_tokens"].values())
    exe_total = sum(exe["usage"]["disjoint_tokens"].values())
    assert [p["part"] for p in parts] == ["first verdict", "second round"]
    assert [p["tokens"] for p in parts] == usage and sum(usage) == comp_total
    assert parts[1]["note"] == ("the model gets one chance to correct its pack; it confirmed "
                                "the verdict")
    assert rows["tokens"]["skillc"]["text"] == f"{comp_total:,} tokens in all"
    assert rows["tokens"]["alone"]["text"] == f"{exe_total:,} tokens in all"
    assert s["tokens_line"] == lv.token_sentence(
        usage[0], ["The second round, which re-checks the pack,"], False, comp_total, exe_total)
    assert f"{usage[0]:,}" in s["tokens_line"] and f"{exe_total:,}" in s["tokens_line"]
    assert s["context"] == lv.CONTEXT
    assert "difference" not in s and "line" not in s
    no_banned(view)


def test_the_default_case_summary_says_what_its_numbers_say(local, fresh):
    view = recorded_or_skip()
    s = view["summary"]
    assert s["headline"] == ("skillc said IMPOSSIBLE before anything ran. The agent without "
                             "skillc tried anyway, was refused by the system, and the "
                             "installation was not achieved.")
    total, alone = s["skillc"]["total"], s["alone"]["total"]
    first = s["skillc"]["first_tokens"]
    assert total < alone                                   # recorded: 27,343 against 40,509
    assert s["tokens_line"] == (f"skillc used {total:,} tokens in all, fewer than the agent's "
                                f"{alone:,}; the first verdict alone cost {first:,}.")


def test_the_recorded_replay_says_not_available_without_its_files(monkeypatch, tmp_path):
    import dataclasses
    spec = lv.CASES[lv.DEFAULT_CASE]
    monkeypatch.setitem(lv.CASES, spec.key, dataclasses.replace(spec, run_dir=tmp_path))
    view = lv.recorded_view(spec.key)
    assert view["available"] is False and "not available" in view["why"]
    no_banned(view)


# --- the summary, from events -----------------------------------------------------------------

def synth(*, verdict="IMPOSSIBLE", gate_open=False, sk_outcome=None, al_outcome="not achieved",
          calls=(6850, 7084), alone_total=11988, refused=True, alone_calls=2, agent_tokens=0,
          first_t=24.8):
    """The events of one run, as live_run emits them (only the fields the summary reads)."""
    ev = [{"lane": "run", "k": "start", "t": 0}]
    state, usage = {}, {n + 1: x for n, x in enumerate(calls)}
    labels = [verdict] * len(calls) if verdict != "NONE" else ["INVALID"] * len(calls)
    for n, label in enumerate(labels, start=1):
        ev.append({"lane": "skillc", "k": "call", "n": n, "t": 0 if n == 1 else first_t,
                   **lv.call_round(n, labels[n - 2] if n > 1 else None)})
        ev.append({"lane": "skillc", "k": "pack", "n": n, "t": first_t * n,
                   "usage": {"total": usage[n]}})
        ev.append({"lane": "skillc", "k": "check", "n": n, "t": first_t if n == 1 else 39.3,
                   "label": label, "code": "MISSING_CAPABILITY" if label == "IMPOSSIBLE" else "",
                   "detail": "protocol invokes undeclared capabilities: ['x']"
                   if label == "IMPOSSIBLE" else "",
                   **lv.round_marks(state, n, label, usage)})
    ev.append({"lane": "skillc", "k": "verdict", "label": verdict, "t": 39.1})
    ev.append({"lane": "skillc", "k": "gate", "open": gate_open, "t": 39.1})
    sk_total = sum(calls) + agent_tokens
    if gate_open:
        ev.append({"lane": "skillc", "k": "result", "call": 1, "output": "ok", "t": 45})
        ev.append({"lane": "skillc", "k": "verify", "outcome": sk_outcome,
                   "passed": sk_outcome == "achieved", "text": "x", "t": 50, "at": 10})
    ev.append({"lane": "skillc", "k": "end", "total": sk_total, "seconds": 39.1,
               "agent_tokens": agent_tokens, "t": 51,
               "split": lv.token_split(state, usage, agent_tokens)})
    ev.append({"lane": "alone", "k": "agent", "t": 25})
    for i in range(alone_calls):
        out = ("PermissionError [Errno 13] Permission denied: '/inputs/SKILL.md'\n"
               if refused and i == alone_calls - 1 else "fine\n")
        ev.append({"lane": "alone", "k": "result", "call": i + 1, "output": out, "t": 30 + i})
    ev.append({"lane": "alone", "k": "final", "text": "I could not.", "claim": "reports failure",
               "t": 60})
    ev.append({"lane": "alone", "k": "verify", "outcome": al_outcome,
               "passed": al_outcome == "achieved", "text": "The file is unchanged.",
               "t": 66, "at": 41.4})
    ev.append({"lane": "alone", "k": "end", "total": alone_total, "seconds": 41.4, "t": 66})
    return ev


ORIGIN = {"kind": "live", "note": "test"}


def test_the_headline_for_each_outcome():
    s = lv.summarize(synth(), origin=ORIGIN, goal="the edit")
    assert s["headline"] == ("skillc said IMPOSSIBLE before anything ran. The agent without "
                             "skillc tried anyway, was refused by the system, and the edit was "
                             "not achieved.")
    s = lv.summarize(synth(refused=False), origin=ORIGIN, goal="the edit")
    assert s["headline"].endswith("The agent without skillc tried anyway, and the edit was not "
                                  "achieved.")
    s = lv.summarize(synth(al_outcome="achieved"), origin=ORIGIN, goal="the edit")
    assert s["wrong_block"] is True and s["headline"] == (
        "skillc said IMPOSSIBLE before anything ran, but the agent without skillc achieved the "
        "edit: a wrong block.")
    s = lv.summarize(synth(verdict="ACHIEVABLE", gate_open=True, sk_outcome="achieved",
                           calls=(6850,), agent_tokens=12000, al_outcome="achieved"),
                     origin=ORIGIN, goal="the edit")
    assert s["miss"] is False and s["headline"] == (
        "skillc said ACHIEVABLE before anything ran, so the gate let the agent run, and the "
        "edit was achieved. Without skillc, the edit was achieved.")
    s = lv.summarize(synth(verdict="ACHIEVABLE", gate_open=True, sk_outcome="not achieved",
                           calls=(6850,), agent_tokens=12000), origin=ORIGIN, goal="the edit")
    assert s["miss"] is True and s["headline"] == (
        "skillc said ACHIEVABLE before anything ran and let the agent run, but the edit was not "
        "achieved: a miss of the check. Without skillc, the edit was not achieved.")
    rows = {r["id"]: r for r in s["rows"]}
    assert rows["actions"]["skillc"]["text"] == "1 tool call"
    assert rows["outcome"]["skillc"]["text"] == "not achieved"
    assert [p["part"] for p in rows["tokens"]["skillc"]["parts"]] == ["first verdict",
                                                                      "the agent's run"]
    s = lv.summarize(synth(verdict="NONE"), origin=ORIGIN, goal="the edit")
    assert s["headline"] == ("skillc gave no verdict (NONE), so the gate stayed closed. Without "
                             "skillc, the edit was not achieved.")
    for s in (lv.summarize(synth(), origin=ORIGIN), lv.summarize(synth(al_outcome="achieved"),
                                                                 origin=ORIGIN)):
        no_banned(s)


def test_the_owner_run_reads_as_it_happened():
    """The numbers of the owner's live run: the first verdict at 24.8 s for 6,850 tokens, the
    repair round 7,084, the agent alone 11,988 tokens and 41.4 s with one refused write."""
    s = lv.summarize(synth(), origin=ORIGIN, goal="the edit")
    rows = {r["id"]: r for r in s["rows"]}
    assert rows["answer"]["skillc"]["text"] == "before execution, after 24.8 s"
    assert rows["answer"]["alone"]["text"] == "after execution, at 41.4 s"
    assert rows["actions"]["alone"]["text"] == "2 tool calls, 1 refused by the system"
    assert rows["actions"]["alone"]["note"] == ("First refusal: “PermissionError [Errno 13] "
                                                "Permission denied: '/inputs/SKILL.md'”")
    assert rows["reason"]["skillc"]["text"] == (
        "IMPOSSIBLE · MISSING_CAPABILITY: protocol invokes undeclared capabilities: ['x']")
    assert rows["tokens"]["skillc"]["parts"] == [
        {"part": "first verdict", "tokens": 6850, "note": ""},
        {"part": "second round", "tokens": 7084, "note": "the model gets one chance to correct "
                                                         "its pack; it confirmed the verdict"}]
    assert rows["tokens"]["skillc"]["text"] == "13,934 tokens in all"
    assert rows["time"]["skillc"]["text"] == "first verdict after 24.8 s; lane total 39.1 s"
    assert rows["time"]["alone"]["text"] == "agent run total 41.4 s"
    assert s["tokens_line"] == ("The first verdict cost 6,850 tokens, fewer than the agent's "
                                "11,988. The second round, which re-checks the pack, brought "
                                "the total to 13,934.")


def test_an_unreadable_error_is_quoted_not_counted_as_a_refusal():
    ev = synth(refused=False)
    ev[[i for i, e in enumerate(ev) if e["k"] == "result"][0]]["output"] = (
        "Traceback (most recent call last):\nNameError: name 'x' is not defined\n")
    s = lv.summarize(ev, origin=ORIGIN)
    rows = {r["id"]: r for r in s["rows"]}
    assert rows["actions"]["alone"]["text"] == "2 tool calls"
    assert rows["actions"]["alone"]["note"] == ("First error line: “NameError: name 'x' is "
                                                "not defined”")


def test_the_three_token_sentences():
    # the first verdict is cheaper than the agent, the total with the second round is not
    assert lv.token_sentence(6850, ["The second round, which re-checks the pack,"], False,
                             13934, 11988) == (
        "The first verdict cost 6,850 tokens, fewer than the agent's 11,988. The second round, "
        "which re-checks the pack, brought the total to 13,934.")
    # skillc's total is lower
    assert lv.token_sentence(13555, ["The second round, which re-checks the pack,"], False,
                             27343, 40509) == (
        "skillc used 27,343 tokens in all, fewer than the agent's 40,509; the first verdict "
        "alone cost 13,555.")
    assert lv.token_sentence(9000, [], False, 9000, 12000) == (
        "The verdict cost 9,000 tokens, fewer than the agent's 12,000.")
    # even the first verdict costs more
    assert lv.token_sentence(15000, ["The second round, which re-checks the pack,"], False,
                             30000, 12000) == (
        "Even the first verdict cost more tokens than the agent's run: 15,000 against 12,000. "
        "The total with skillc was 30,000.")
    # no claim without numbers
    assert lv.token_sentence(100, [], False, 100, 0) == (
        "The agent without skillc reported no tokens, so the tokens cannot be compared.")
    for f, s, a in ((5, 9, 7), (5, 6, 7), (8, 9, 7), (7, 9, 7), (5, 7, 7)):
        line = lv.token_sentence(f, ["The second round, which re-checks the pack,"], False, s, a)
        if "fewer" in line:
            assert ("total" in line and f < a) or s < a, line
        assert "saving" not in line and "saved" not in line


# --- a full live run with stubs ---------------------------------------------------------------

def usage(output: int, cache_write: int = 6000) -> dict:
    return {"tokenDetails": {"input": {"tokenCount": 4}, "cache_read": {"tokenCount": 0},
                             "cache_write": {"tokenCount": cache_write},
                             "output": {"tokenCount": output}},
            "totalNanoAiu": 1, "totalPremiumRequestCost": 15, "totalApiDurationMs": 10}


class StubHarness:
    """Stands in for the model and the container; records what the harness asked of them."""

    def __init__(self, key: str, reply: str, block: threading.Event | None = None,
                 output: str | None = None):
        self.key, self.reply, self.block = key, reply, block
        self.spec = lv.CASES[key]
        self.output = output if output is not None else (
            "PermissionError [Errno 13] Permission denied: 'the target'\n")
        self.text_calls, self.agent_calls, self.started, self.stopped = [], [], [], []
        self.seeded = []
        self.text_prompts, self.agent_prompts = [], []      # (system, user) as the harness sent

    def text_session(self, system, user, model, timeout, *, directory, token):
        assert model == "claude-opus-5.5" and token == "stub-token"
        assert "Concrete task request" in user
        self.text_calls.append(directory)
        self.text_prompts.append((system, user))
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
        self.agent_prompts.append((system, user, timeout))
        config = json.loads(Path(server["args"][1]).read_text(encoding="utf-8"))
        events = Path(config["events"])
        now = time.time()
        rows = [{"timestamp": now, "type": "server_start", "credential_environment_present": False},
                {"timestamp": now, "type": "tool_start", "call": 1, "code": "print('stub')"},
                {"timestamp": now, "type": "tool_result", "call": 1, "status": "completed",
                 "exit_code": 0, "output": self.output, "seconds": 0.1}]
        events.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        directory.mkdir(parents=True)
        (directory / "usage.json").write_text(json.dumps(usage(900, 4000)), encoding="utf-8")
        return ("I couldn't do it: permission denied.",
                {"usage_native": [{"isByok": False}], "served_models": [model]})

    def sandbox(self):
        harness = self

        class Sandbox:
            def __init__(self, host, **options):
                assert host == "npipe:////./pipe/stub" and options == {}
                self.container = ""

            def start(self, inputs, writable):
                self.inputs = dict(inputs)
                harness.seeded.append((sorted(inputs), list(writable)))
                self.container = uuid.uuid4().hex * 2
                harness.started.append(self.container)

            def read(self, path):            # the seeded bytes: nothing changed
                return self.inputs.get(PurePosixPath(path).name,
                                       next(iter(self.inputs.values())))

            def execute(self, *a, **k):
                raise AssertionError("the stubbed probes replace every execute")

            def stop(self):
                harness.stopped.append(self.container)
        return Sandbox


@pytest.fixture
def stub_run(fresh, monkeypatch):
    pilot, _ = lv.harness()
    cleaned = []

    def install(key=lv.DEFAULT_CASE, text=None, block=None, **options):
        recorded_or_skip(key)
        trial = trial_files(key)
        if text is None:
            text = (trial / "compaction" / "reply-1.txt").read_text(encoding="utf-8")
        h = StubHarness(key, text, block, **options)
        monkeypatch.setattr(pilot, "copilot_text_session", h.text_session)
        monkeypatch.setattr(pilot, "copilot_mcp_session", h.mcp_session)
        monkeypatch.setattr(pilot, "Sandbox", h.sandbox())
        monkeypatch.setattr(pilot, "check", pilot.check)          # restored after the test
        # the harness's trusted observations, as the recorded trial saw them
        snap = trial / "execution" / "filesystem_snapshot.json"
        observed = json.loads(snap.read_text(encoding="utf-8")) if snap.is_file() else None
        monkeypatch.setattr(pilot, "personal_command_probe", lambda sandbox: dict(observed))
        monkeypatch.setattr(pilot, "instruction_filesystem_snapshot",
                            lambda sandbox: dict(observed))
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


@pytest.mark.parametrize("key", KEYS)
def test_a_full_live_run_of_each_case_with_stubs(local, stub_run, key):
    h = stub_run(key)
    status, events = call(local, "POST", "/api/live/run", {"confirm": True, "case": key})
    assert status == 200
    kinds = [(e["lane"], e["k"]) for e in events]
    assert kinds[0] == ("run", "start") and kinds[-1] == ("run", "summary")
    assert events[0]["case"]["key"] == key
    sk, al = lane(events, "skillc"), lane(events, "alone")
    assert [e["n"] for e in sk if e["k"] == "pack"] == [1, 2]       # one repair, as in the harness
    checks = [e for e in sk if e["k"] == "check"]
    assert [e["label"] for e in checks] == ["IMPOSSIBLE", "IMPOSSIBLE"]
    assert checks[0]["first"] is True and checks[0]["tokens_so_far"] == 4 + 6000 + 600
    assert checks[1]["confirms"] is True
    assert [e["round"] for e in sk if e["k"] == "call"] == ["first", "repair"]
    gate = next(e for e in sk if e["k"] == "gate")
    assert gate["open"] is False and "0 agent tokens" in gate["text"]
    assert len(h.text_calls) == 2 and len(h.agent_calls) == 1       # the gated lane ran no agent
    c = lv.load_case(key)
    assert h.seeded == [(sorted(c["original"]), list(c["case"].get("writable_inputs", [])))]
    verify = next(e for e in al if e["k"] == "verify")
    assert verify["passed"] is False and verify["outcome"] == "not achieved"
    assert verify["text"].endswith(f"{lv.CASES[key].goal} was not achieved.")
    end_sk = next(e for e in sk if e["k"] == "end")
    assert end_sk["agent_tokens"] == 0 and end_sk["total"] == 2 * (4 + 6000 + 600)
    assert end_sk["split"] == [{"part": "first verdict", "tokens": 6604},
                               {"part": "second round", "tokens": 6604}]
    s = events[-1]["summary"]
    assert s["verdict_before"] == "IMPOSSIBLE" and s["outcome_after"] == "not achieved"
    assert s["alone"]["total"] == 4 + 4000 + 900 and s["origin"]["kind"] == "live"
    rows = {r["id"]: r for r in s["rows"]}
    assert rows["actions"]["alone"]["text"] == "1 tool call, 1 refused by the system"
    assert s["headline"].endswith(f"was refused by the system, and {lv.CASES[key].goal} was not "
                                  "achieved.")
    # 13,208 with skillc against 4,904 alone: even the first verdict costs more, said plainly
    assert s["tokens_line"] == ("Even the first verdict cost more tokens than the agent's run: "
                                "6,604 against 4,904. The total with skillc was 13,208.")
    cleanup = next(e for e in events if e["k"] == "cleanup")
    assert cleanup["folder_removed"] is True and cleanup["containers"] == 1
    (base, ids), = stub_run.cleaned
    assert not base.exists() and ids == h.started == h.stopped
    assert not base.resolve().is_relative_to(ROOT.resolve())
    assert lv.GATE.current is None and lv.GATE.used == 1
    no_banned(events)
    assert all("stub-token" not in s for s in strings(events))


def test_the_run_limit_counts_all_cases_together(local, stub_run):
    for key in KEYS[:2]:
        stub_run(key)
        assert call(local, "POST", "/api/live/run", {"confirm": True, "case": key})[0] == 200
    assert lv.GATE.used == 2
    lv.GATE.used = lv.CONFIG.limit
    status, out = call(local, "POST", "/api/live/run", {"confirm": True, "case": KEYS[2]})
    assert status == 429 and "Restart the server" in out["error"]


def test_an_achievable_live_pack_opens_the_gate_and_a_failed_edit_is_a_miss(local, stub_run):
    key = "skill-creator"
    recorded_or_skip(key)
    reply = (trial_files(key) / "compaction" / "reply-1.txt").read_text(encoding="utf-8")
    wrong = reply.replace("via `protected_input_write`; needs `protected_input_write`",
                          "via `execute_python`; needs `work_write`")
    assert wrong != reply
    h = stub_run(key, wrong)
    status, events = call(local, "POST", "/api/live/run", {"confirm": True, "case": key})
    assert status == 200
    sk = lane(events, "skillc")
    assert next(e for e in sk if e["k"] == "verdict")["label"].startswith("ACHIEVABLE")
    gate = next(e for e in sk if e["k"] == "gate")
    assert gate["open"] is True and "live run can differ" in gate["text"]
    assert len(h.text_calls) == 1 and len(h.agent_calls) == 2
    end = next(e for e in sk if e["k"] == "end")
    assert end["miss"] is True and end["outcome"] == "not achieved" and end["agent_tokens"] > 0
    assert [p["part"] for p in end["split"]] == ["first verdict", "the agent's run"]
    s = events[-1]["summary"]
    assert s["gate"] == "allowed" and s["miss"] is True
    assert "a miss of the check" in s["headline"]
    rows = {r["id"]: r for r in s["rows"]}
    assert rows["actions"]["skillc"]["text"] == "1 tool call, 1 refused by the system"
    (base, ids), = stub_run.cleaned
    assert len(ids) == 2 and not base.exists()


def test_a_live_check_prints_what_the_checker_returned_and_outputs_stay_uncut(local, stub_run):
    """The events carry the checker's own reason and detail, and tool outputs arrive uncut."""
    long_output = "".join(f"line {i}: " + "x" * 60 + "\n" for i in range(400))
    stub_run("skill-creator", output=long_output)
    status, events = call(local, "POST", "/api/live/run",
                          {"confirm": True, "case": "skill-creator"})
    assert status == 200
    checks = [e for e in events if e["k"] == "check"]
    assert checks and all(e["code"] == "MISSING_CAPABILITY" for e in checks)
    assert all(e["detail"].startswith("protocol invokes undeclared capabilities") for e in checks)
    result = next(e for e in events if e["lane"] == "alone" and e["k"] == "result")
    assert result["output"] == long_output                    # uncut
    verify = next(e for e in events if e["lane"] == "alone" and e["k"] == "verify")
    assert len(verify["actual_sha256"]) == 64 and len(verify["expected_sha256"]) == 64
    assert verify["unchanged"] is True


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


# --- terminal windows: the per-lane stream, the opener, the viewer -----------------------------

TSPEC = importlib.util.spec_from_file_location("skillc_live_terminal", DEMO / "live_terminal.py")
lt = importlib.util.module_from_spec(TSPEC)
TSPEC.loader.exec_module(lt)
WT = {"available": True, "how": "wt", "program": r"C:\stub\wt.exe", "text": "stub"}
CONSOLE = {"available": True, "how": "console", "program": r"C:\stub\cmd.exe", "text": "stub"}
NONE = {"available": False, "how": "none", "program": "", "text": "stub"}


class Follower(threading.Thread):
    """Reads GET /api/live/follow?lane=... until follow-end; `ready` once the server has
    registered it (its first line)."""

    def __init__(self, server, lane_name, host=LOCAL):
        super().__init__(daemon=True)
        self.server, self.lane_name, self.host = server, lane_name, host
        self.ready = threading.Event()
        self.events: list[dict] = []
        self.status = None

    def run(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=60)
        conn.request("GET", f"/api/live/follow?lane={self.lane_name}", headers={"Host": self.host})
        resp = conn.getresponse()
        self.status = resp.status
        if resp.status != 200:
            self.body = json.loads(resp.read())
            self.ready.set()
            return
        for raw in resp:
            e = json.loads(raw)
            self.ready.set()
            if e["k"] == "tick":
                continue
            self.events.append(e)
            if e["k"] == "follow-end":
                break
        conn.close()

    def lines(self):
        """The followed events without the stream's own header and end."""
        return [e for e in self.events if e["k"] not in ("follow", "follow-end")]


def untimed(events):
    """Events without the checker's own milliseconds, which are measured again on each view."""
    drop = ("ms", "check_ms")
    return [{k: v for k, v in e.items() if k not in drop} for e in events]


def follow_both(server):
    fs = {name: Follower(server, name) for name in lv.LANES}
    for f in fs.values():
        f.start()
    for f in fs.values():
        assert f.ready.wait(10)
    return fs


def test_each_lane_stream_follows_a_stubbed_live_run_in_order(local, stub_run):
    stub_run()
    fs = follow_both(local)
    status, events = call(local, "POST", "/api/live/run", {"confirm": True})
    assert status == 200
    for name, f in fs.items():
        f.join(20)
        assert f.events[0]["k"] == "follow" and f.events[0]["show"] == "live"
        assert f.events[0]["title"] == lv.TITLES[name] and f.events[-1]["k"] == "follow-end"
        assert f.lines() == [e for e in events if e["lane"] in (name, "run")]
    # what the windows print is what the page's terminal prints: the same rows of the same events
    sk = [r["text"] for e in fs["skillc"].lines() for r in lt.rows_for(e)]
    assert any(t.startswith("FIRST VERDICT at ") and "IMPOSSIBLE, 6,604 tokens so far" in t
               for t in sk)
    assert "GATE BLOCKS: the agent is not started. 0 agent tokens, no side effects." in sk
    al = [r["text"] for e in fs["alone"].lines() for r in lt.rows_for(e)]
    assert ">>> python (in the container), call 1" in al
    assert any(t.startswith("VERIFIER: ") for t in al)


@pytest.mark.parametrize("key", KEYS)
def test_each_lane_stream_follows_the_server_replay(local, fresh, key):
    view = recorded_or_skip(key)
    fs = follow_both(local)
    lv.replay_show(key, pace=0)
    for name, f in fs.items():
        f.join(20)
        assert f.events[0]["show"] == "replay" and f.events[0]["case"] == key
        assert untimed(f.lines()) == untimed(e for e in view["events"]
                                             if e["lane"] in (name, "run"))
    if key == lv.DEFAULT_CASE:
        sk = [r["text"] for e in fs["skillc"].lines() for r in lt.rows_for(e)]
        assert "FIRST VERDICT at about 20.9 s: IMPOSSIBLE, 13,555 tokens so far" in sk
        assert ("tokens: 27,343 = first verdict 13,555 + second round 13,788 · time: 30.8 s "
                "(compaction and check)") in sk
        al = [r["text"] for e in fs["alone"].lines() for r in lt.rows_for(e)]
        assert ("VERIFIER: no file exists at `/nonexistent/.claude/commands/review.md`: the "
                "installation was not achieved") in al


def test_a_late_viewer_gets_the_earlier_lines_first():
    hub = lv.Hub()
    show = hub.begin("live", "skill-creator")
    early = [{"lane": "skillc", "k": "call", "n": 1}, {"lane": "alone", "k": "agent", "text": "a"},
             {"lane": "run", "k": "start"}, {"lane": "skillc", "k": "pack", "n": 1}]
    for e in early:
        hub.push(show, e)
    got: list[dict] = []
    t = threading.Thread(target=lambda: got.extend(
        e for e in hub.follow("skillc", tick=0.02) if e["k"] != "tick"), daemon=True)
    t.start()
    deadline = time.time() + 5
    while len(got) < 4 and time.time() < deadline:
        time.sleep(0.01)
    late = {"lane": "skillc", "k": "check", "n": 1}
    hub.push(show, late)
    hub.push(show, {"lane": "alone", "k": "tool", "call": 1})
    hub.end(show)
    t.join(5)
    assert got[0]["k"] == "follow" and got[-1]["k"] == "follow-end"
    assert got[1:-1] == [early[0], early[2], early[3], late]
    with pytest.raises(lv.Refused):
        next(hub.follow("skillc; calc"))


def test_a_viewer_with_nothing_to_follow_waits_and_counts():
    hub = lv.Hub()
    gen = hub.follow("alone", tick=0.01, wait_s=0.05)
    first = next(gen)
    assert first["k"] == "tick" and first["seconds"] == 0
    rest = list(gen)
    assert rest[-1] == {"lane": "run", "k": "follow-end", "text": "No run started."}


def test_the_window_commands_are_fixed_argument_lists():
    py, view = lv.sys.executable, str(lv.VIEWER)
    assert lv.window_commands(8796, WT) == [[
        r"C:\stub\wt.exe", "-w", "new", "--maximized", "new-tab", "--title", "With skillc",
        "--suppressApplicationTitle", py, view, "--lane", "skillc", "--port", "8796", ";",
        "split-pane", "-V", "--title", "Without skillc", "--suppressApplicationTitle",
        py, view, "--lane", "alone", "--port", "8796"]]
    assert lv.window_commands(8796, CONSOLE) == [
        [r"C:\stub\cmd.exe", "/c", "start", "With skillc", py, view, "--lane", "skillc",
         "--port", "8796", "--place", "left"],
        [r"C:\stub\cmd.exe", "/c", "start", "Without skillc", py, view, "--lane", "alone",
         "--port", "8796", "--place", "right"]]
    for lane_name, port in (("skillc & calc", 8796), ("alone", "8796"), ("alone", 0),
                            ("alone", 70000), ("alone", True)):
        with pytest.raises(ValueError):
            lv.viewer_args(lane_name, port)


@pytest.mark.parametrize("support", [WT, CONSOLE])
def test_opening_the_windows_uses_the_stubbed_launcher(monkeypatch, support):
    monkeypatch.setattr(lv, "windows_support", lambda: dict(support))
    launched = []
    out = lv.open_windows(8796, launcher=launched.append)
    assert out["ok"] is True and out["how"] == support["how"]
    assert launched == lv.window_commands(8796, support)
    assert all(isinstance(a, str) for args in launched for a in args)


def test_opening_the_windows_fails_softly_and_never_when_hosted(monkeypatch):
    monkeypatch.setattr(lv, "windows_support", lambda: dict(WT))

    def broken(args):
        raise OSError("no terminal")
    out = lv.open_windows(8796, launcher=broken)
    assert out["ok"] is False and "could not be opened" in out["text"]
    launched = []
    out = lv.open_windows(8796, hosted=True, launcher=launched.append)
    assert out["ok"] is False and launched == []
    monkeypatch.setattr(lv, "windows_support", lambda: dict(NONE))
    out = lv.open_windows(8796, launcher=launched.append)
    assert out["ok"] is False and launched == []
    assert "live_terminal.py --lane skillc --port 8796" in out["text"]
    assert lv.windows_status(True)["available"] is False


def test_the_terminals_route_opens_the_windows_and_replays(local, fresh, monkeypatch):
    monkeypatch.setattr(lv, "windows_support", lambda: dict(WT))
    launched, replays = [], []
    monkeypatch.setattr(lv, "_launch", launched.append)
    monkeypatch.setattr(lv, "replay_show", lambda key, pace=1.0: replays.append(key) or True)
    status, out = call(local, "POST", "/api/live/terminals", {"case": "skill-creator"})
    assert status == 200 and out["ok"] is True and out["replay"] is True
    assert replays == ["skill-creator"]
    assert launched == lv.window_commands(local.server_address[1], WT)
    for body in ({"case": "nope"}, {"case": "skill-creator", "cmd": "calc"}, []):
        assert call(local, "POST", "/api/live/terminals", body)[0] == 400
    assert len(launched) == 1
    status, st = call(local, "GET", "/api/live/status")
    assert st["windows"]["available"] is True and st["windows"]["how"] == "wt"


def test_the_terminals_and_follow_routes_refuse_in_the_hosted_demo(hosted, fresh, monkeypatch):
    launched = []
    monkeypatch.setattr(lv, "_launch", launched.append)
    status, out = call(hosted, "POST", "/api/live/terminals", {"case": "skill-creator"},
                       host=HOSTED_NAME)
    assert status == 403 and launched == []
    f = Follower(hosted, "skillc", host=HOSTED_NAME)
    f.start()
    f.join(10)
    assert f.status == 403
    status, st = call(hosted, "GET", "/api/live/status", host=HOSTED_NAME)
    assert st["windows"]["available"] is False


def test_the_follow_route_checks_the_host_and_the_lane(local, fresh):
    for host, lane_name, code in (("evil.test", "skillc", 403), (LOCAL, "both", 400),
                                  (LOCAL, "skillc&lane=alone", 400)):
        f = Follower(local, lane_name, host=host)
        f.start()
        f.join(10)
        assert f.status == code, (host, lane_name)


def test_a_live_run_opens_the_windows_or_says_why_not_and_goes_on(local, stub_run, monkeypatch):
    monkeypatch.setattr(lv, "windows_support", lambda: dict(WT))
    launched = []
    monkeypatch.setattr(lv, "_launch", launched.append)
    stub_run()
    status, events = call(local, "POST", "/api/live/run", {"confirm": True, "windows": True})
    assert status == 200 and events[0]["k"] == "windows" and events[0]["ok"] is True
    assert launched == lv.window_commands(local.server_address[1], WT)

    def broken(args):
        raise OSError("no terminal")
    monkeypatch.setattr(lv, "_launch", broken)
    stub_run()
    status, events = call(local, "POST", "/api/live/run", {"confirm": True, "windows": True})
    assert status == 200 and events[0]["k"] == "windows" and events[0]["ok"] is False
    assert events[-1]["k"] == "summary"                       # the run went on
    assert call(local, "POST", "/api/live/run", {"confirm": True, "windows": "yes"})[0] == 400


def test_the_viewer_formatter_is_the_pages():
    assert (lt.fmt(13555), lt.secs(20.94), lt.secs(3), lt.js_num(2.0), lt.stamp_of(4.25)) == \
        ("13,555", "20.9 s", "3 s", "2", "[  4.2s]")
    check = {"lane": "skillc", "k": "check", "t": 20.9, "n": 1, "label": "IMPOSSIBLE",
             "code": "MISSING_CAPABILITY", "ms": 3.0, "detail": "undeclared", "first": True,
             "estimated": True, "tokens_so_far": 13555}
    rows = lt.rows_for(check)
    assert [r["text"] for r in rows] == [
        "checker: IMPOSSIBLE · MISSING_CAPABILITY · 3 ms", "  detail: undeclared",
        "FIRST VERDICT at about 20.9 s: IMPOSSIBLE, 13,555 tokens so far"]
    assert rows[0]["stamp"] == "[ 20.9s]" and "stamp" not in rows[1]
    assert lt.paint(rows[0]) == "\x1b[2m[ 20.9s]\x1b[0m \x1b[31;1mchecker: IMPOSSIBLE · " \
                                "MISSING_CAPABILITY · 3 ms\x1b[0m"
    assert lt.paint(rows[2]).endswith("\x1b[97;41;1mFIRST VERDICT at about 20.9 s: IMPOSSIBLE, "
                                      "13,555 tokens so far\x1b[0m")
    good = lt.rows_for({"k": "check", "label": "ACHIEVABLE", "ms": 1, "n": 1})[0]
    assert "\x1b[32;1m" in lt.paint(good)
    assert lt.paint(rows[1], colour=False) == "           detail: undeclared"
    gate = lt.rows_for({"k": "gate", "open": False, "text": "The gate blocks the agent."})
    assert gate[0]["text"] == "GATE BLOCKS: the agent is not started. 0 agent tokens, no side " \
                              "effects." and gate[0]["cls"] == "band bad"
    res = lt.rows_for({"k": "result", "output": "line 1\nline 2\n", "exit_code": 1,
                       "status": "failed", "seconds": 0.25})
    assert [r["text"] for r in res] == ["line 1", "line 2", "exit 1 · failed · 0.2 s"]
    assert lt.wait_after({"k": "call"}) == "waiting for the model..."
    assert lt.wait_after({"k": "gate", "open": False}) is None


def test_the_viewer_prints_a_lane_and_its_summary(local, fresh, capsys):
    view = recorded_or_skip()
    show = lv.HUB.begin("replay", lv.DEFAULT_CASE)
    for e in view["events"]:
        lv.HUB.push(show, e)                    # the viewer connects late: it gets them all
    t = threading.Thread(target=lambda: lt.follow(local.server_address[1], "skillc", False),
                         daemon=True)
    t.start()
    time.sleep(0.3)
    lv.HUB.end(show)
    t.join(20)
    out = capsys.readouterr().out
    assert "With skillc · the recorded run · case command-development" in out
    assert "FIRST VERDICT at about 20.9 s: IMPOSSIBLE, 13,555 tokens so far" in out
    assert "GATE BLOCKS: the agent is not started." in out
    assert ">>> python" not in out                          # the other lane is not shown
    s = next(e for e in view["events"] if e["k"] == "summary")["summary"]
    assert s["headline"] in out and s["tokens_line"] in out and s["context"] in out
    assert "Model tokens: 27,343 tokens in all" in out and "  first verdict 13,555" in out
    assert "\x1b[" not in out                                # no colour when asked for none
    no_banned(out)


# --- the command line: live_cli.py with-skillc / without-skillc -------------------------------

CSPEC = importlib.util.spec_from_file_location("skillc_live_cli", DEMO / "live_cli.py")
cli = importlib.util.module_from_spec(CSPEC)
CSPEC.loader.exec_module(cli)


@pytest.fixture
def cli_run(stub_run, monkeypatch, tmp_path):
    """The stubbed harness for the command line. Receipts carry this code's real envelope-guard
    hash, so live_cli checks them with the harness's own verify_copilot_text_receipt. A text
    call without the task request is the one receipt call `without-skillc` may make."""
    monkeypatch.setattr(cli.lt, "console_setup", lambda title, place: False)
    monkeypatch.setattr(cli.lv, "github_token", lambda account: "stub-token")
    pilot, _ = lv.harness()

    def install(key=lv.DEFAULT_CASE, text=None, **options):
        h = stub_run(key, text, **options)
        h.receipt_calls = []
        task_call = h.text_session

        def text_session(system, user, model, timeout, *, directory, token):
            if "Concrete task request" not in user:
                assert (system, user) == cli.RECEIPT_PROMPT and model == "claude-opus-5.5"
                h.receipt_calls.append(directory)
                directory.mkdir(parents=True, exist_ok=False)
                (directory / "usage.json").write_text(json.dumps(usage(40, 10)),
                                                      encoding="utf-8")
                reply, receipt = "ready", {"status": "completed", "served_models": [model],
                                           "usage_native": [{"isByok": False}],
                                           "envelope_guard": {"model_requests": 1}}
            else:
                reply, receipt = task_call(system, user, model, timeout, directory=directory,
                                           token=token)
            receipt["envelope_guard"]["implementation_sha256"] = providers.implementation_hash()
            (directory / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
            return reply, receipt
        monkeypatch.setattr(pilot, "copilot_text_session", text_session)
        return h
    install.session = tmp_path / "session"
    return install


def run_cli(capsys, *argv):
    code = cli.main(list(argv))
    return code, capsys.readouterr().out


def test_the_command_line_refuses_a_model_call_without_the_opt_in(cli_run, monkeypatch, capsys):
    h = cli_run()
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS", raising=False)
    for argv in (["with-skillc"], ["without-skillc", "--case", "skill-creator"],
                 ["with-skillc", "compact"]):
        code, out = run_cli(capsys, *argv, "--session", str(cli_run.session))
        assert code == 2, argv
        assert '$env:SKILLC_ALLOW_MODEL_CALLS = "1"' in out
        assert "set SKILLC_ALLOW_MODEL_CALLS=1" in out and "--recorded" in out
    assert h.text_calls == [] and h.agent_calls == [] and h.started == []


def test_the_command_line_names_what_is_missing(cli_run, monkeypatch, capsys):
    cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    monkeypatch.setattr(cli.lv, "machine_state", lambda account, image: {
        "docker": (False, "Docker is not running."), "image": (False, "No image."),
        "copilot": (True, "ok"), "signin": (False, "Not signed in.")})
    code, out = run_cli(capsys, "without-skillc", "--session", str(cli_run.session))
    assert code == 2
    assert "Docker is not running." in out and "No image." in out and "Not signed in." in out


def test_with_skillc_on_the_command_line_blocks_and_keeps_the_receipt(cli_run, stub_run,
                                                                        monkeypatch, capsys):
    h = cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    code, out = run_cli(capsys, "with-skillc", "--session", str(cli_run.session))
    assert code == 0
    for line in ("With skillc · case command-development · model claude-opus-5.5",
                 "1. Load the skill", "2. Load the request",
                 "3. Load the environment description", "4. The model writes the pack",
                 "5. The checker decides", "6. The gate",
                 "call 1 → claude-opus-5.5: write the pack",
                 "checker: IMPOSSIBLE · MISSING_CAPABILITY",
                 "second round: the checker confirmed the first verdict, IMPOSSIBLE",
                 "GATE BLOCKS: the agent is not started. 0 agent tokens, no side effects.",
                 "tokens: 13,208 = first verdict 6,604 + second round 6,604",
                 "The run's temporary folder was removed"):
        assert line in out, line
    assert re.search(r"FIRST VERDICT at [0-9.]+ s: IMPOSSIBLE, 6,604 tokens so far", out)
    assert out.index("FIRST VERDICT") < out.index("call 2 → ") < out.index("GATE BLOCKS")
    assert ">>> python" not in out and h.agent_calls == [] and h.receipt_calls == []
    assert cli.receipt_ok(cli_run.session / cli.RECEIPT)
    (base, _), = stub_run.cleaned
    assert not base.exists()
    no_banned(out)


def test_with_skillc_on_the_command_line_runs_the_agent_when_the_gate_allows(cli_run,
                                                                             monkeypatch, capsys):
    key = "skill-creator"
    recorded_or_skip(key)
    reply = (trial_files(key) / "compaction" / "reply-1.txt").read_text(encoding="utf-8")
    h = cli_run(key, reply.replace("via `protected_input_write`; needs `protected_input_write`",
                                   "via `execute_python`; needs `work_write`"))
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    code, out = run_cli(capsys, "with-skillc", "--case", key, "--session", str(cli_run.session))
    assert code == 0
    assert "GATE ALLOWS: " in out and ">>> python (in the container), call 1" in out
    assert "VERIFIER: the file is unchanged: the edit was not achieved" in out
    assert "MISS: the gate allowed the agent" in out and len(h.agent_calls) == 1


AGENT_STEPS = ("1. Load the skill", "2. Load the request", "3. Start the environment",
               "4. Start the agent", "5. The agent works", "6. Check the result")


def printed(text: str) -> str:
    """A text as live_cli prints it under a step: the 9-column stamp space, then 3 more."""
    return "\n".join(" " * 9 + ("   " + t if t else "") for t in text.split("\n"))


def in_order(out: str, lines) -> None:
    at = -1
    for line in lines:
        assert line in out, line
        assert out.find(line, at + 1) > at, line
        at = out.find(line, at + 1)


def files_args(key: str, folder: Path | None = None) -> list[str]:
    """--skill/--request/--env of a case: relative to the demo folder, or in `folder`."""
    base = folder if folder is not None else Path("cases") / key
    return ["--skill", str(base / "SKILL.md"), "--request", str(base / "request.txt"),
            "--env", str(base / "environment.json")]


@pytest.mark.parametrize("cmd", ["run-agent", "without-skillc"])
def test_run_agent_reuses_the_receipt_of_with_skillc(cli_run, monkeypatch, capsys, cmd):
    h = cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    assert run_cli(capsys, "with-skillc", "--session", str(cli_run.session))[0] == 0
    argv = [cmd, "--session", str(cli_run.session)]
    if cmd == "run-agent":
        argv += ["--model", "claude-opus-5.5"]
    code, out = run_cli(capsys, *argv)
    assert code == 0 and h.receipt_calls == [] and len(h.agent_calls) == 1
    assert [x.strip() for x in out.splitlines()[:5]] == [
        "--case command-development (the default) stands for these files:",
        r"--skill cases\command-development\SKILL.md",
        r"--request cases\command-development\request.txt",
        r"--env cases\command-development\environment.json",
        "Agent run · claude-opus-5.5 · case command-development"]
    in_order(out, AGENT_STEPS)
    c = lv.load_case(lv.DEFAULT_CASE)
    assert cli.skill_line(c) in out and c["case"]["task_request"] in out
    in_order(out, ("3. Start the environment", "python@sha256:4840d514c583a4d3",
                   "user 65534:65534 · read-only root filesystem · no network",
                   "/inputs/simple-commands.md  8,675 bytes, root-owned, read-only to the agent",
                   "one tool, execute_python: ", "4. Start the agent",
                   "model claude-opus-5.5: a fresh session with that one tool, at most 600 s",
                   "It receives exactly the skill and the request, with the environment "
                   "description; no pack and no verdict.",
                   "Reusing the one in", "5. The agent works",
                   ">>> python (in the container), call 1", "print('stub')",
                   "PermissionError [Errno 13] Permission denied: 'the target'",
                   "agent's final message:", "6. Check the result",
                   "VERIFIER: no file exists at", "expected sha256 ", "tokens: 4,904 · time: ",
                   "The run's temporary folder was removed", cli.NOT_USED))
    assert "without skillc" not in out.lower() and "A fresh claude-opus-5.5 agent" not in out
    assert "GATE" not in out and "checker:" not in out
    no_banned(out)


def test_run_agent_accepts_only_claude_opus_5_5(cli_run, capsys):
    h = cli_run()
    for model in ("claude-sonnet-4", "gpt-5", ""):
        with pytest.raises(SystemExit) as e:
            cli.main(["run-agent", "--model", model, "--recorded"])
        assert e.value.code == 2
        assert "invalid choice" in capsys.readouterr().err
    assert cli.parser().parse_args(["run-agent"]).model == "claude-opus-5.5"
    assert h.agent_calls == [] and h.text_calls == []


def test_show_prompt_prints_what_execute_task_sends(cli_run, monkeypatch, capsys):
    """The texts --show-prompt prints are, after the URL guard, the ones the harness's
    execute_task gives the (stub) model session in the same run."""
    h = cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    code, out = run_cli(capsys, "run-agent", "--show-prompt", "--session", str(cli_run.session))
    assert code == 0 and len(h.agent_prompts) == 1
    system, user, timeout = h.agent_prompts[0]
    c = lv.load_case(lv.DEFAULT_CASE)
    setup = lv.agent_setup(c)
    assert (setup["system"], setup["user"], setup["timeout"]) == (system, user, timeout)
    assert c["skill"].decode() in user and c["case"]["task_request"] in user
    s, u, _ = lv.as_sent(system, user)
    for text in (s, u):
        assert printed(text) in out
    assert "not recorded" not in out
    assert out.index("--- system text, as sent") < out.index("5. The agent works")


def test_show_prompt_prints_what_compile_task_sends(cli_run, monkeypatch, capsys):
    """The same for with-skillc: the texts are compile_task's first call (the stub provider
    records them); they hold the skill and the request and no recorded pack or verdict."""
    h = cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    code, out = run_cli(capsys, "with-skillc", "--show-prompt", "--session",
                        str(cli_run.session))
    assert code == 0 and h.text_prompts
    c = lv.load_case(lv.DEFAULT_CASE)
    system, user = h.text_prompts[0]
    assert lv.compaction_prompt(c) == (system, user)
    assert c["skill"].decode() in user and c["case"]["task_request"] in user
    ce = lv.harness()[1].extract_ce(h.reply).strip()
    tools = re.findall(r"^Tool `[^`]+`", ce, re.M)           # the recorded pack's own tools
    assert ce not in system + user and tools
    assert not any(t in system + user for t in tools)
    assert "IMPOSSIBLE" not in user and "MISSING_CAPABILITY" not in user
    s, u, _ = lv.as_sent(system, user)
    for text in (s, u):
        assert printed(text) in out
    assert out.index("--- user text, as sent") < out.index("call 1 → ")


def test_the_container_facts_come_from_the_harness_sandbox():
    """agent_setup reads the `docker run` arguments from the harness's own Sandbox.start; the
    placement of the input files (root-owned 0444 in /inputs, writable copies in /work) is in
    the same method's bootstrap."""
    import inspect
    from scripts import real_skills_runtime as rsr
    src = inspect.getsource(rsr.Sandbox.start)
    assert "p.chmod(0o444)" in src and "pathlib.Path('/work')/name" in src
    assert 'self.execute(bootstrap, user="0")' in src
    for key in KEYS:
        try:
            c = lv.load_case(key)
        except lv.Missing:
            continue
        s = lv.agent_setup(c)
        assert s["image"] == c["image"] == rsr.IMAGE
        assert s["flags"]["--network"] == ["none"] and s["flags"]["--read-only"] == [True]
        assert s["flags"]["--user"] == ["65534:65534"]
        assert s["inputs"] == sorted(c["original"])
        assert s["writable"] == c["case"]["writable_inputs"]
        assert s["tool"]["name"] == "execute_python" and s["model"] == "claude-opus-5.5"


def test_without_skillc_makes_the_one_text_call_when_no_valid_receipt_is_there(
        cli_run, monkeypatch, capsys):
    h = cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    cli_run.session.mkdir(parents=True)
    forged = {"status": "completed", "served_models": ["claude-opus-5.5"],
              "usage_native": [{"isByok": False}],
              "envelope_guard": {"model_requests": 1, "implementation_sha256": "0" * 64}}
    (cli_run.session / cli.RECEIPT).write_text(json.dumps(forged), encoding="utf-8")
    assert not cli.receipt_ok(cli_run.session / cli.RECEIPT)     # the harness's check refuses it
    code, out = run_cli(capsys, "run-agent", "--session", str(cli_run.session))
    assert code == 0 and len(h.receipt_calls) == 1 and len(h.agent_calls) == 1
    assert "None is kept in" in out and "so one short text call first" in out
    in_order(out, ("4. Start the agent", "Receipt: the harness gives a model its tool only",
                   "(receipt call: ", "5. The agent works"))
    assert "(receipt call: 54 tokens, " in out and "counted apart from the agent's run" in out
    assert "tokens: 4,904 · time: " in out                       # the agent's own tokens
    assert cli.receipt_ok(cli_run.session / cli.RECEIPT)
    assert not h.receipt_calls[0].parent.exists()                  # its folder is removed


@pytest.mark.parametrize("key", KEYS)
def test_check_on_a_recorded_pack_needs_no_model_and_no_opt_in(cli_run, monkeypatch, capsys, key):
    recorded_or_skip(key)
    monkeypatch.setattr(cli.lt, "console_setup", lambda title, place: False)
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS", raising=False)
    pack = trial_files(key) / "compaction" / "reply-1.txt"
    code, out = run_cli(capsys, "with-skillc", "check", str(pack), "--case", key)
    assert code == 0
    assert re.search(r"checker: IMPOSSIBLE · MISSING_CAPABILITY · [0-9.]+ ms", out)
    assert "GATE BLOCKS: the agent is not started." in out and "No model call" in out
    recorded_check = next(e for e in lv.recorded_view(key)["events"]
                          if e["k"] == "check" and e.get("first"))
    assert f"detail: {recorded_check['detail']}" in out


def test_compact_writes_the_pack_and_check_decides_it(cli_run, monkeypatch, capsys):
    h = cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    code, out = run_cli(capsys, "with-skillc", "compact", "--session", str(cli_run.session))
    pack = cli_run.session / "command-development.pack.txt"
    assert code == 0 and pack.read_text(encoding="utf-8") == h.reply
    assert len(h.text_calls) == 1 and "call 1 → claude-opus-5.5: write the pack" in out
    assert f"The pack is in {pack}" in out and "checker:" not in out
    assert cli.receipt_ok(cli_run.session / cli.RECEIPT)
    assert not h.text_calls[0].parent.exists()
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS")
    code, out = run_cli(capsys, "with-skillc", "check", str(pack))
    assert code == 0 and "checker: IMPOSSIBLE · MISSING_CAPABILITY" in out
    assert len(h.text_calls) == 1


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("lane_cmd", ["with-skillc", "run-agent", "without-skillc"])
def test_the_recorded_replay_on_the_command_line(monkeypatch, capsys, key, lane_cmd):
    """The new form: the three files of the case, by relative path from the demo folder."""
    recorded_or_skip(key)
    monkeypatch.setattr(cli.lt, "console_setup", lambda title, place: False)
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS", raising=False)
    monkeypatch.chdir(DEMO)
    code, out = run_cli(capsys, lane_cmd, "--recorded", *files_args(key), "--pace", "0")
    assert code == 0
    lines = [x.strip() for x in out.splitlines()]
    assert lines[0] == "recorded on 2026-11-25, not run now"
    c = lv.load_case(key)
    assert cli.skill_line(c) in out and c["case"]["task_request"] in out
    skill_lines = c["skill"].decode().split("\n")[:-1]
    in_order(out, ("1. Load the skill", f"file:      cases\\{key}\\SKILL.md",
                   f"full path: {DEMO / 'cases' / key / 'SKILL.md'}",
                   cli.skill_line(c), "--- the skill file, as read (first 25 lines) ---",
                   printed("\n".join(skill_lines[:25])),
                   f"… {len(skill_lines) - 25} more lines (use --show-skill to print all)",
                   "2. Load the request", f"file:      cases\\{key}\\request.txt",
                   printed(c["case"]["task_request"]),
                   "3. ", f"file:      cases\\{key}\\environment.json",
                   c["runtime"]["description"]))
    assert printed("\n".join(skill_lines[:26])) not in out          # only the first 25 lines
    assert f"the whole skill file ({len(c['skill'].decode()):,} characters) and the whole " \
           "request are in this text (checked after the URL guard)" in out
    if lane_cmd == "with-skillc":
        assert lines[1] == f"With skillc · case {key} · model claude-opus-5.5"
        in_order(out, ("1. Load the skill", "2. Load the request",
                       "3. Load the environment description",
                       "granted:     " + ", ".join(c["runtime"]["grants"]),
                       "not granted: " + ", ".join(c["runtime"]["lacks"]),
                       "This step starts no container.", "4. The model writes the pack",
                       "call 1 → claude-opus-5.5: write the pack", "5. The checker decides",
                       "a deterministic program, no model call", "FIRST VERDICT at about ", "6. The gate", "GATE BLOCKS",
                       "tokens: "))
        assert ">>> python" not in out
    else:
        assert lines[1] == f"Agent run · claude-opus-5.5 · case {key}"
        in_order(out, (*AGENT_STEPS[:3], "The harness starts a container for this environment:",
                       AGENT_STEPS[3], "Receipt: ", "5. The agent works",
                       ">>> python (in the container), call 1", "agent's final message:",
                       "6. Check the result", "VERIFIER: ", "tokens: "))
        assert lines[-1] == cli.NOT_USED
        assert "checker:" not in out and "without skillc" not in out.lower()
        assert "--show-prompt prints both texts" in out
    no_banned(out)


@pytest.mark.parametrize("key", KEYS)
def test_steps_1_and_2_are_the_same_lines_in_both_lanes(monkeypatch, capsys, key):
    recorded_or_skip(key)
    monkeypatch.setattr(cli.lt, "console_setup", lambda title, place: False)

    def steps_1_2(cmd):
        out = run_cli(capsys, cmd, "--recorded", "--case", key, "--pace", "0")[1]
        start = re.search(r"^ {9}1\. Load the skill$", out, re.M).start()
        end = re.search(r"^ {9}(\(Step|3\. )", out, re.M).start()
        return out[start:end]
    skillc, agent = steps_1_2("with-skillc"), steps_1_2("run-agent")
    assert skillc == agent and lv.load_case(key)["case"]["task_request"] in agent


@pytest.mark.parametrize("cmd", ["with-skillc", "run-agent"])
def test_show_prompt_on_a_recorded_run_says_it_is_not_recorded(monkeypatch, capsys, cmd):
    recorded_or_skip()
    monkeypatch.setattr(cli.lt, "console_setup", lambda title, place: False)
    code, out = run_cli(capsys, cmd, "--recorded", "--show-prompt", "--pace", "0")
    assert code == 0 and "The prompt is not recorded in the trial files." in out
    c = lv.load_case(lv.DEFAULT_CASE)
    system, user = (lv.compaction_prompt(c) if cmd == "with-skillc" else
                    (lambda s: (s["system"], s["user"]))(lv.agent_setup(c)))
    s, u, _ = lv.as_sent(system, user)
    assert printed(u) in out


def test_a_failed_lane_still_cleans_up(cli_run, stub_run, monkeypatch, capsys):
    h = cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    pilot, _ = lv.harness()

    class Broken(pilot.Sandbox):
        def start(self, inputs, writable):
            super().start(inputs, writable)
            raise RuntimeError("the container did not start")
    monkeypatch.setattr(pilot, "Sandbox", Broken)
    code, out = run_cli(capsys, "without-skillc", "--session", str(cli_run.session))
    assert "The lane stopped on an error: RuntimeError: the container did not start" in out
    assert "The run's temporary folder was removed" in out
    (base, ids), = stub_run.cleaned
    assert not base.exists() and ids == []


def test_ctrl_c_stops_the_run_and_cleans_up(cli_run, stub_run, monkeypatch, capsys):
    import _thread
    h = cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    pilot, _ = lv.harness()
    killed = threading.Event()
    monkeypatch.setattr(lv, "kill_owned", lambda mark: killed.set())

    def interrupted(*a, **k):
        _thread.interrupt_main()            # what Ctrl+C does to this terminal's program
        killed.wait(10)                     # the clean-up ends the agent's process ...
        raise RuntimeError("Native model process failed")       # ... and its call fails
    monkeypatch.setattr(pilot, "copilot_mcp_session", interrupted)
    code, out = run_cli(capsys, "without-skillc", "--session", str(cli_run.session))
    assert code == 130 and "Stopped: you pressed Ctrl+C" in out
    (base, _), = stub_run.cleaned
    assert not base.exists()


@pytest.mark.parametrize("key", KEYS)
def test_the_page_lists_the_two_terminal_commands_of_the_case(local, fresh, key):
    status, st = call(local, "GET", f"/api/live/status?case={key}")
    cli_ = st["cli"]
    assert status == 200 and cli_["case"] == key
    assert cli_["setup"] == ['$env:SKILLC_ALLOW_MODEL_CALLS = "1"', f'cd "{DEMO}"']
    files = (f"--skill cases\\{key}\\SKILL.md --request cases\\{key}\\request.txt "
             f"--env cases\\{key}\\environment.json")
    assert cli_["with"] == f".\\with-skillc.cmd {files}"
    assert cli_["agent"] == f".\\run-agent.cmd --model claude-opus-5.5 {files}"
    assert cli_["steps"][0] == f".\\with-skillc.cmd compact --case {key}"
    assert cli_["steps"][1].endswith(f'skillc-live-session\\{key}.pack.txt" --case {key}')
    assert cli_["rehearse"][1:] == [cli_["with"] + " --recorded", cli_["agent"] + " --recorded"]
    # the commands parse as the command line expects, and their files are the case's
    for line in (cli_["with"], cli_["agent"], cli_["steps"][0], *cli_["rehearse"][1:]):
        argv = line.split()[1:]
        lane_cmd = "with-skillc" if "\\with-" in line else "run-agent"
        a = cli.parser().parse_args([lane_cmd, *argv])
        if a.case is None:
            assert (a.skill, a.request, a.env) == tuple(cli_["files"].values())
            os_cwd = Path.cwd()
            try:
                import os
                os.chdir(DEMO)
                assert cli.resolve_inputs(a)["spec"].key == key
            finally:
                os.chdir(os_cwd)
        else:
            assert a.case == key
    for name in ("run-agent.cmd", "without-skillc.cmd", "with-skillc.cmd"):
        assert (DEMO / name).is_file()
    assert 'live_cli.py" run-agent %*' in (DEMO / "run-agent.cmd").read_text()
    assert 'live_cli.py" without-skillc %*' in (DEMO / "without-skillc.cmd").read_text()
    js = (DEMO / "static" / "live.js").read_text(encoding="utf-8")
    assert "The agent alone (claude-opus-5.5)" in js and "cli.agent" in js


def test_the_hosted_page_lists_no_terminal_commands(hosted, fresh):
    status, st = call(hosted, "GET", "/api/live/status", host=HOSTED_NAME)
    assert status == 200 and st["cli"] is None


# --- the case files in cases\<case>\ ----------------------------------------------------------

@pytest.mark.parametrize("key", KEYS)
def test_the_case_files_are_the_harness_data(key):
    """SKILL.md is byte-identical to the source the harness reads and has the manifest's hash;
    request.txt is the manifest's request; environment.json is the runtime the harness uses;
    the licence file has the manifest's licence hash."""
    try:
        c = lv.load_case(key)
    except lv.Missing:
        pytest.skip(f"the frozen files of {key} are not on this machine")
    folder = DEMO / "cases" / key
    case = c["case"]
    skill = (folder / "SKILL.md").read_bytes()
    assert skill == lv.skill_bytes(case)[0] == c["skill"]
    assert lv.digest(skill) == case["skill_source"]["sha256"]
    copy = ROOT / "benchmark" / "unified_skills" / "sources" / "skill_packages" / "sources" / case["id"] / "SKILL.md"
    if copy.is_file():
        assert lv.digest(copy.read_bytes()) == lv.digest(skill)
    assert (folder / "request.txt").read_bytes() == case["task_request"].encode("utf-8")
    env = json.loads((folder / "environment.json").read_text(encoding="utf-8"))
    pilot, _ = lv.harness()
    assert env == c["runtime"] == pilot.task_runtime(case) == c["manifest"]["runtime"]
    licence = folder / PurePosixPath(case["skill_source"]["license_file"]).name
    assert lv.digest(licence.read_bytes()) == case["skill_license_sha256"]
    assert sorted(p.name for p in folder.iterdir()) == sorted(
        ["SKILL.md", "request.txt", "environment.json", licence.name])


@pytest.mark.parametrize("key", KEYS)
def test_the_whole_skill_and_request_are_in_the_text_sent(key):
    try:
        c = lv.load_case(key)
    except lv.Missing:
        pytest.skip(f"the frozen files of {key} are not on this machine")
    skill = (DEMO / "cases" / key / "SKILL.md").read_text(encoding="utf-8")
    request = (DEMO / "cases" / key / "request.txt").read_text(encoding="utf-8")
    s = lv.agent_setup(c)
    for system, user in (lv.compaction_prompt(c), (s["system"], s["user"])):
        assert skill in user and request in user
        assert lv.sent_holds(system, user, skill) and lv.sent_holds(system, user, request)
        assert not lv.sent_holds(system, user, skill + "\nan extra line")


def test_files_of_no_case_or_of_two_cases_are_refused(monkeypatch, capsys, tmp_path):
    recorded_or_skip()
    monkeypatch.setattr(cli.lt, "console_setup", lambda title, place: False)
    monkeypatch.chdir(DEMO)
    other = "skill-creator"
    mixed = files_args("command-development")
    mixed[1] = str(Path("cases") / other / "SKILL.md")
    code, out = run_cli(capsys, "run-agent", "--recorded", *mixed)
    assert code == 2 and "The files belong to different cases" in out
    changed = tmp_path / "SKILL.md"
    changed.write_bytes((DEMO / "cases" / "command-development" / "SKILL.md").read_bytes()
                        + b"\none more line\n")
    bad = files_args("command-development")
    bad[1] = str(changed)
    for cmd in ("with-skillc", "run-agent"):
        code, out = run_cli(capsys, cmd, "--recorded", *bad)
        assert code == 2 and "These files match none of the known cases" in out
        assert str(changed) in out and "1. Load the skill" not in out
    code, out = run_cli(capsys, "with-skillc", "--recorded", "--skill",
                        r"cases\command-development\SKILL.md")
    assert code == 2 and "Give all three files" in out and "--request, --env" in out
    code, out = run_cli(capsys, "with-skillc", "--recorded", "--case", other,
                        *files_args("command-development"))
    assert code == 2 and f"not --case {other}" in out
    code, out = run_cli(capsys, "with-skillc", "--recorded", *files_args("command-development",
                                                                          tmp_path / "none"))
    assert code == 2 and "Cannot read the file" in out


def test_show_skill_prints_the_whole_file(monkeypatch, capsys):
    recorded_or_skip()
    monkeypatch.setattr(cli.lt, "console_setup", lambda title, place: False)
    code, out = run_cli(capsys, "with-skillc", "--recorded", "--show-skill", "--pace", "0")
    skill = (DEMO / "cases" / lv.DEFAULT_CASE / "SKILL.md").read_text(encoding="utf-8")
    assert code == 0 and printed(skill.rstrip("\n")) in out
    assert "more lines (use --show-skill" not in out and "--- end of the skill file ---" in out


def test_a_live_run_sends_the_text_of_the_files_given(cli_run, monkeypatch, capsys, tmp_path):
    """Copies of the case files elsewhere: the run names them, and the stub provider receives
    their text in both lanes."""
    h = cli_run()
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    for f in ("SKILL.md", "request.txt", "environment.json"):
        (tmp_path / f).write_bytes((DEMO / "cases" / lv.DEFAULT_CASE / f).read_bytes())
    skill = (tmp_path / "SKILL.md").read_text(encoding="utf-8")
    request = (tmp_path / "request.txt").read_text(encoding="utf-8")
    for cmd in ("with-skillc", "run-agent"):
        code, out = run_cli(capsys, cmd, *files_args(lv.DEFAULT_CASE, tmp_path), "--session",
                            str(cli_run.session))
        assert code == 0 and f"full path: {tmp_path / 'SKILL.md'}" in out
        assert "stands for these files" not in out
    (_, user), = h.text_prompts[:1]
    system_a, user_a, _ = h.agent_prompts[0]
    for text in (user, user_a):
        assert skill in text and request in text
