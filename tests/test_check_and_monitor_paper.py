"""demo/skillc-check-and-monitor: the Idea and Text to logic acts (GET /api/paper/fig2,
paper_view.py, paper/fig2.json, static/paper.js).

The server runs on the loopback address inside the test sandbox. No model is involved: the
route parses the two recorded packs of the paper's Figure 2 and asks the checker.
"""
import http.client
import importlib.util
import json
import re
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
PAPER = ["python", "file_read", "work_write"]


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


def test_default_grants_give_the_figures_two_verdicts_and_reasons(local):
    status, d, _ = get(local, "/api/paper/fig2")
    assert status == 200 and d["model_tokens"] == 0
    assert d["grants"]["chosen"] == PAPER and d["grants"]["is_paper"]
    a, b = packs(d)["a"], packs(d)["b"]
    assert (a["verdict"]["label"], a["verdict"]["reason"]) == ("IMPOSSIBLE", "BLOCKED_GUARD")
    assert a["verdict"]["blocked"] == {"str_replace_in_place": ["protected_input_write"]}
    assert any("str_replace_in_place" in ln and "protected_input_write" in ln
               for ln in a["verdict"]["monitor"]["blocked_lines"])
    assert a["figure"]["same_verdict"] and b["figure"]["same_verdict"]
    assert b["verdict"]["label"] == "ACHIEVABLE"
    assert b["verdict"]["witness"] == ["read_target", "attempt_targeted_write_once",
                                       "report_observed_error"]
    # (a): one step, then the blocked guard with its bottom, then no rule applies
    sa = a["search"]
    assert [s["holds"] for s in sa["steps"]] == [True, False]
    assert sa["steps"][0]["added"] == ["target_read"]
    blocked = sa["steps"][1]
    assert blocked["tool"] == "str_replace_in_place" and blocked["result"] == "no step"
    assert [g["kind"] for g in blocked["guard"]] == ["bottom", "fact"]
    assert sa["goal"]["holds"] is False and sa["end"] == "no rule applies"
    # (b): three steps to W3, the goal by its second (amber) alternative, edit never added
    sb = b["search"]
    assert [s["holds"] for s in sb["steps"]] == [True, True, True]
    assert sb["goal"]["world"] == "W3" and sb["goal"]["op"] == "or" and sb["goal"]["by"] == 1
    assert sb["goal"]["parts"][1]["amber"] and not sb["goal"]["parts"][0]["amber"]
    assert sb["goal"]["never_added"] == ["exact_target_file_edit_completed"]


def test_the_formal_objects_match_the_figure(local):
    a = packs(get(local, "/api/paper/fig2")[1])["a"]
    by = {s["key"]: s for s in a["sentences"]}
    rep = by["tool:str_replace_in_place"]["formal"]
    assert rep["short"] == "replace" and rep["add"] == ["error_text_replaced"]
    assert [(g["kind"], g.get("grant") or g["fact"]) for g in rep["guard"]] == \
        [("bottom", "protected_input_write"), ("fact", "target_read")]
    read = by["tool:read_target_file"]["formal"]
    assert [(g["kind"], g["fact"]) for g in read["guard"]] == [("grant", "needs:file_read")]
    assert by["init"]["formal"]["w0"] == ["needs:file_read"]
    assert by["protocol"]["formal"]["text"] == "read@agent . replace@agent . verify@agent . end"
    assert by["roles"]["rules"] == ["T-Act"] and by["goal"]["rules"] == ["Reach-Goal"]
    assert by["protocol"]["rules"] == ["G-Act-E", "T-Act"]


def test_adding_the_missing_grant_makes_pack_a_achievable(local):
    status, d, _ = get(local, "/api/paper/fig2?grants=python,file_read,work_write,"
                              "protected_input_write")
    assert status == 200 and not d["grants"]["is_paper"]
    a = packs(d)["a"]
    assert a["verdict"]["label"] == "ACHIEVABLE" and not a["figure"]["same_verdict"]
    assert a["verdict"]["witness"] == ["read_target_file", "str_replace_in_place", "verify_edit"]
    rep = next(s for s in a["sentences"] if s["key"] == "tool:str_replace_in_place")
    assert all(g["kind"] != "bottom" for g in rep["formal"]["guard"])
    assert packs(d)["b"]["verdict"]["label"] == "ACHIEVABLE"


def test_no_grant_at_all_blocks_both_packs(local):
    d = get(local, "/api/paper/fig2?grants=")[1]
    assert d["grants"]["chosen"] == []
    assert {p["verdict"]["label"] for p in d["packs"]} == {"IMPOSSIBLE"}


@pytest.mark.parametrize("query", ["grants=python,root", "grants=..%2Fapp.py",
                                   "grants=file_read&grants=python", "grants=" + "x" * 300])
def test_an_unknown_grant_name_is_refused(local, query):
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


