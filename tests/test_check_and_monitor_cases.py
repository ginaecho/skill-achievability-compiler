"""demo/skillc-check-and-monitor: the Real cases act (cases_view.py, GET /api/cases[/<id>]).

Sandboxed by tests/conftest.py: no model, no network. The server runs on the loopback address.
"""
import http.client
import importlib.util
import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo" / "skillc-check-and-monitor"
SPEC = importlib.util.spec_from_file_location("skillc_check_and_monitor_cases_app", DEMO / "app.py")
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)
cv = app.cases_view

CASE_DIRS = [ROOT / "demo" / "real-skill-cases", ROOT / "examples" / "agent365-cases",
             ROOT / "demo" / "skillc-a365-demo", ROOT / "examples" / "hosted-agent-finance",
             DEMO]


@pytest.fixture(scope="module")
def server():
    srv = app.Server(("127.0.0.1", 0), app.Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def get(srv, path, host="127.0.0.1"):
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=120)
    conn.request("GET", path, headers={"Host": host})
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    return resp.status, json.loads(raw)


@pytest.fixture(scope="module")
def listing(server):
    status, body = get(server, "/api/cases")
    assert status == 200
    return body


def _listing_of_files() -> dict:
    out = {}
    for d in CASE_DIRS:
        for p in d.rglob("*"):
            if "__pycache__" in p.parts or p.suffix == ".pyc":
                continue
            st = p.stat()
            out[p.relative_to(ROOT).as_posix()] = (p.is_file(), st.st_size if p.is_file() else 0,
                                                   st.st_mtime_ns if p.is_file() else 0)
    return out


# --- the list ---------------------------------------------------------------------------

def test_the_list_has_every_case_of_each_family_with_a_verdict_and_an_origin(listing):
    fams = {f["id"]: f for f in listing["families"]}
    assert list(fams) == ["skills", "a365", "incidents", "finance"]
    by = {}
    for c in listing["cases"]:
        by.setdefault(c["family"], []).append(c)
        assert c["verdict"]["label"] and c["verdict"]["origin"]["kind"] in ("computed", "recorded")
        assert c["stamp"]["text"] in ("computed now",) or c["stamp"]["text"].startswith("recorded ")
        assert c["name"] and c["what"] and c["source"]
        assert "://" not in c["source"]                       # where it comes from, in words
    expected = {
        "skills": len(json.loads((ROOT / "demo/real-skill-cases/results.json")
                                 .read_text(encoding="utf-8"))),
        "a365": len(list((ROOT / "examples/agent365-cases").glob("*/case.json"))),
        "incidents": len(list((ROOT / "demo/skillc-a365-demo/cases").glob("*.json"))),
        "finance": len(cv.FINANCE_VARIANTS),
    }
    assert expected == {"skills": 5, "a365": 10, "incidents": 8, "finance": 2}
    assert {k: len(v) for k, v in by.items()} == expected
    for f in fams.values():
        assert f["available"] and f["totals_text"]
    assert fams["a365"]["totals"] == {"cases": 10, "achievable": 10, "checks_passed": 125,
                                      "checks": 125}
    finance = {c["id"]: c["verdict"]["label"] for c in by["finance"]}
    assert finance == {"finance-report": "ACHIEVABLE", "finance-email": "IMPOSSIBLE"}


def test_recomputed_public_skill_verdicts_equal_the_recorded_ones(listing):
    recorded = {r["name"]: r["verdict"]["verdict"] for r in json.loads(
        (ROOT / "demo/real-skill-cases/results.json").read_text(encoding="utf-8"))}
    now = {c["name"]: c["verdict"]["label"] for c in listing["cases"] if c["family"] == "skills"}
    assert now == recorded
    for c in listing["cases"]:
        if c["family"] == "skills":
            assert c["verdict"]["origin"] == {"kind": "computed", "by": "skillc.checker.check"}


# --- one case per family ----------------------------------------------------------------

@pytest.mark.parametrize("case_id", ["skills-webapp-testing", "a365-09-sophos-incident-response",
                                     "incidents-copilot-autoapprove-settings", "finance-email"])
def test_a_case_view_has_blocks_and_steps_that_refer_to_them(server, case_id):
    status, v = get(server, f"/api/cases/{case_id}")
    assert status == 200 and v["id"] == case_id
    ids = {b["id"] for b in v["blocks"]}
    assert v["blocks"] and v["steps"] and len(ids) == len(v["blocks"])
    for s in v["steps"]:
        assert s["block"] in ids
        assert s["origin"]["kind"] in ("computed", "recorded")
        if s["status"] in ("blocked", "not_reached"):
            assert s["reason"].strip()
    # every block is gone through: each one has a step that is not a check
    assert {s["block"] for s in v["steps"] if s["phase"] != "check"} == ids
    for sec in v["inputs"]:
        assert sec["origin"]["kind"] == "recorded" and sec["origin"]["file"]
    assert v["verdict"]["origin"]["kind"] == "computed"


def test_the_email_variant_is_blocked_in_skillc_s_own_words(server):
    _, v = get(server, "/api/cases/finance-email")
    blocked = [s for s in v["steps"] if s["status"] == "blocked" and s["phase"] == "path"]
    assert len(blocked) == 1
    assert "is blocked: the runtime does not grant email_account" in blocked[0]["reason"]
    assert any(n["ok"] is False for n in blocked[0]["needs"])
    assert v["verdict"]["label"] == "IMPOSSIBLE" and v["verdict"]["monitor"]["action"] == "deny"


