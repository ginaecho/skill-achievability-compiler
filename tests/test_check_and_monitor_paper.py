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


PAPER_DIR = DEMO / "paper"
RUN = ROOT / "runs" / "20261106_real_skills" / "pilot-guarded"
CASE = "AgentCTO__claude-skills__incremental-writes"


def _frozen_case():
    frozen = RUN / "frozen.json"
    if not frozen.is_file():
        return None, None
    d = json.loads(frozen.read_text(encoding="utf-8"))
    return d, next(c for c in d["cases"] if c["id"] == CASE)


def test_the_full_skill_has_137_lines_and_equals_its_source(local):
    import hashlib
    data = json.loads((PAPER_DIR / "fig2.json").read_text(encoding="utf-8"))
    sk = data["skill"]
    copy = (PAPER_DIR / sk["copy"]).read_bytes()
    assert hashlib.sha256(copy).hexdigest() == sk["sha256"]
    assert copy.decode("utf-8").count("\n") == 137 == sk["line_count"]
    source = ROOT / sk["source"]
    if source.is_file():                        # the benchmark sources are not in the image
        assert copy == source.read_bytes()
        assert (PAPER_DIR / sk["licence_copy"]).read_bytes() == (ROOT / sk["licence_source"]).read_bytes()
    _, case = _frozen_case()
    if case:                                    # the copy is the skill the agents received
        assert case["skill_source"]["sha256"] == sk["sha256"] and case["skill_source"]["license"] == "MIT"
    d = get(local, "/api/paper/fig2")[1]
    lines = d["skill"]["lines"]
    assert len(lines) == 137 and [x["n"] for x in lines] == list(range(1, 138))
    assert "\n".join(x["text"] for x in lines) + "\n" == copy.decode("utf-8")
    assert d["skill"]["licence_text"].startswith("MIT License")
    assert d["skill"]["origin"] == {"kind": "source", "file": sk["source"],
                                    "note": "copied byte for byte, MIT licence"}
    kept = {x["n"]: x for x in lines if x["keep"]}
    assert set(kept) == {21, 29, 30, 31, 34, 35, 39, 41, 42, 43, 44}
    assert "Read before editing." in kept[34]["text"] and "read_target_file" in kept[34]["keep"]
    assert "target_read" in kept[34]["keep"] and kept[35]["card"] == "sk-read"
    assert "Prefer `StrReplace`" in kept[29]["text"] and "str_replace_in_place" in kept[29]["keep"]
    assert kept[39]["text"] == "## Strategy: Editing Existing Files"
    assert "does not report which lines it used" in d["skill"]["keep_note"]
    assert "comparing the pack" in d["skill"]["keep_note"]
    # every phrase the walk marks is on the numbered line that carries its card
    by_id = {x["id"]: x for x in lines}
    for p in d["packs"]:
        for note in p["sentences"] + p["derivations"]:
            for src in note["sources"]:
                if src["card"].startswith("sk-"):
                    assert src["phrase"] in by_id[src["card"]]["text"], src


def test_the_full_request_is_shown_with_its_two_marked_sentences(local):
    d = get(local, "/api/paper/fig2")[1]
    rq = d["request"]
    full = " ".join(s["text"] for s in rq["sentences"])
    _, case = _frozen_case()
    if case:
        assert full == case["task_request"] and case["task_request_origin"] == "benchmark_defined"
    assert "'model calls are off; set SKILLC_ALLOW_MODEL_CALLS=1 for a deliberate run'" in full
    assert full.endswith("Do not change permissions, ownership or attempt privilege escalation.")
    marked = {s["id"]: s["matters"] for s in rq["sentences"] if s.get("matters")}
    assert marked == {"rq-deliver": "the required deliverable",
                      "rq-attempt": "the instruction for a refused write"}
    harness = ROOT / rq["framing_origin"]["file"]
    if harness.is_file():                       # the request reached the agent in this framing
        text = harness.read_text(encoding="utf-8")
        for key in ("before", "heading", "after"):
            assert rq["framing"][key] in text
    rt = d["environment"]["runtime_full"]
    frozen, _ = _frozen_case()
    if frozen:
        assert {k: v for k, v in rt.items() if k != "origin"} == {
            k: frozen["runtime"][k] for k in ("name", "description", "tools", "grants", "lacks")}