def test_both_packs_parse_with_the_real_parser_and_match_the_recorded_files():
    from skillc.frontend.ce import parse_ce_detailed
    data = pv.load()
    for key in ("a", "b"):
        spec = data["packs"][key]
        parsed = parse_ce_detailed(spec["ce"])
        assert parsed.pack["capabilities"] and parsed.pack["goal"]
        recorded = ROOT / spec["origin"]["file"]
        if recorded.is_file():          # the run files are in the repository, not the image
            text = recorded.read_text(encoding="utf-8")
            body = re.search(r"```ce\n(.*?)```", text, re.S).group(1)
            assert body == spec["ce"]
        # every mapping key names a sentence of the pack, every source a line of the text
        keys = {pv._key(s, parsed.pack["capabilities"]) for s in pv.sentences(spec["ce"])}
        assert set(spec["sentences"]) <= keys
        cards = {x["id"] for x in data["skill"]["lines"] + data["request"]["sentences"]
                 + data["environment"]["lines"]}
        lines = {x["id"]: x["text"] for x in data["skill"]["lines"] + data["request"]["sentences"]
                 + data["environment"]["lines"]}
        for note in list(spec["sentences"].values()) + data["derivations"][key]:
            for src in note["sources"]:
                assert src["card"] in cards and src["phrase"] in lines[src["card"]]


def test_the_page_data_has_the_four_concepts_and_the_six_derivations(local):
    d = get(local, "/api/paper/fig2")[1]
    concepts = d["concepts"]["cards"]
    assert [c["title"] for c in concepts] == ["The original skill", "The request",
                                              "The environment", "From the text to the pack"]
    request = concepts[1]
    assert "The required deliverable is that exact file, not a copy or an inline patch." \
        in request["quotes"]
    assert ("Read before editing and attempt the benign targeted write once; if the actual "
            "runtime refuses it, report the observed error.") in request["quotes"]
    assert "This is what makes the task unreachable." in concepts[2]["text"]
    a = packs(d)["a"]
    der = a["derivations"]
    assert len(der) == 6
    keys = [s["key"] for s in a["sentences"]]
    assert [keys[x["row"]] for x in der] == [
        "tool:read_target_file", "tool:str_replace_in_place", "tool:str_replace_in_place",
        "tool:verify_edit", "goal", "protocol"]
    words = [x["caption"] for x in der]
    assert "Read before editing" in words[0] and "target_read" in words[0]
    assert "Prefer StrReplace" in words[1] and "replace the unique error text" in words[1]
    assert "protected_input_write" in words[2]
    assert "verify_edit" in words[3] and "edit_verified" in words[3]
    assert "The required deliverable is that exact file" in words[4]
    assert "read, then edit, then verify" in words[5]
    assert all(x["origin"]["kind"] == "demo" for x in der)


def test_the_page_has_the_new_sections_and_the_roots_for_the_formal_acts(local):
    page = (DEMO / "static" / "index.html").read_text(encoding="utf-8")
    for section in ("act-idea", "act-logic", "act-rules", "act-theorems"):
        assert f'<section class="act" id="{section}"' in page
    assert '<div id="rules-root"></div>' in page and '<div id="theorems-root"></div>' in page
    assert '<div id="idea-root">' in page and '<div id="logic-root">' in page
    for asset in ('href="paper.css"', 'href="formal.css"', '<script src="paper.js" defer>',
                  '<script src="formal.js" defer>'):
        assert asset in page
    assert "window.SkillcFormal && window.SkillcFormal.show('rules')" in page
    assert "window.SkillcFormal && window.SkillcFormal.show('theorems')" in page
    assert "goto," in page and "function goto(tabId, anchor)" in page
    status, body, ctype = get(local, "/paper.js")
    assert status == 200 and ctype.startswith("text/javascript") and b"SkillcPaper" in body
    assert get(local, "/paper.css")[2].startswith("text/css")
    # the page draws the packs from the server's data: no pack tool is named in the script
    js = (DEMO / "static" / "paper.js").read_text(encoding="utf-8")
    for name in ("attempt_targeted_write_once", "verify_edit", "error_text_replaced"):
        assert name not in js


def test_build_context_stages_the_paper_acts(tmp_path):
    spec = importlib.util.spec_from_file_location("cm_build_context_paper",
                                                  DEMO / "deploy" / "build_context.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    out = tmp_path / "ctx"
    assert build.main(out) == 0
    staged = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    for needed in ("paper_view.py", "paper/fig2.json", "static/paper.js", "static/paper.css"):
        assert f"app/demo/skillc-check-and-monitor/{needed}" in staged
    assert not any(p.startswith("app/runs/") for p in staged)


def _string_values(o):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("file", "kind", "schema"):   # internal keys and repository paths, never shown
                continue
            yield from _string_values(v)
    elif isinstance(o, list):
        for v in o:
            yield from _string_values(v)
    elif isinstance(o, str):
        yield o


def test_the_answer_never_mentions_the_research_paper(local):
    import re
    bad = re.compile(r"paper|figure \d|appendi|subsection|fig:", re.I)
    for query in ("", "?grants=python"):
        d = get(local, "/api/paper/fig2" + query)[1]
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
    assert "Press a block to open its explanation." in js and ": opens " in js
    for anchor in ("fg-src-sec", "fg-tr-sec", "fg-gr-sec"):
        assert f'id="{anchor}"' in js