def test_agent365_checks_are_computed_now_and_match_the_recorded_results(server):
    _, v = get(server, "/api/cases/a365-09-sophos-incident-response")
    checks = v["extra"]["checks"]
    rec = json.loads((ROOT / "examples/agent365-cases/09-sophos-incident-response/results.json")
                     .read_text(encoding="utf-8"))
    assert [c["id"] for c in checks] == [c["id"] for c in rec["checks"]]
    assert all(c["passed"] for c in checks) and v["compare"]["same"]
    assert all(c["origin"]["actual"]["kind"] == "computed" for c in checks)
    assert all(c["origin"]["expected"]["kind"] == "recorded" for c in checks)
    denied = [c for c in checks if c["kind"] == "runtime" and c["refused"]]
    assert denied and all(c["calls"] == 0 for c in denied)


def test_an_incident_ends_with_the_recorded_outcome_and_a_not_reached_step(server):
    _, v = get(server, "/api/cases/incidents-copilot-autoapprove-settings")
    assert v["extra"]["outcome"] and v["extra"]["outcome_origin"]["kind"] == "recorded"
    statuses = [s["status"] for s in v["steps"]]
    assert "blocked" in statuses and statuses[-1] == "not_reached"


# --- refusals and safety ----------------------------------------------------------------

@pytest.mark.parametrize("path", ["/api/cases/nope-x", "/api/cases/skills-unknown",
                                  "/api/cases/a365-..%2F..%2Fsrc", "/api/cases/"])
def test_an_unknown_id_is_refused_with_404(server, path):
    status, body = get(server, path)
    assert status == 404 and body == {"error": "no such case"}


def test_the_host_check_applies(server, monkeypatch):
    status, _ = get(server, "/api/cases", host="evil.example")
    assert status == 403
    monkeypatch.setattr(app, "HOSTED", True)
    monkeypatch.setattr(app, "ALLOWED_HOSTS", {"demo.test"})
    assert get(server, "/api/cases", host="127.0.0.1")[0] == 403
    assert get(server, "/api/cases/finance-email", host="other.test")[0] == 403
    status, v = get(server, "/api/cases/finance-email", host="demo.test")
    assert status == 200 and v["verdict"]["label"] == "IMPOSSIBLE"


def test_a_request_writes_nothing_under_the_repository(server):
    before = _listing_of_files()
    for path in ("/api/cases", "/api/cases/a365-02-genspark-research-word",
                 "/api/cases/incidents-replit-production-db-deletion",
                 "/api/cases/skills-mcp-builder", "/api/cases/finance-report"):
        assert get(server, path)[0] == 200
    assert _listing_of_files() == before
    assert not (ROOT / "runs" / "agent365-real-cases" / "skillc-cases").exists()


def test_the_page_script_names_no_case_vocabulary():
    js = (DEMO / "static" / "cases.js").read_text(encoding="utf-8")
    words = set()
    for case_id in ("skills-webapp-testing", "finance-email"):
        v = cv.case_view(case_id)
        words |= {b["title"] for b in v["blocks"] if b["kind"] == "tool"}
    assert words and not [w for w in words if w in js]
    assert "innerHTML" in js and "esc(" in js


def test_without_the_benchmark_folder_the_incidents_say_they_are_unavailable(monkeypatch):
    monkeypatch.setattr(cv, "incidents_available", lambda: False)
    fam = next(f for f in cv.case_list()["families"] if f["id"] == "incidents")
    assert fam["available"] is False and "benchmark" in fam["why"]
    with pytest.raises(cv.NotFound):
        cv.case_view("incidents-replit-production-db-deletion")


def test_the_build_context_stages_the_case_files_and_the_cases_work_from_it(tmp_path):
    spec = importlib.util.spec_from_file_location("cm_build_context_cases",
                                                  DEMO / "deploy" / "build_context.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    out = tmp_path / "ctx"
    assert build.main(out) == 0
    staged = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    for needed in ("app/demo/skillc-check-and-monitor/cases_view.py",
                   "app/demo/skillc-check-and-monitor/static/cases.js",
                   "app/demo/skillc-check-and-monitor/static/cases.css",
                   "app/demo/real-skill-cases/results.json",
                   "app/demo/real-skill-cases/generated-packs/webapp-testing.json",
                   "app/examples/agent365-cases/run_cases.py",
                   "app/examples/agent365-cases/09-sophos-incident-response/checks.json",
                   "app/examples/hosted-agent-finance/protocol-variants/"
                   "quarterly_finance_report.email.ce"):
        assert needed in staged
    assert not any(p.endswith(".mp4") or "/benchmark/" in p or "heldout" in p.lower()
                   for p in staged)
    # the staged module, imported from the staged tree, lists every family but the incidents
    spec = importlib.util.spec_from_file_location(
        "cm_staged_cases_view", out / "app/demo/skillc-check-and-monitor/cases_view.py")
    staged_cv = importlib.util.module_from_spec(spec)
    saved = list(sys.path)
    try:
        spec.loader.exec_module(staged_cv)
        listing = staged_cv.case_list()
    finally:
        sys.path[:] = saved
    fams = {f["id"]: f for f in listing["families"]}
    assert fams["incidents"]["available"] is False
    assert len(listing["cases"]) == 5 + 10 + 2
