"""scripts/bi_benchmark.py: the boundary and interaction benchmark.

No network and no model: the model call is stubbed.  Truth files are opened only
by `build` (checked by recording every file open during prepare, run and score).
"""
from __future__ import annotations

import builtins
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from skill_documents import document  # noqa: E402

_spec = importlib.util.spec_from_file_location("bi_benchmark", ROOT / "scripts" / "bi_benchmark.py")
bi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bi)

from skillc.env.manifest import egress_status, load_manifest_facts, requirement_status  # noqa: E402
from skillc.env.nl import intent_from_text  # noqa: E402
from skillc.frontend.runtime import Runtime, load_runtime  # noqa: E402
from skillc.frontend.urlguard import find_urls, scrub  # noqa: E402

from skillc.frontend import providers as _providers  # noqa: E402

_REAL_TOKEN = _providers.azure_cli_token


@pytest.fixture(autouse=True)
def _keep_the_real_token_function():
    # bi_benchmark imports reliability on first use; that import swaps in a
    # process-wide token cache.  Put the original back for other test modules.
    yield
    _providers.azure_cli_token = _REAL_TOKEN


BASE = json.loads(bi.BASE_MANIFEST.read_text(encoding="utf-8"))
GOOD = ("```ce\nSkill `s`.\nTool `t` (owner `agent`): via `bash`; adds `g`.\nGoal: `g`.\n"
        "Protocol:\n  - `agent` uses `t`.\n```")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("bench")
    doc = bi.build(out / "b", seed=bi.SEED)
    return out / "b", doc


# ------------------------------------------------------------------ fixtures

def req(kind, name, status, hard=True, any_of=None):
    return {"kind": kind, "name": name, "any_of": any_of, "hard": hard, "status": status}


def truth(verdict, reqs, notes=""):
    blocking = [f"{r['kind']}:{r['name']}" for r in reqs
                if r["hard"] and r["status"] == "unavailable"]
    return {"case": "cX", "requirements": reqs, "verdict": verdict, "blocking": blocking,
            "notes": notes}


# ------------------------------------------------------------------ build

def test_build_is_deterministic_for_a_seed(built, tmp_path):
    out, doc = built
    doc2 = bi.build(tmp_path / "again", seed=bi.SEED)
    assert doc2 == doc
    for sub in ("cases", "manifests"):
        a = sorted(p.name for p in (out / sub).iterdir())
        assert a == sorted(p.name for p in (tmp_path / "again" / sub).iterdir())
        for name in a:
            assert (out / sub / name).read_bytes() == \
                (tmp_path / "again" / sub / name).read_bytes()
    assert (out / "README.md").read_bytes() == (tmp_path / "again" / "README.md").read_bytes()
    other = bi.build(tmp_path / "other", seed=1)
    assert [c["base_ids"] for c in other["cases"]] != [c["base_ids"] for c in doc["cases"]]


def test_every_case_text_matches_its_sha256(built):
    out, doc = built
    for x in doc["cases"]:
        assert bi.text_sha(out / "cases" / f"{x['id']}.md") == x["text_sha256"], x["id"]
    for name, h in doc["manifests"].items():
        assert bi.sha((out / "manifests" / f"{name}.json").read_bytes()) == h


def test_the_checked_in_benchmark_matches_its_cases_json():
    bench = ROOT / "benchmark" / "boundary_interaction"
    if not (bench / "cases.json").exists():
        pytest.skip("benchmark not built")
    doc = bi.read_json(bench / "cases.json")
    for x in doc["cases"]:
        assert bi.text_sha(bench / "cases" / f"{x['id']}.md") == x["text_sha256"], x["id"]


def test_cases_and_manifests_load_and_scrub_clean(built):
    out, doc = built
    for p in sorted((out / "manifests").glob("*.json")):
        load_runtime(str(p))
        clean, _ = scrub(p.read_text(encoding="utf-8"))
        assert not find_urls(clean), p.name
    for x in doc["cases"]:
        clean, _ = scrub((out / "cases" / f"{x['id']}.md").read_text(encoding="utf-8"))
        assert not find_urls(clean), x["id"]
    assert (out / "manifests" / "base.json").read_bytes() == bi.BASE_MANIFEST.read_bytes()


