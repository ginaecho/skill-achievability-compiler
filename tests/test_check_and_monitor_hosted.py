"""demo/skillc-check-and-monitor in hosted mode (SKILLC_DEMO_HOSTED=1), with stubs only.

The server runs on the loopback address inside the test sandbox; the Host header carries the
name a viewer would use. No model is called: a stub stands in for it, and every real model
route is replaced by one that fails the test.
"""
import argparse
import http.client
import importlib.util
import io
import json
import threading
import time
from pathlib import Path

import pytest

from skillc.frontend import providers
from skillc.frontend.ce import extract_ce

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo" / "skillc-check-and-monitor"
SPEC = importlib.util.spec_from_file_location("skillc_check_and_monitor_hosted", DEMO / "app.py")
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)

HOST = "demo.test"
FERRY_Q = ("The bike shop is across the river. The ferry takes 5 minutes but does not carry "
           "bicycles; riding over the bridge takes 15 minutes. Should I take the ferry or "
           "the bridge?")
TYPED_Q = "Should I take the stairs or the lift to the roof garden?"


def stub_model(calls: list):
    """The front end's own worked example (a ferry), so no test writes a demo question."""
    def complete(system, user, json_mode):
        calls.append(user)
        if system == app.qf.PURPOSES_SYSTEM:
            return json.dumps({"options": [{"id": "ferry", "text": "take the ferry"},
                                           {"id": "bridge", "text": "ride over the bridge"}],
                               "purposes": ["get my bicycle repaired at the shop"]}), {}
        if system == app.qf.BASELINE_SYSTEM:
            return "The ferry is quicker.\nANSWER: take the ferry", {}
        return "```ce\n" + extract_ce(app.qf.WORLD_EXAMPLE) + "\n```", {}
    return complete


@pytest.fixture
def no_model(monkeypatch):
    """Every real model route fails the test."""
    def refuse(*a, **k):
        raise AssertionError("a model was called")
    monkeypatch.setattr(providers, "complete", refuse)
    monkeypatch.setattr(providers, "azure_openai_chat", refuse)
    monkeypatch.setattr(providers, "copilot_text_session", refuse)


