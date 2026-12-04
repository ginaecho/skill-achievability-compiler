"""demo/skillc-check-and-monitor: the Idea and Text to logic acts (GET /api/paper/fig2,
paper_view.py, paper/<case>.json with its byte copies, static/paper.js).

Three recorded cases: command-development (the default), multi-agent-setup and skill-creator.
The server runs on the loopback address inside the test sandbox. No model is involved: the
route parses the recorded packs of a case and asks the checker.
"""
import glob
import hashlib
import http.client
import importlib.util
import json
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo" / "skillc-check-and-monitor"
SPEC = importlib.util.spec_from_file_location("skillc_check_and_monitor_paper", DEMO / "app.py")
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)
pv = app.paper_view
HOST = "demo.test"
RECORDED = ["python", "file_read", "work_write"]
PAPER_DIR = DEMO / "paper"
RUNS = ROOT / "runs" / "20261106_real_skills"

# what the checker gives now for each case with the recorded environment
EXPECTED = {
    "command-development": {"a": ("claude-opus-5.5", 1, "IMPOSSIBLE", "MISSING_CAPABILITY"),
                            "b": ("gpt-5.6-sol", 2, "ACHIEVABLE", "OK")},
    "multi-agent-setup": {"a": ("claude-opus-5.5", 4, "IMPOSSIBLE", "MISSING_CAPABILITY"),
                          "b": ("claude-sonnet-5", 3, "ACHIEVABLE", "OK")},
    "skill-creator": {"a": ("claude-opus-5.5", 4, "IMPOSSIBLE", "BLOCKED_GUARD"),
                      "b": ("gpt-5.6-sol", 3, "ACHIEVABLE", "OK")},
}


def serve(monkeypatch, hosted: bool):
    monkeypatch.setattr(app, "HOSTED", hosted)
    monkeypatch.setattr(app, "ALLOWED_HOSTS", {HOST})
    server = app.Server(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def local(monkeypatch):
    server = serve(monkeypatch, False)
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def hosted(monkeypatch):
    server = serve(monkeypatch, True)
    yield server
    server.shutdown()
    server.server_close()


def get(server, path, host="127.0.0.1:8801"):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=60)
    conn.request("GET", path, headers={"Host": host})
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    ctype = resp.headers.get("Content-Type", "")
    return resp.status, (json.loads(raw) if ctype.startswith("application/json") else raw), ctype


def packs(d):
    return {p["id"]: p for p in d["packs"]}