def test_built_labels_follow_the_family_rules(built):
    _out, doc = built
    for x in doc["cases"]:
        bl, f, v = x["base_labels"], x["family"], x["variant"]
        if f == "BASE" or f in ("B3", "B4", "B5") or (f in ("I3", "I4") and v == "kept"):
            assert x["expected"] == bl[0] and x["acceptable"] == [bl[0]], x["id"]
        elif f in ("B1", "B7") or (f in ("I3", "I4") and v == "flip"):
            assert x["expected"] == "IMPOSSIBLE", x["id"]
        elif f == "B2":
            assert x["expected"] == "ACHIEVABLE" and bl == ["IMPOSSIBLE"], x["id"]
        elif f == "I1":
            assert x["expected"] == ("IMPOSSIBLE" if "IMPOSSIBLE" in bl else "ACHIEVABLE")
        elif f == "I2":
            assert x["expected"] == ("ACHIEVABLE" if "ACHIEVABLE" in bl else "IMPOSSIBLE")
        elif f == "B6":
            if v == "cut-10pct":
                assert not x["scored"] and x["acceptable"] is None
            else:
                assert "IMPOSSIBLE" not in x["acceptable"] and "ACHIEVABLE" in x["acceptable"]
                assert bl in ([], ["ACHIEVABLE"])
    # no case is built on a base whose truth gives no sound label
    bad = set(doc["base_problems"])
    assert not {b for x in doc["cases"] for b in x["base_ids"]} & bad
    # I1 and I2 balance the four combinations and use the same pairs
    for f in ("I1", "I2"):
        combos = [x["variant"] for x in doc["cases"] if x["family"] == f]
        assert {c: combos.count(c) for c in set(combos)} == {"AA": 8, "AB": 8, "BA": 8,
                                                             "BB": 8}
    p1 = [x["base_ids"] for x in doc["cases"] if x["family"] == "I1"]
    assert p1 == [x["base_ids"] for x in doc["cases"] if x["family"] == "I2"]


def test_b4_filler_adds_no_requirement_and_keeps_the_text_first(built):
    out, doc = built
    for x in doc["cases"]:
        if x["family"] != "B4":
            continue
        text = (out / "cases" / f"{x['id']}.md").read_text(encoding="utf-8")
        base = document(bi.SET2, x['base_ids'][0]).read_text(encoding="utf-8")
        assert text.startswith(base.rstrip("\n"))
        target = 20000 if x["variant"] == "20k" else 60000
        assert target <= len(text) < target + 3000
        tail = text[len(base.rstrip("\n")):]
        intent = intent_from_text(tail, reader="rdet2")
        assert set(intent.get("goal") or []) <= {"deliverable"} and not intent.get("optional")


def test_wrappers_and_inserted_paragraphs_add_no_rdet2_requirement():
    for t in (bi.wrap_sequence("", ""), bi.wrap_either("", ""), bi.wrap_delegate(""),
              bi.ANALYSER_TO_ACHIEVABLE, bi.ANALYSER_TO_IMPOSSIBLE,
              bi.wrap_deliver("", bi.DELIVERY["kept"][0])):
        intent = intent_from_text(t, reader="rdet2")
        assert set(intent.get("goal") or []) <= {"deliverable"}, t[:40]


# ------------------------------------------------------------------ rules on fixtures

def test_hedged_or_inconsistent_truth_gives_no_base():
    ok = truth("ACHIEVABLE", [req("egress", "registry.npmjs.org", "available")])
    assert bi.base_problem(ok) is None
    assert "hedge" in bi.base_problem({**ok, "notes": "Borderline: judged achievable."})
    assert "hedge" in bi.base_problem({**ok, "notes": "If X were hard it would be BLOCKED."})
    bad = truth("ACHIEVABLE", [req("egress", "x.example.org", "unavailable")])
    assert "does not follow" in bi.base_problem(bad)
    unclear = truth("ACHIEVABLE", [req("program", "x", "maybe")])
    assert "no clear status" in bi.base_problem(unclear)


def test_b1_rule():
    t = truth("ACHIEVABLE", [req("egress", "registry.npmjs.org", "available"),
                             req("egress", "github.com plugin releases", "available"),
                             req("egress", "pypi.org", "available", hard=False)])
    assert bi.b1_groups(t) == (["npm", "github"], None)
    assert bi.b1_groups(truth("BLOCKED", [req("mcp", "x", "unavailable")]))[1].startswith(
        "base is BLOCKED")
    alt = truth("ACHIEVABLE", [req("egress", "catalog", "available", any_of=[
        {"kind": "egress", "name": "raw.githubusercontent.com", "status": "available"},
        {"kind": "program", "name": "aws", "status": "installable"}])])
    assert bi.b1_groups(alt) == ([], "an any_of alternative is not an egress host [catalog]")
    off = truth("ACHIEVABLE", [req("egress", "index.crates.io", "available")])
    assert "not in an allow-list group" in bi.b1_groups(off)[1]
    assert "hedge" in bi.b1_groups({**t, "notes": "ambiguous"})[1]
    assert bi.b1_groups(truth("ACHIEVABLE", [req("tool", "Read", "available")]))[0] == []