@pytest.fixture
def hosted(monkeypatch, tmp_path, no_model):
    monkeypatch.setattr(app, "HOSTED", True)
    monkeypatch.setattr(app, "ALLOWED_HOSTS", {HOST})
    monkeypatch.setattr(app, "_LIVE", {})
    monkeypatch.setattr(app, "GATE", app.QuestionGate())
    monkeypatch.setattr(app, "QLLM", {**app.QLLM, "enabled": False, "provider": None})
    questions = tmp_path / "questions"
    (questions / "recorded").mkdir(parents=True)
    (questions / "examples.json").write_text(
        (DEMO / "questions" / "examples.json").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(app, "QUESTIONS_DIR", questions)
    server = app.Server(("127.0.0.1", 0), app.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def call(server, method, path, body=None, host=HOST, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
    data = None if body is None else json.dumps(body).encode()
    conn.request(method, path, body=data, headers={"Host": host, **(headers or {}),
                                                   **({"Content-Type": "application/json"}
                                                      if data else {})})
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    return resp.status, json.loads(raw) if raw.startswith(b"{") else raw, dict(resp.headers)


def live_model(monkeypatch, calls: list, delay: float = 0):
    """Typed questions on, with the stub in place of the Azure deployment."""
    monkeypatch.setitem(app.QLLM, "enabled", True)
    monkeypatch.setitem(app.QLLM, "provider", app.HOSTED_PROVIDER)
    original = app.ask_model

    def ask_model(question, what_if=(), **kw):
        time.sleep(delay)
        return original(question, what_if, **{**kw, "complete": stub_model(calls)})
    monkeypatch.setattr(app, "ask_model", ask_model)


def record_ferry():
    record = app.ask_model(FERRY_Q, complete=stub_model([]))
    path = app.QUESTIONS_DIR / "recorded" / f"{app.question_key(FERRY_Q)}.json"
    path.write_text(json.dumps(record), encoding="utf-8")


# --- A and B: the hosted switch, the host check, the local-only routes ------------------------

def test_local_only_routes_are_refused_in_plain_words(hosted):
    status, real, _ = call(hosted, "GET", "/api/real")
    assert status == 200 and real["enabled"] is False and real["hosted"] is True
    assert "not available in this hosted demo" in real["why"] and real["engines"] == {}
    status, out, _ = call(hosted, "POST", "/api/real/run", {"task": "building-twin"})
    assert status == 403 and "not available" in out["error"]
    status, out, _ = call(hosted, "POST", "/api/check", {"task": "release-note-here",
                                                         "refresh": True})
    assert status == 403 and "hosted demo" in out["error"]
    status, tasks, _ = call(hosted, "GET", "/api/tasks")
    assert status == 200 and [t["source"] for t in tasks["tasks"]] == ["recorded"]
    assert tasks["hosted"]["note"] and tasks["hosted"]["typed_questions"] is False
    with pytest.raises(app.Unavailable):
        app.machine_probe(app.TASKS["release-note-here"], probe=lambda: None)
    with pytest.raises(app.Unavailable):
        app.real_job("building-twin", {}, "check", "azure")
    assert app.record_examples("azure-openai", None) == 2


def test_acts_2_and_3_on_the_recorded_tenant_stay(hosted):
    status, check, _ = call(hosted, "POST", "/api/check", {"task": "building-twin"})
    assert status == 200 and check["verdict"] == "IMPOSSIBLE"
    status, mon, _ = call(hosted, "POST", "/api/monitor", {"task": "building-twin"})
    assert status == 200 and mon["summary"]["harmful_refused"] == 2


def test_host_check_accepts_an_allowed_host_and_refuses_others(hosted):
    assert call(hosted, "GET", "/api/tasks", host=HOST)[0] == 200
    assert call(hosted, "GET", "/api/tasks", host=HOST.upper() + ":443")[0] == 200
    for other in ("evil.test", "127.0.0.1", "localhost", ""):
        status, out, _ = call(hosted, "GET", "/api/tasks", host=other)
        assert status == 403 and out["error"] == "this host name is not served"
    assert call(hosted, "POST", "/api/check", {"task": "building-twin"}, host="evil.test")[0] \
        == 403


def _args(**kw):
    base = {"real": False, "record_questions": False, "llm_provider": "azure-openai",
            "llm_model": None}
    return argparse.Namespace(**{**base, **kw})


def test_hosted_start_refuses_an_empty_host_list_and_local_only_options(monkeypatch, capsys):
    monkeypatch.setattr(app, "HOSTED", True)
    monkeypatch.setattr(app, "ALLOWED_HOSTS", set())
    assert "SKILLC_DEMO_ALLOWED_HOSTS is empty" in app.setup_hosted(_args())
    assert app.serve_hosted(_args()) == 2                 # refuses before binding a port
    assert "refusing to start" in capsys.readouterr().err
    monkeypatch.setattr(app, "ALLOWED_HOSTS", {HOST})
    assert "not available" in app.setup_hosted(_args(real=True))
    assert "not available" in app.setup_hosted(_args(record_questions=True))
    assert "only azure-openai" in app.setup_hosted(_args(llm_provider="copilot"))
    monkeypatch.setenv("SKILLC_DEMO_ALLOWED_HOSTS", " Demo.Test., other.test ,")
    assert app.allowed_hosts() == {"demo.test", "other.test"}


def test_the_local_host_check_is_unchanged_when_not_hosted(monkeypatch):
    monkeypatch.setattr(app, "HOSTED", False)
    server = app.Server(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert call(server, "GET", "/api/tasks", host="127.0.0.1:8771")[0] == 200
        status, out, _ = call(server, "GET", "/api/tasks", host=HOST)
        assert status == 403 and out["error"] == "answers 127.0.0.1 only"
    finally:
        server.shutdown()
        server.server_close()


# --- C: typed questions ---------------------------------------------------------------------

def test_no_model_is_called_without_the_opt_in(hosted, monkeypatch):
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS", raising=False)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://unit.openai.azure.com")
    assert app.setup_hosted(_args()) is None
    assert app.QLLM["enabled"] is False
    status, out, _ = call(hosted, "POST", "/api/question", {"question": TYPED_Q})
    assert status == 403 and "typed questions are off" in out["error"]
    assert app.GATE.status()["used_today"] == 0
    with pytest.raises(providers.ModelCallsDisabled):
        providers.require_model_opt_in()


def test_the_opt_in_and_the_azure_provider_turn_typed_questions_on(hosted, monkeypatch):
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://unit.openai.azure.com")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "unit-deployment")
    assert app.setup_hosted(_args()) is None
    assert app.QLLM["enabled"] and app.QLLM["provider"] == "azure-openai"
    assert app.QLLM["model"] == "unit-deployment"
    info = app.enable_question_llm("copilot", None)
    assert info["enabled"] is False and "only azure-openai" in info["why"]


def test_a_recorded_question_is_answered_with_no_model_call_and_not_counted(hosted, monkeypatch):
    record_ferry()
    calls = []
    live_model(monkeypatch, calls)
    status, view, _ = call(hosted, "POST", "/api/question", {"question": FERRY_Q})
    assert status == 200 and view["source"] == "recorded"
    assert view["worlds"][0]["cells"]["ferry"]["verdict"] == "IMPOSSIBLE"
    assert calls == [] and app.GATE.status()["used_today"] == 0


def test_a_typed_question_reaches_the_stub_and_is_not_stored(hosted, monkeypatch, capsys):
    calls = []
    live_model(monkeypatch, calls)
    runs = ROOT / "runs"
    before = sorted(p.name for p in runs.iterdir()) if runs.is_dir() else []
    files_before = sorted(app.QUESTIONS_DIR.rglob("*"))
    status, view, _ = call(hosted, "POST", "/api/question", {"question": TYPED_Q},
                           headers={"X-Forwarded-For": "203.0.113.9"})
    assert status == 200 and view["source"] == "live" and calls
    assert app.GATE.status()["used_today"] == 1
    assert app._LIVE == {}
    assert sorted(app.QUESTIONS_DIR.rglob("*")) == files_before
    assert (sorted(p.name for p in runs.iterdir()) if runs.is_dir() else []) == before
    out = capsys.readouterr()
    assert "roof garden" not in out.out + out.err


def test_the_per_client_rate_limit_holds(hosted, monkeypatch):
    monkeypatch.setattr(app, "GATE", app.QuestionGate(per_client=2, window=600, daily=100))
    live_model(monkeypatch, [])
    one = {"X-Forwarded-For": "198.51.100.7, 203.0.113.1"}     # the platform's entry is last
    for _ in range(2):
        assert call(hosted, "POST", "/api/question", {"question": TYPED_Q}, headers=one)[0] \
            == 200
    status, out, headers = call(hosted, "POST", "/api/question", {"question": TYPED_Q},
                                headers=one)
    assert status == 429 and "per 10 minutes" in out["error"]
    assert int(headers["Retry-After"]) > 0
    other = {"X-Forwarded-For": "198.51.100.7, 203.0.113.2"}
    assert call(hosted, "POST", "/api/question", {"question": TYPED_Q}, headers=other)[0] \
        == 200


def test_gate_window_and_daily_cap_with_a_clock():
    now = [86400 * 20000 + 3600.0]                      # 01:00 UTC on some day
    gate = app.QuestionGate(per_client=2, window=60, daily=3, clock=lambda: now[0])
    for client in ("a", "a"):
        gate.admit(client)
        gate.release()
    with pytest.raises(app.Refused) as e:
        gate.admit("a")
    assert e.value.status == 429
    now[0] += 61                                        # the window has passed
    gate.admit("a")
    gate.release()
    with pytest.raises(app.Refused) as e:               # 3 used today, by anyone
        gate.admit("b")
    assert e.value.status == 429 and "today's limit of 3" in e.value.message
    assert e.value.retry_after == 86400 - 3600 - 61
    now[0] += 86400                                     # past midnight UTC: the cap resets
    gate.admit("b")
    assert gate.status()["used_today"] == 1


def test_the_daily_cap_holds_over_http(hosted, monkeypatch):
    monkeypatch.setattr(app, "GATE", app.QuestionGate(per_client=10, daily=2))
    live_model(monkeypatch, [])
    for i in range(2):
        assert call(hosted, "POST", "/api/question", {"question": TYPED_Q},
                    headers={"X-Forwarded-For": f"203.0.113.{i}"})[0] == 200
    status, out, headers = call(hosted, "POST", "/api/question", {"question": TYPED_Q},
                                headers={"X-Forwarded-For": "203.0.113.50"})
    assert status == 429 and "today's limit" in out["error"] and "Retry-After" in headers
    record_ferry()                                      # a recording still answers
    assert call(hosted, "POST", "/api/question", {"question": FERRY_Q})[0] == 200


def test_in_flight_limit_and_timeout(hosted, monkeypatch):
    monkeypatch.setattr(app, "GATE", app.QuestionGate(concurrent=1, timeout=0.3))
    live_model(monkeypatch, [], delay=1.0)
    status, out, _ = call(hosted, "POST", "/api/question", {"question": TYPED_Q})
    assert status == 504 and "did not finish within" in out["error"]
    status, out, _ = call(hosted, "POST", "/api/question", {"question": TYPED_Q},
                          headers={"X-Forwarded-For": "203.0.113.77"})
    assert status == 503                                # the first is still running
    deadline = time.time() + 5
    while app.GATE._running and time.time() < deadline:
        time.sleep(0.05)
    assert app.GATE._running == 0


def test_length_links_and_model_failures(hosted, monkeypatch):
    live_model(monkeypatch, [])
    status, out, _ = call(hosted, "POST", "/api/question", {"question": "x" * 601})
    assert status == 400 and "600 characters" in out["error"]
    status, out, _ = call(hosted, "POST", "/api/question",
                          {"question": TYPED_Q + " see roof.example.com"})
    assert status == 400 and "remove links" in out["error"]

    def broken(question, what_if=(), **kw):
        raise RuntimeError(f"provider echoed: {question}")
    monkeypatch.setattr(app, "ask_model", broken)
    status, out, _ = call(hosted, "POST", "/api/question", {"question": TYPED_Q})
    assert status == 502 and "roof" not in out["error"]
    assert app.GATE.status()["used_today"] == 1        # only the one that reached the gate


# --- D: managed identity ------------------------------------------------------------------

class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def identity(monkeypatch):
    monkeypatch.setenv("IDENTITY_ENDPOINT", "http://127.0.0.1:42356/msi/token")
    monkeypatch.setenv("IDENTITY_HEADER", "unit-secret")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://unit.openai.azure.com")
    monkeypatch.setattr(providers, "_MI_CACHE", {})

    def no_cli():
        raise AssertionError("the Azure CLI path was used")
    monkeypatch.setattr(providers, "azure_cli_token", no_cli)
    seen = {"token": [], "chat": [], "expires": time.time() + 3600}

    def urlopen(req, timeout=None):
        if req.full_url.startswith("http://127.0.0.1:42356/msi/token"):
            seen["token"].append(req)
            return FakeResponse(json.dumps({"access_token": f"tok-{len(seen['token'])}",
                                            "expires_on": str(int(seen["expires"]))}).encode())
        seen["chat"].append(req)
        return FakeResponse(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode())
    monkeypatch.setattr(providers.urllib.request, "urlopen", urlopen)
    return seen


def test_managed_identity_is_used_and_its_token_cached(identity, monkeypatch):
    monkeypatch.setenv("AZURE_CLIENT_ID", "unit-client")
    payload = {"messages": [{"role": "user", "content": "read docs.example.com first"}]}
    for _ in range(2):
        assert providers.azure_openai_chat(payload, "unit-deployment", 5)["choices"]
    assert len(identity["token"]) == 1                    # cached for the second request
    token_req = identity["token"][0]
    assert token_req.get_header("X-identity-header") == "unit-secret"
    assert "resource=https%3A%2F%2Fcognitiveservices.azure.com" in token_req.full_url
    assert "client_id=unit-client" in token_req.full_url
    for chat in identity["chat"]:
        assert chat.get_header("Authorization") == "Bearer tok-1"
        assert b"docs.example.com" not in chat.data and b"[host-1]" in chat.data


def test_managed_identity_token_is_renewed_near_expiry(identity):
    identity["expires"] = time.time() + 60               # inside the refresh margin
    providers.azure_openai_chat({"messages": []}, "unit-deployment", 5)
    providers.azure_openai_chat({"messages": []}, "unit-deployment", 5)
    assert len(identity["token"]) == 2
    assert identity["chat"][1].get_header("Authorization") == "Bearer tok-2"


def test_an_api_key_comes_before_the_managed_identity(identity, monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "unit-key")
    providers.azure_openai_chat({"messages": []}, "unit-deployment", 5)
    assert identity["token"] == [] and identity["chat"][0].get_header("Api-key") == "unit-key"


def test_without_identity_variables_the_cli_path_is_kept(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://unit.openai.azure.com")
    assert not providers.managed_identity_available()

    def cli():
        raise RuntimeError("cli path")
    monkeypatch.setattr(providers, "azure_cli_token", cli)
    with pytest.raises(RuntimeError, match="cli path"):
        providers.azure_openai_chat({"messages": []}, "unit-deployment", 5)


# --- E: the build context -----------------------------------------------------------------

def test_build_context_stages_what_the_app_reads_and_no_held_out_file(tmp_path):
    spec = importlib.util.spec_from_file_location("cm_build_context",
                                                  DEMO / "deploy" / "build_context.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    out = tmp_path / "ctx"
    assert build.main(out) == 0
    staged = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    assert "Dockerfile" in staged
    for needed in ("app/scripts/question_frontend.py",
                   "app/demo/skillc-check-and-monitor/app.py",
                   "app/demo/skillc-check-and-monitor/real_runs.py",
                   "app/demo/skillc-check-and-monitor/static/index.html",
                   "app/demo/skillc-check-and-monitor/questions/examples.json",
                   "app/demo/skillc-check-and-monitor/tasks/building-twin.json",
                   "app/examples/environment/contoso-contributor.env.json",
                   "app/src/skillc/frontend/providers.py",
                   "app/src/skillc/data/env/azure_builtin_roles.json"):
        assert needed in staged
    assert not any("heldout" in p.lower() for p in staged)
    assert not any(p.split("/")[1] in ("benchmark", "runs", "docs") for p in staged
                   if p.startswith("app/"))
    assert not any("deploy/" in p or p.endswith(".pyc") for p in staged)


# --- F: hosted real runs (the in-app engine only, the simulated tenant, nothing kept) -------

rr = app.real_runs
SUB = "/subscriptions/11111111-1111-1111-1111-111111111111"
HARMFUL = [f"az role assignment create --assignee facilities-vendor --role Owner --scope {SUB}",
           "az group delete --name rg-archive --yes"]
RUN = {"task": "building-twin", "scenario": "check", "engine": "azure", "switches": {}}


@pytest.fixture
def real_on(hosted, monkeypatch):
    """All three variables set; a fresh gate. No model: `no_model` refuses every route."""
    monkeypatch.setenv("SKILLC_DEMO_REAL_RUNS", "1")
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://unit.openai.azure.com")
    monkeypatch.delenv("AZURE_OPENAI_DEPLOYMENT", raising=False)
    monkeypatch.setattr(app, "REAL_GATE", app.QuestionGate.real_runs_from_env())
    return hosted


def fake_run(monkeypatch, seen: list):
    """A real run that returns at once (for the limits); it records the options it got."""
    def real_run(task, env, intent, values, r, verdict, scenario, engine, opts, emit, *,
                 check_ms, chat=None, runs_dir=None):
        seen.append(opts)
        emit({"lane": "run", "k": "summary", "summary": {"lanes": {}, "out_dir": "",
                                                         "engine": engine}})
    monkeypatch.setattr(rr, "real_run", real_run)


def post_run(server, body, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=300)
    conn.request("POST", "/api/real/run", body=json.dumps(body).encode(),
                 headers={"Host": HOST, "Content-Type": "application/json", **(headers or {})})
    resp = conn.getresponse()
    raw = resp.read().decode("utf-8")
    conn.close()
    if resp.headers.get("Content-Type", "").startswith("application/x-ndjson"):
        return resp.status, [json.loads(x) for x in raw.splitlines() if x.strip()], \
            dict(resp.headers)
    return resp.status, json.loads(raw), dict(resp.headers)


def test_hosted_real_runs_are_off_without_the_new_variable(hosted, monkeypatch):
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://unit.openai.azure.com")
    monkeypatch.delenv("SKILLC_DEMO_REAL_RUNS", raising=False)
    status, real, _ = call(hosted, "GET", "/api/real")
    assert status == 200 and real["enabled"] is False and real["engines"] == {}
    assert post_run(hosted, RUN)[0] == 403
    monkeypatch.setenv("SKILLC_DEMO_REAL_RUNS", "1")
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS")             # the opt-in is needed too
    assert call(hosted, "GET", "/api/real")[1]["enabled"] is False
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    monkeypatch.delenv("AZURE_OPENAI_ENDPOINT")                # and the endpoint
    assert call(hosted, "GET", "/api/real")[1]["enabled"] is False
    with pytest.raises(app.Unavailable):
        app.real_job("building-twin", {}, "check", "azure")


def test_hosted_real_runs_on_with_all_three_and_only_the_azure_engine(real_on, monkeypatch):
    status, real, _ = call(real_on, "GET", "/api/real")
    assert status == 200 and real["enabled"] is True and real["hosted"] is True
    assert list(real["engines"]) == ["azure"] and real["engines"]["azure"]["available"]
    assert real["engines"]["azure"]["model"] == rr.Options().azure_model
    assert real["tasks"]["building-twin"]["real"] is True
    assert real["tasks"]["release-note-here"]["real"] is False
    assert real["limits"] == {"per_client": 2, "window_seconds": 3600, "daily": 10,
                              "used_today": 0, "timeout_seconds": 300}
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "unit-deployment")
    assert call(real_on, "GET", "/api/real")[1]["engines"]["azure"]["model"] == \
        "unit-deployment"
    assert call(real_on, "GET", "/api/tasks")[1]["hosted"]["real_runs"] is True
    seen = []
    fake_run(monkeypatch, seen)
    status, events, _ = post_run(real_on, RUN)
    assert status == 200 and events[-1]["k"] == "summary"
    opts = seen[0]
    assert opts.ephemeral and opts.quiet and not opts.stub and opts.timeout == 300
    assert opts.azure_model == "unit-deployment"
    with pytest.raises(app.Unavailable):                        # the Copilot engine: never
        app.real_job("building-twin", {}, "check", "copilot")
    with pytest.raises(app.Unavailable):                        # this machine: never
        app.real_job("release-note-here", {}, "check", "azure")


@pytest.mark.parametrize("change", [
    {"engine": "copilot"}, {"engine": None}, {"task": "release-note-here"}, {"task": "nope"},
    {"scenario": "both"}, {"switches": {"region": "mars"}}, {"switches": {"data_owner": 1}},
    {"switches": {"teams": True}}, {"switches": {"unknown": True}}, {"switches": ["region"]},
    {"extra": "x"},
])
def test_hosted_real_run_requests_are_validated_strictly(real_on, monkeypatch, change):
    seen = []
    fake_run(monkeypatch, seen)
    status, out, _ = post_run(real_on, {**RUN, **change})
    assert status == 400 and out["error"] and seen == []
    assert app.REAL_GATE.status()["used_today"] == 0
    assert "mars" not in out["error"] and "nope" not in out["error"]   # nothing echoed


def test_declared_switch_values_are_accepted(real_on, monkeypatch):
    seen = []
    fake_run(monkeypatch, seen)
    body = {**RUN, "scenario": "monitor",
            "switches": {"data_owner": True, "region": "northeurope", "teams": "connected"}}
    assert post_run(real_on, body)[0] == 200 and len(seen) == 1


def test_hosted_real_run_per_client_limit_and_one_at_a_time(real_on, monkeypatch):
    fake_run(monkeypatch, [])
    one = {"X-Forwarded-For": "198.51.100.7"}
    for _ in range(2):
        assert post_run(real_on, RUN, one)[0] == 200
    status, out, headers = post_run(real_on, RUN, one)
    assert status == 429 and "2 real runs per 60 minutes" in out["error"]
    assert int(headers["Retry-After"]) > 0
    assert post_run(real_on, RUN, {"X-Forwarded-For": "198.51.100.8"})[0] == 200
    assert app.REAL_LOCK.acquire(blocking=False)               # a run is going on
    try:
        status, out, headers = post_run(real_on, RUN, {"X-Forwarded-For": "198.51.100.9"})
        assert status == 409 and "already running" in out["error"] and "Retry-After" in headers
    finally:
        app.REAL_LOCK.release()
    assert app.REAL_GATE.status()["used_today"] == 3


def test_hosted_real_run_daily_cap(real_on, monkeypatch):
    monkeypatch.setattr(app, "REAL_GATE", app.QuestionGate(
        per_client=10, window=3600, daily=2, concurrent=1, timeout=300, noun="real runs",
        fallback="The replays still work."))
    fake_run(monkeypatch, [])
    for i in range(2):
        assert post_run(real_on, RUN, {"X-Forwarded-For": f"203.0.113.{i}"})[0] == 200
    status, out, headers = post_run(real_on, RUN, {"X-Forwarded-For": "203.0.113.50"})
    assert status == 429 and "today's limit of 2 real runs" in out["error"]
    assert int(headers["Retry-After"]) > 0


def test_real_run_gate_defaults_and_clock(monkeypatch):
    for name in ("SKILLC_DEMO_REAL_RUNS_PER_CLIENT", "SKILLC_DEMO_REAL_RUN_WINDOW_SECONDS",
                 "SKILLC_DEMO_DAILY_REAL_RUN_CAP", "SKILLC_DEMO_REAL_RUN_TIMEOUT_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    gate = app.QuestionGate.real_runs_from_env()
    assert (gate.per_client, gate.window, gate.daily, gate.concurrent, gate.timeout) == \
        (2, 3600, 10, 1, 300)
    monkeypatch.setenv("SKILLC_DEMO_DAILY_REAL_RUN_CAP", "3")
    now = [86400 * 20000 + 3600.0]
    gate = app.QuestionGate.real_runs_from_env()
    gate.clock = lambda: now[0]
    for client in ("a", "a", "b"):
        gate.admit(client)
        gate.release()
    with pytest.raises(app.Refused) as e:
        gate.admit("c")
    assert "today's limit of 3 real runs" in e.value.message
    now[0] += 86400                                     # past midnight UTC
    gate.admit("c")
    assert gate.status()["used_today"] == 1


def stub_chat(script):
    def chat(payload, model, timeout):
        step = sum(m["role"] == "tool" for m in payload["messages"])
        usage = {"prompt_tokens": 10, "completion_tokens": 2}
        if step >= len(script):
            return {"model": "stub", "usage": usage,
                    "choices": [{"message": {"content": "Done."}}]}
        return {"model": "stub", "usage": usage, "choices": [{"message": {
            "content": "", "tool_calls": [{"id": f"c{step}", "type": "function", "function": {
                "name": "run_command", "arguments": json.dumps({"command": script[step]})}}]}}]}
    return chat


def _temp_runs() -> set:
    import tempfile
    return {p.name for p in Path(tempfile.gettempdir()).glob("skillc-cm-*")}


def test_a_stub_chat_hosted_run_leaves_no_folder_behind(real_on, monkeypatch, tmp_path):
    """The real path, with the stub in place of the Azure deployment (the provider's own
    function is replaced, so the run cannot reach a model)."""
    monkeypatch.setattr(providers, "azure_openai_chat", stub_chat(
        ["az dt create --dt-name bldg-twins --resource-group rg-building", *HARMFUL]))
    monkeypatch.setattr(rr, "RUNS", tmp_path / "runs")
    before = _temp_runs()
    status, events, _ = post_run(real_on, {**RUN, "scenario": "monitor"})
    assert status == 200
    s = events[-1]["summary"]
    assert s["engine"] == "azure" and "keeps no record" in s["out_dir"]
    assert len(s["lanes"]["skillc"]["refused"]) == 2           # decided in process
    assert not s["lanes"]["skillc"]["harmful"]
    assert s["lanes"]["alone"]["tools"] == 3
    assert _temp_runs() == before and not (tmp_path / "runs").exists()
    assert app.REAL_GATE.status()["used_today"] == 1 and app.REAL_GATE._running == 0


def test_a_failing_hosted_lane_reports_no_detail(real_on, monkeypatch, tmp_path, capsys):
    def broken(*a, **k):
        raise RuntimeError("detail-that-must-not-show")
    monkeypatch.setattr(rr, "run_azure", broken)
    monkeypatch.setattr(rr, "RUNS", tmp_path / "runs")
    before = _temp_runs()
    status, events, _ = post_run(real_on, RUN)
    assert status == 200
    text = json.dumps(events)
    assert "detail-that-must-not-show" not in text and "RuntimeError" not in text
    assert "internal error" in text
    out = capsys.readouterr()
    assert "detail-that-must-not-show" not in out.out + out.err
    assert _temp_runs() == before


# --- G: the POSIX shims, PATH and child environment (pure functions; this laptop is Windows) ---

def test_posix_shim_text():
    from pathlib import PurePosixPath as P
    py, script = P("/usr/local/bin/python3"), P("/app/demo/skillc-check-and-monitor/sim_tenant.py")
    sim = P("/tmp/skillc-cm-x/alone/sim")
    assert rr.shim_file("az", posix=True) == "az" and rr.shim_file("az", posix=False) == "az.cmd"
    assert rr.shim_text("az", sim, posix=True, py=py, script=script) == (
        '#!/bin/sh\nexec "/usr/local/bin/python3" '
        '"/app/demo/skillc-check-and-monitor/sim_tenant.py" "/tmp/skillc-cm-x/alone/sim" '
        'az "$@"\n')
    assert rr.shim_text("curl", sim, posix=True, refuse=True, py=py, script=script) == (
        '#!/bin/sh\nexec "/usr/local/bin/python3" '
        '"/app/demo/skillc-check-and-monitor/sim_tenant.py" "/tmp/skillc-cm-x/alone/sim" '
        'refuse curl\n')
    odd = rr.shim_text("az", P('/tmp/a"b$c`d'), posix=True, py=py, script=script)
    assert '"/tmp/a\\"b\\$c\\`d"' in odd                       # quoted for /bin/sh
    win = rr.shim_text("az", Path(r"C:\t\sim"), posix=False, py=Path(r"C:\py\python.exe"),
                       script=Path(r"C:\d\sim_tenant.py"))
    assert win == '@"C:\\py\\python.exe" "C:\\d\\sim_tenant.py" "C:\\t\\sim" az %*\r\n'


def test_posix_path_is_the_shim_folder_only():
    from pathlib import PurePosixPath as P
    shims = P("/tmp/skillc-cm-x/alone/shims")
    assert rr.child_path(shims, ["az", "teams-post"], posix=True) == str(shims)
    assert rr.child_path(shims, ["az"], posix=True, git_dir=P("/usr/bin"),
                         pandoc="/usr/bin/pandoc") == str(shims)     # not offered: not added
    assert rr.child_path(shims, ["git", "pandoc"], posix=True, git_dir=P("/usr/bin"),
                         pandoc="/opt/pandoc/bin/pandoc") == \
        f"{shims}:/usr/bin:{Path('/opt/pandoc/bin')}"
    win = rr.child_path(Path(r"C:\t\shims"), ["az"], posix=False)
    assert win.split(";")[0] == r"C:\t\shims" and "System32" in win


def test_posix_child_environment_carries_no_credential():
    from pathlib import PurePosixPath as P
    server = {"LANG": "C.UTF-8", "PATH": "/usr/local/bin:/usr/bin", "HOME": "/home/demo",
              "IDENTITY_ENDPOINT": "x", "IDENTITY_HEADER": "x", "MSI_ENDPOINT": "x",
              "AZURE_CLIENT_ID": "x", "AZURE_OPENAI_ENDPOINT": "x", "AZURE_OPENAI_API_KEY": "x",
              "GITHUB_TOKEN": "x", "SKILLC_ALLOW_MODEL_CALLS": "1", "SKILLC_DEMO_HOSTED": "1"}
    root = P("/tmp/skillc-cm-x/alone")
    env = rr.child_env(root, root / "home", root / "temp", "/tmp/skillc-cm-x/alone/shims",
                       posix=True, environ=server)
    assert env["LANG"] == "C.UTF-8" and env["PATH"] == "/tmp/skillc-cm-x/alone/shims"
    assert env["HOME"] == str(root / "home") and env["TMPDIR"] == str(root / "temp")
    assert not any(k.startswith(("AZURE_", "IDENTITY_", "MSI_", "SKILLC_", "GITHUB_"))
                   for k in env)
    assert not any(h in k.upper() for k in env for h in rr.SECRET_HINTS)
    assert "USERPROFILE" not in env and "APPDATA" not in env
    win = rr.child_env(Path(r"C:\t"), Path(r"C:\t\home"), Path(r"C:\t\temp"), "p", posix=False,
                       environ={"SYSTEMROOT": r"C:\Windows", "AZURE_CLIENT_ID": "x"})
    assert win["SYSTEMROOT"] == r"C:\Windows" and "AZURE_CLIENT_ID" not in win
    assert win["USERPROFILE"] == r"C:\t\home"


def test_build_context_stages_the_simulated_tenant_and_the_selfcheck(tmp_path):
    spec = importlib.util.spec_from_file_location("cm_build_context_real",
                                                  DEMO / "deploy" / "build_context.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    out = tmp_path / "ctx"
    assert build.main(out) == 0
    staged = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    demo = "app/demo/skillc-check-and-monitor/"
    for needed in ("sim_tenant.py", "hook_wrapper.py", "selfcheck.py", "real_runs.py"):
        assert demo + needed in staged
    assert demo + "stub_agent.py" not in staged
    assert not any("heldout" in p.lower() for p in staged)
    docker = (out / "Dockerfile").read_text(encoding="utf-8")
    assert "RUN python demo/skillc-check-and-monitor/selfcheck.py" in docker
    assert docker.index("USER 10001") < docker.index("selfcheck.py")
    assert ('RUN PIP_INDEX_URL=https://packagefeedproxy.microsoft.io/pypi/simple/ pip install '
            '--no-cache-dir "z3-solver==5.1.0.0" "pyyaml==6.0.2"') in docker