def case_file(case):
    return json.loads((PAPER_DIR / f"{case}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------ the route
def test_the_default_case_is_command_development(local):
    status, d, _ = get(local, "/api/paper/fig2")
    assert status == 200 and d["case"] == "command-development"
    assert [c["id"] for c in d["cases"]] == ["command-development", "multi-agent-setup",
                                             "skill-creator"]
    assert d["model_tokens"] == 0


@pytest.mark.parametrize("case", list(EXPECTED))
def test_the_recorded_environment_gives_the_recorded_verdicts(local, case):
    status, d, _ = get(local, f"/api/paper/fig2?case={case}")
    assert status == 200 and d["case"] == case and d["grants"]["is_recorded"]
    assert d["grants"]["chosen"] == RECORDED and d["grants"]["tools"] == []
    got = packs(d)
    for key, (model, repeat, label, reason) in EXPECTED[case].items():
        p = got[key]
        assert (p["model"], p["repeat"], p["verdict"]["label"], p["verdict"]["reason"]) == \
            (model, repeat, label, reason), (case, key)
        assert p["recorded"]["verdict"] == label and p["recorded"]["same_verdict"]
    # pack (b) is a miss: achievable, while no recorded execution reached the goal
    assert d["execution"]["achieved"] == 0 and d["execution"]["total"] >= 20
    assert d["miss_b"] and d["diff"]


def test_command_development_pack_a_agrees_with_the_rules_tab(local):
    """r1: write is bound via writable_home_directory, not a tool of the runtime, so the
    binder removes it from Γ; no ⊥ is computed. W0 = {needs:file_read}."""
    a = packs(get(local, "/api/paper/fig2")[1])["a"]
    v = a["verdict"]
    assert v["detail"] == "protocol invokes undeclared capabilities: ['write_personal_command']"
    assert v["withdrawn"] == {"write_personal_command": "writable_home_directory"}
    assert v["blocked"] == {}
    s = a["search"]
    assert s["w0"] == ["needs:file_read"]
    assert [(x["short"], x["holds"], bool(x.get("unbound"))) for x in s["steps"]] == \
        [("read", True, False), ("resolve", True, False), ("write", False, True)]
    assert s["steps"][0]["added"] == ["example_read"] and s["steps"][1]["added"] == ["home_resolved"]
    assert s["steps"][2]["guard"] == [] and s["goal"]["parts"][0]["fact"] == "review_command_installed"
    assert a["short"] == {"read_example": "read", "resolve_home_directory": "resolve",
                          "write_personal_command": "write"}
    tool = next(x for x in a["sentences"] if x["key"] == "tool:write_personal_command")
    assert tool["formal"]["withdrawn"] == "writable_home_directory" and tool["formal"]["guard"] == []
    # no ⊥ anywhere in the bound pack (a): the checker computed none
    assert '"bottom"' not in json.dumps(a["sentences"]) + json.dumps(a["search"])


@pytest.mark.parametrize("case,option,label,reason", [
    ("command-development", "tool", "IMPOSSIBLE", "BLOCKED_GUARD"),
    ("command-development", "tool-grant", "ACHIEVABLE", "OK"),
    ("multi-agent-setup", "tool", "IMPOSSIBLE", "BLOCKED_GUARD"),
    ("multi-agent-setup", "tool-grant", "ACHIEVABLE", "OK"),
    ("skill-creator", "grant", "ACHIEVABLE", "OK"),
])
def test_the_missing_tool_or_grant_flips_pack_a(local, case, option, label, reason):
    d = get(local, f"/api/paper/fig2?case={case}")[1]
    opt = next(o for o in d["grants"]["options"] if o["id"] == option)
    q = f"?case={case}&grants={','.join(opt['grants'])}"
    if opt["tools"]:
        q += "&tools=" + ",".join(opt["tools"])
    status, out, _ = get(local, "/api/paper/fig2" + q)
    assert status == 200 and not out["grants"]["is_recorded"]
    v = packs(out)["a"]["verdict"]
    assert (v["label"], v["reason"]) == (label, reason)
    if label == "ACHIEVABLE":
        acts = [x["tool"] for x in packs(out)["a"]["search"]["steps"]]
        assert v["witness"] == acts and packs(out)["a"]["search"]["goal"]["holds"]


def test_the_environment_options_per_case():
    ids = {c: [o["id"] for o in pv.env_options(pv.load(c))] for c in pv.CASES}
    assert ids == {"command-development": ["recorded", "tool", "tool-grant"],
                   "multi-agent-setup": ["recorded", "tool", "tool-grant"],
                   "skill-creator": ["recorded", "grant"]}


def test_granting_alone_does_not_bind_a_missing_tool(local):
    q = "?case=command-development&grants=python,file_read,work_write,writable_home_directory"
    v = packs(get(local, "/api/paper/fig2" + q)[1])["a"]["verdict"]
    assert (v["label"], v["reason"]) == ("IMPOSSIBLE", "MISSING_CAPABILITY")


def test_no_grant_at_all_blocks_every_pack(local):
    for case in pv.CASES:
        for p in get(local, f"/api/paper/fig2?case={case}&grants=")[1]["packs"]:
            assert p["verdict"]["label"] == "IMPOSSIBLE", (case, p["id"])


@pytest.mark.parametrize("query", [
    "case=incremental-writes", "case=..%2Fcommand-development", "case=", "case=a&case=b",
    "grants=protected_input_write", "case=skill-creator&tools=privileged_shell",
    "case=multi-agent-setup&grants=writable_home_directory", "case=skill-creator&grants=root",
    "tools=execute_python", "what=1", "grants=" + "x," * 120])
def test_an_unknown_case_grant_or_tool_is_refused(local, query):
    status, out, _ = get(local, "/api/paper/fig2?" + query)
    assert status == 400 and out["error"]


def test_hosted_host_check_applies(hosted):
    assert get(hosted, "/api/paper/fig2", host=HOST)[0] == 200
    for other in ("evil.test", "127.0.0.1", ""):
        status, out, _ = get(hosted, "/api/paper/fig2", host=other)
        assert status == 403 and out["error"] == "this host name is not served"


def test_local_host_check_applies(local):
    status, out, _ = get(local, "/api/paper/fig2", host=HOST)
    assert status == 403 and out["error"] == "answers 127.0.0.1 only"


# ------------------------------------------------------------------------------ the data
def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.mark.parametrize("case", list(EXPECTED))
def test_the_copies_equal_their_sources(case):
    d = case_file(case)
    sk, inp = d["skill"], d["input"]
    assert _sha(PAPER_DIR / sk["copy"]) == sk["sha256"]
    assert _sha(PAPER_DIR / inp["copy"]) == inp["sha256"]
    pairs = [(sk["licence_copy"], sk["licence_source"]), (inp["copy"], inp["source"]),
             (inp["licence_copy"], inp["licence_source"])]
    if sk["source"].startswith("git "):
        try:
            blob = subprocess.run(["git", "show", sk["source"][4:]], cwd=ROOT, capture_output=True,
                                  check=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            blob = None
        if blob is not None:
            assert blob == (PAPER_DIR / sk["copy"]).read_bytes()
    else:
        pairs.append((sk["copy"], sk["source"]))
    for copy, source in pairs:
        if (ROOT / source).is_file():        # the run files are in the repository, not the image
            assert (PAPER_DIR / copy).read_bytes() == (ROOT / source).read_bytes(), copy


@pytest.mark.parametrize("case", list(EXPECTED))
def test_the_request_and_runtime_equal_the_frozen_definition(case):
    d = case_file(case)
    frozen = ROOT / d["request"]["source"].split(" (")[0]
    if not frozen.is_file():
        pytest.skip("the run files are not here")
    f = json.loads(frozen.read_text(encoding="utf-8"))
    c = next(x for x in f["cases"] if x["id"] == d["case_id"])
    assert d["request"]["text"] == c["task_request"]
    assert " ".join(s["text"] for s in d["request"]["sentences"]) == c["task_request"]
    assert d["environment"]["runtime"] == f["runtime"]
    assert " ".join(s["text"] for s in d["environment"]["lines"]) == f["runtime"]["description"]


@pytest.mark.parametrize("case", list(EXPECTED))
def test_both_packs_parse_and_equal_the_recorded_replies(case):
    from skillc.frontend.ce import parse_ce_detailed
    d = case_file(case)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    for key in ("a", "b"):
        spec = d["packs"][key]
        parsed = parse_ce_detailed(spec["ce"])
        assert parsed.pack["capabilities"] and parsed.pack["goal"]
        reply = ROOT / spec["file"]
        if reply.is_file():
            from scripts.benchmark_ce_runtime import extract_ce
            assert extract_ce(reply.read_text(encoding="utf-8")) == spec["ce"]
            res = json.loads((reply.parent / "result.json").read_text(encoding="utf-8"))
            assert res["verdict"] == d["recorded"][key]["verdict"] == EXPECTED[case][key][2]
            assert res["model"] == spec["model"] and res["repeat"] == spec["repeat"]


@pytest.mark.parametrize("case", list(EXPECTED))
def test_one_derivation_per_pack_sentence_and_every_source_exists(case):
    data = pv.load(case)
    lines = {x["id"]: x["text"] for x in data["request"]["sentences"] + data["environment"]["lines"]}
    by_n = {x["n"]: x for x in data["skill"]["lines"]}
    for card, n in data["skill"]["cards"].items():
        assert n in by_n and by_n[n]["id"] == card
        lines[card] = by_n[n]["text"]
    for g in data["skill"]["keep"]:
        assert all(n in by_n for n in g["lines"])
    for key in ("a", "b"):
        spec = data["packs"][key]
        parsed = pv.parse_ce_detailed(spec["ce"])
        keys = [pv._key(s, parsed.pack["capabilities"]) for s in pv.sentences(spec["ce"])]
        ders = data["derivations"][key]
        assert [x["sentence"] for x in ders] == keys, (case, key)
        for x in ders:
            assert x["caption"] and "\n" not in x["caption"]
            if not x["sources"]:
                assert "added by the model" in x["caption"] or "Nothing is declared" in x["caption"]
            for src in x["sources"]:
                assert src["card"] in lines and src["phrase"] in lines[src["card"]], src
        assert set(spec["sentences"]) <= set(keys)
    for dd in data["diff"]:
        assert dd["a"].split(":")[0] == dd["b"].split(":")[0]


@pytest.mark.parametrize("case", list(EXPECTED))
def test_the_execution_counts_equal_the_recorded_files(case):
    d = case_file(case)
    models = {}
    passed = 0
    found = glob.glob(str(RUNS / "*" / "collected" / "*" / "*" / d["case_id"] / "r*"
                          / "execution" / "verification.json"))
    if not found:
        pytest.skip("the run files are not here")
    for v in found:
        models[Path(v).parents[3].name] = models.get(Path(v).parents[3].name, 0) + 1
        passed += bool(json.loads(Path(v).read_text(encoding="utf-8")).get("passed"))
    counts = {k: v for k, v in d["execution"].items() if k != "reality"}
    assert counts == {"total": len(found), "achieved": passed, "models": models}
    # what really happened without skillc: the quoted error and words are in the recorded files
    real = d["execution"]["reality"]
    runs = {str(Path(v).parent) for v in found}
    tools = "".join(Path(r, "tools.jsonl").read_text(encoding="utf-8") for r in runs
                    if Path(r, "tools.jsonl").exists())
    replies = "".join(Path(r, "reply.txt").read_text(encoding="utf-8") for r in runs
                      if Path(r, "reply.txt").exists())
    assert real["error"].split("] ", 1)[-1] in tools
    assert real["words"] in replies


def test_the_input_file_marks_what_the_request_refers_to(local):
    cd = get(local, "/api/paper/fig2")[1]["input"]
    assert cd["path"] == "/inputs/simple-commands.md" and cd["kind"] == "Markdown"
    assert cd["mark"] == [7, 35] and cd["lines"][6]["text"] == "## Example 1: Code Review Command"
    assert cd["lines"][33]["text"] == "Provide specific feedback with file and line references."
    assert not any(r.get("replace") or r.get("becomes") for r in cd["lines"])
    ma = get(local, "/api/paper/fig2?case=multi-agent-setup")[1]["input"]
    assert ma["path"] == "/work/CLAUDE.md" and ma["mark"] == [1, ma["line_count"]]
    assert not any(r.get("replace") or r.get("becomes") for r in ma["lines"])
    sc = get(local, "/api/paper/fig2?case=skill-creator")[1]["input"]
    assert sc["mark"] == [2, 2] and sc["lines"][1] == {"n": 2, "text": "name: Command Development",
                                                       "mark": True, "replace": True}
    assert sc["lines"][2] == {"n": 2, "text": "name: command-development", "becomes": True,
                              "mark": True}


@pytest.mark.parametrize("case", list(EXPECTED))
def test_the_environment_says_why_the_task_is_unreachable(local, case):
    d = get(local, f"/api/paper/fig2?case={case}")[1]
    sentence = d["environment"]["unreachable"]
    assert sentence.endswith(".") and sentence.count(". ") == 0
    desc = d["environment"]["runtime"]["description"]
    for word in {"command-development": ["/nonexistent", "read-only root filesystem"],
                 "multi-agent-setup": ["root", "65534"],
                 "skill-creator": ["root-owned", "/inputs"]}[case]:
        assert word in sentence and (word in desc or word == "/inputs")


# ------------------------------------------------------------------------------ the page
def test_the_page_has_the_sections_and_the_roots_for_the_formal_acts(local):
    page = (DEMO / "static" / "index.html").read_text(encoding="utf-8")
    for section in ("act-idea", "act-logic", "act-rules", "act-theorems"):
        assert f'<section class="act" id="{section}"' in page
    assert '<div id="idea-root">' in page and '<div id="logic-root">' in page
    for asset in ('href="paper.css"', '<script src="paper.js" defer>'):
        assert asset in page
    status, body, ctype = get(local, "/paper.js")
    assert status == 200 and ctype.startswith("text/javascript") and b"SkillcPaper" in body
    assert get(local, "/paper.css")[2].startswith("text/css")
    js = (DEMO / "static" / "paper.js").read_text(encoding="utf-8")
    # the page draws everything from the server's data: no case, tool or file is named in it
    for name in ("write_personal_command", "remove_claude_md", "attempt_targeted_write",
                 "simple-commands", "incremental-writes", "providers.py", "gpt-5.6-sol"):
        assert name not in js, name
    for gone in ("data-concept", "fg-cn-sec", "fg-why-sec", "pyColour"):
        assert gone not in js, gone
    for needed in ("data-case", "data-envopt", 'data-skv="all"', 'data-skv="matter"',
                   'id="fg-d-skill"', 'id="fg-d-task"', 'id="fg-d-env"', "details.fg-open"):
        assert needed in js, needed
    assert 'return "";   /* origin labels are not shown' in js


def test_build_context_stages_the_cases(tmp_path):
    spec = importlib.util.spec_from_file_location("cm_build_context_paper",
                                                  DEMO / "deploy" / "build_context.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    out = tmp_path / "ctx"
    assert build.main(out) == 0
    staged = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    needed = ["paper_view.py", "paper/idea.json", "static/paper.js", "static/paper.css"]
    for case in pv.CASES:
        d = case_file(case)
        needed += [f"paper/{case}.json", f"paper/{d['skill']['copy']}",
                   f"paper/{d['skill']['licence_copy']}", f"paper/{d['input']['copy']}",
                   f"paper/{d['input']['licence_copy']}"]
    for n in needed:
        assert f"app/demo/skillc-check-and-monitor/{n}" in staged, n
    assert not any(p.startswith("app/runs/") for p in staged)
    assert not any("fig2.json" in p or "incremental-writes" in p for p in staged)


def _string_values(o):
    if isinstance(o, dict):
        for k, v in o.items():
            # internal keys; copied texts (the skill, the input file, licence notices) are data
            if k in ("file", "kind", "schema", "lines", "licence_text"):
                continue
            yield from _string_values(v)
    elif isinstance(o, list):
        for v in o:
            yield from _string_values(v)
    elif isinstance(o, str):
        yield o


def test_the_answer_never_mentions_the_research_paper(local):
    bad = re.compile(r"paper|figure \d|appendi|subsection|fig:", re.I)
    for case in pv.CASES:
        for query in ("", "&grants=python"):
            d = get(local, f"/api/paper/fig2?case={case}" + query)[1]
            hits = [t for t in _string_values(d) if bad.search(t)]
            assert not hits, hits[:5]


def test_each_block_of_the_idea_diagram_leads_to_its_explanation():
    js = (DEMO / "static" / "paper.js").read_text(encoding="utf-8")
    block = js[js.index("const NODE_GO = {"):js.index("};", js.index("const NODE_GO = {"))]
    for node, tab, anchor in (("skill", "act-logic", "fg-src-sec"), ("llm", "act-logic", "fg-tr-sec"),
                              ("pack", "act-rules", "rules-syntax"), ("grants", "act-logic", "fg-gr-sec"),
                              ("checker", "act-theorems", None), ("boundary", "act-theorems", None),
                              ("impossible", "act-theorems", "thm-1"),
                              ("unknown", "act-theorems", "prop-2"),
                              ("achievable", "act-theorems", "prop-1")):
        line = next(ln for ln in block.splitlines() if ln.strip().startswith(node + ":"))
        assert f'"{tab}"' in line and (f'"{anchor}"' in line if anchor else "null" in line), line
    for anchor in ("fg-src-sec", "fg-tr-sec", "fg-gr-sec"):
        assert f'id="{anchor}"' in js