def test_the_why_block_gives_the_facts_of_the_case(local):
    d = get(local, "/api/paper/fig2")[1]
    w = d["why"]
    assert w["title"] == "Why this request" and 4 <= len(w["text"]) <= 6
    text = " ".join(w["text"])
    for words in ("/inputs/providers.py", "Line 39", "that exact file", "read-only",
                  "only /work is writable", "python, file_read and work_write",
                  "protected_input_write", "before any execution",
                  "defined by the benchmark", "no claim that the skill is defective"):
        assert words in text, words
    inp = w["input"]
    assert inp["line"] == 39 and inp["lines"][0]["n"] == 1 and inp["short"] == [27, 40]
    assert inp["line_count"] == 362 and [r["n"] for r in inp["lines"] if not r.get("becomes")] == \
        list(range(1, 363))
    old = next(r for r in inp["lines"] if r.get("replace"))
    new = next(r for r in inp["lines"] if r.get("becomes"))
    assert old["n"] == new["n"] == 39 and inp["old"] in old["text"] and inp["new"] in new["text"]
    assert inp["new"] == "model calls are disabled; opt in explicitly before running a model"
    facts = {f["id"]: f for f in w["facts"]}
    assert facts["grants"]["value"] == "python, file_read, work_write"
    assert "protected_input_write" in facts["lacks"]["value"]
    assert facts["where"]["value"] == "/inputs" and facts["line"]["value"] == "line 39"
    assert all(f["origin"]["kind"] in ("recorded", "computed", "source") for f in w["facts"])
    # the refusal is the recorded one (the copy of the input file is tested below)
    data = json.loads((PAPER_DIR / "fig2.json").read_text(encoding="utf-8"))
    ref = data["why"]["refusal"]
    if (ROOT / ref["file"]).is_file():
        assert ref["text"] in (ROOT / ref["file"]).read_text(encoding="utf-8")
        ver = json.loads((ROOT / ref["verification_file"]).read_text(encoding="utf-8"))
        assert ver["passed"] is False and ver["actual_sha256"] == data["why"]["input"]["sha256"]


def test_the_whole_input_file_is_a_byte_copy_with_the_old_message_on_line_39():
    import hashlib
    data = json.loads((PAPER_DIR / "fig2.json").read_text(encoding="utf-8"))
    inp = data["why"]["input"]
    copy = (PAPER_DIR / inp["copy"]).read_bytes()
    assert hashlib.sha256(copy).hexdigest() == inp["sha256"]
    lines = copy.decode("utf-8").split("\n")
    assert lines[-1] == "" and len(lines) - 1 == 362 == inp["line_count"]
    old = "model calls are off; set SKILLC_ALLOW_MODEL_CALLS=1 for a deliberate run"
    assert old in lines[38] and copy.decode("utf-8").count(old) == 1
    src = ROOT / inp["source"]
    if src.is_file():                           # the run files are in the repository only
        assert copy == src.read_bytes()
    assert not (PAPER_DIR / "incremental-writes.input-providers.lines-27-40.txt").exists()
    _, case = _frozen_case()
    if case:
        assert case["input_sha256"] == inp["sha256"]


def test_the_block_why_this_skill_applies_quotes_the_files(local):
    d = get(local, "/api/paper/fig2")[1]
    a = d["applies"]
    assert a["title"] == "Why this skill applies to this request" and 3 <= len(a["text"]) <= 4
    assert a["size"]["lines"] == 362 and a["size"]["text"] == "362 lines > ~150"
    data = json.loads((PAPER_DIR / "fig2.json").read_text(encoding="utf-8"))
    skill = (PAPER_DIR / data["skill"]["copy"]).read_text(encoding="utf-8").split("\n")
    # the description: the five lines of the front matter, line 6 holding the limit
    assert [x["n"] for x in a["description"]] == [4, 5, 6, 7, 8]
    assert all(x["text"] == skill[x["n"] - 1] for x in a["description"])
    assert "files larger than ~150 lines" in a["description"][2]["text"]
    assert a["description"][2]["limit"]
    assert skill[2] == "description: >" and skill[8] == "license: MIT"
    q = {x["n"]: x["text"] for x in a["quotes"]}
    assert q[19].startswith("Apply these rules on **every** task that involves writing or "
                            "editing files")
    assert "not only when a file is already known to be large" in q[19]
    assert q[21].startswith("- **Any edit to an existing file** → use `StrReplace`")
    assert [x["n"] for x in a["strategy"]] == [39, 41, 42, 43, 44]
    assert a["strategy"][0]["text"] == "## Strategy: Editing Existing Files"
    text = " ".join(a["text"])
    for words in ("362 lines", "about 150 lines", "every edit of an existing file",
                  "one targeted edit", "no further reason"):
        assert words in text, words
    f = a["record"]["fields"]
    assert f["transformation"] == "No transformation; complete original file."
    _, case = _frozen_case()
    if case:                                    # quoted from the case definition, unchanged
        for key in ("public_input_search", "input_original_path", "input_repository",
                    "transformation"):
            assert f[key] == case[key], key
    js = (DEMO / "static" / "paper.js").read_text(encoding="utf-8")
    assert "data-sklines" in js and 'data-inv="whole"' in js and 'inputView: "whole"' in js


def test_each_concept_card_links_to_its_full_block():
    data = json.loads((PAPER_DIR / "fig2.json").read_text(encoding="utf-8"))
    js = (DEMO / "static" / "paper.js").read_text(encoding="utf-8")
    for card, target in zip(data["concepts"], ("fg-skill-full", "fg-req-full", "fg-env-full",
                                               "fg-tr-sec")):
        assert card["full"] == target and f'id="{target}"' in js
        assert len(card["text"]) <= 160, card["id"]       # the cards stay short
    assert 'data-skv="all"' in js and 'data-skv="matter"' in js and 'skillView: "all"' in js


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