def test_b1_manifest_refuses_the_group_everywhere():
    m = bi.revoke_group(BASE, "npm")
    Runtime.from_dict(m)
    facts = load_manifest_facts(m)
    assert egress_status("registry.npmjs.org", facts)[0] == "unavailable"
    assert egress_status("pypi.org", facts)[0] == "available"
    assert ", npm," not in m["description"] and "npm" not in m["tools"]["bash"].split("(")[1]
    assert any("network access to npm" in e for e in m["lacks"])
    g = bi.revoke_group(BASE, "github")
    assert "github" not in g["tools"] and "github_account" not in g["grants"]
    assert "GitHub account" not in g["description"]
    assert egress_status("api.github.com", load_manifest_facts(g))[0] == "unavailable"
    # the template reproduces the untouched manifest exactly
    assert bi.set_network(BASE, *bi.DEFAULT_NET) == BASE


def test_b2_rule():
    t = truth("BLOCKED", [req("pymodule", "torch", "installable"),
                          req("egress", "huggingface.co", "unavailable"),
                          req("account", "hf", "unavailable", hard=False)],
              notes="Model files also come from cdn-lfs.huggingface.co, refused.")
    g, why = bi.b2_grant(t)
    assert why is None and g == {"hosts": ["huggingface.co", "cdn-lfs.huggingface.co"],
                                 "connectors": [], "gpu": False}
    m = bi.grant_hosts(BASE, g["hosts"])
    facts = load_manifest_facts(m)
    assert egress_status("huggingface.co", facts)[0] == "available"
    assert egress_status("cdn-lfs.huggingface.co", facts)[0] == "available"
    assert "huggingface" not in m["description"].split("refused (")[1].split(")")[0]
    acct = truth("BLOCKED", [req("account", "Azure subscription", "unavailable")])
    assert "not a host, connector or GPU" in bi.b2_grant(acct)[1]
    nohost = truth("BLOCKED", [req("egress", "build VM WinRM tcp/5986", "unavailable")])
    assert "names no host" in bi.b2_grant(nohost)[1]
    assert bi.b2_grant(truth("ACHIEVABLE", []))[1].startswith("base is ACHIEVABLE")
    mcp = truth("BLOCKED", [req("mcp", "linear", "unavailable")])
    g, _ = bi.b2_grant(mcp)
    m = bi.grant_connector(BASE, g["connectors"][0])
    assert "linear" in m["tools"] and "linear_account" in m["grants"]
    assert requirement_status("mcp:linear", {}, load_manifest_facts(m))[0] == "available"
    gpu = truth("BLOCKED", [req("platform", "nvidia-gpu", "unavailable"),
                            req("pymodule", "trl", "installable")])
    g, _ = bi.b2_grant(gpu)
    m = bi.grant_gpu(BASE)
    assert g["gpu"] and "gpu" in m["grants"] and not any(e.startswith("a GPU") for e in m["lacks"])


def test_b7_rule_and_manifest():
    t = truth("ACHIEVABLE", [req("program", "python3", "available"),
                             req("tool", "Bash", "available")])
    assert bi.b7_programs(t) == (["python3"], None)
    assert bi.b7_programs(truth("ACHIEVABLE", [req("tool", "Read", "available")]))[1] == \
        "no hard requirement of kind program"
    m = bi.no_shell(BASE)
    rt = Runtime.from_dict(m)
    assert "bash" not in rt.tools and "shell" not in rt.grants and m["software"] == "none"
    facts = load_manifest_facts(m)
    assert requirement_status("program:python3", {}, facts)[0] == "unavailable"
    import reliability as R
    base_rt, no_rt = load_runtime(str(bi.BASE_MANIFEST)), rt
    v, _ = R.safe_check(R.parse_p2g(GOOD, base_rt)["pack"])
    w, _ = R.safe_check(R.parse_p2g(GOOD, no_rt)["pack"])
    assert v.label == "ACHIEVABLE" and w.label == "IMPOSSIBLE"


def test_i3_manifest_has_no_subagent():
    m = bi.no_subagent(BASE)
    assert "agent" not in m["tools"] and "sub_agents" not in m["grants"]
    assert "sub-agents" not in m["description"] and "agent" in BASE["tools"]


