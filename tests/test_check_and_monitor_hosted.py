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