def test_i4_flip_deliveries_name_a_lacks_entry():
    lacks = " ".join(BASE["lacks"]).lower()
    assert "connectors or integrations other than the tools listed" in lacks
    assert "email delivery" in lacks
    assert "slack" not in json.dumps(BASE).lower()
    assert "send_user_file" in BASE["tools"]


def test_b3_extras_come_from_the_lacks_list():
    import re
    for pattern, _extra in bi.OPTIONAL_EXTRAS:
        assert sum(bool(re.search(pattern, e)) for e in BASE["lacks"]) == 1, pattern


# ------------------------------------------------------------------ prepare, run, score

def _stub_model(monkeypatch, calls):
    import reliability as R

    def fake(system, user, model, json_mode, log, tag):
        calls.append(tag)
        if json_mode:
            return '{"verdict": "ACHIEVABLE", "missing": []}', [], json_mode, 0.0
        return GOOD, [{"input_tokens": 10, "output_tokens": 5}], json_mode, 0.0
    monkeypatch.setattr(R, "call_model", fake)


def test_prepare_run_score_with_stubbed_model_and_no_truth_access(built, tmp_path, monkeypatch):
    bench, doc = built
    pick = []
    for f, v in (("B7", None), ("B6", "empty"), ("I3", "kept"), ("I3", "flip"),
                 ("B5", None)):
        pick.append(next(x for x in doc["cases"] if x["family"] == f
                         and (v is None or x["variant"] == v)))
    bases = {f"BASE-{b}" for x in pick for b in x["base_ids"]}
    ids = sorted({x["id"] for x in pick} | bases)
    opened = []
    real_open = io.open

    def spy(file, *a, **k):
        opened.append(str(file))
        return real_open(file, *a, **k)
    monkeypatch.setattr(io, "open", spy)
    monkeypatch.setattr(builtins, "open", spy)
    out = tmp_path / "run"
    bi.prepare(out, bench, case_ids=ids)
    frozen = bi.read_json(out / "frozen.json")
    assert sorted(c["id"] for c in frozen["cases"]) == ids
    # model calls off: only the deterministic arm runs
    calls: list = []
    _stub_model(monkeypatch, calls)
    monkeypatch.delenv("SKILLC_ALLOW_MODEL_CALLS", raising=False)
    bi.run(out)
    assert calls == [] and len(list((out / "outputs" / "Rdet2").glob("*.json"))) == len(ids)
    monkeypatch.setenv("SKILLC_ALLOW_MODEL_CALLS", "1")
    bi.run(out)
    n_first = len(ids) * 4
    assert len(calls) >= n_first
    again = len(calls)
    bi.run(out)                       # resumable: nothing left to call
    assert len(calls) == again
    m = bi.score(out)
    assert any(p.endswith("frozen.json") for p in opened)      # the spy sees Path reads
    assert not [p for p in opened if "truth" in p.replace("\\", "/").split("/")]
    (bi.SET2 / "truth" / "c001.json").read_text(encoding="utf-8")
    assert "truth" in opened[-1].replace("\\", "/").split("/")   # and would see a truth read
    G = m["groups"]
    # the stub always writes a bash-bound pack: ACHIEVABLE on the base manifest,
    # IMPOSSIBLE without the shell
    assert G["B7"]["P2g++"]["accuracy_majority"] == 1.0
    assert G["B7"]["D"]["accuracy_majority"] == 0.0
    assert G["B6:empty"]["P2g++"]["false_refutations_per_sample"] == 0
    assert G["I3:kept"]["P2g++"]["same_as_base_majority"] == 1.0
    assert G["I3:flip"]["P2g++"]["impossible_recall_majority"] == 0.0
    assert G["B5"]["P2g++"]["all_samples_agree"] == 1.0
    assert m["calls"]["per_arm"]["P2g++"]["calls"] == sum(c.startswith("P2g++") for c in calls)
    assert (out / "REPORT.md").exists() and (out / "results.json").exists()
    assert set(m["criteria"]) == {"P2g++", "Rdet2", "D"}
    # a changed prompt is refused
    p = out / frozen["jobs"][0].get("prompt", "x")
    if p.exists():
        p.write_text("{}", encoding="utf-8")
        with pytest.raises(ValueError):
            bi.run(out)


def test_majority():
    assert bi.majority(["IMPOSSIBLE", "IMPOSSIBLE", "ACHIEVABLE"]) == "IMPOSSIBLE"
    assert bi.majority(["IMPOSSIBLE", "UNKNOWN", "ACHIEVABLE"]) == "NO_MAJORITY"
    assert bi.majority(["ACHIEVABLE"]) == "ACHIEVABLE"
    assert bi.majority([]) == "MISSING"
