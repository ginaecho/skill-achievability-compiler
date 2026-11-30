"""scripts/ce_input.py end to end on 3 documents with the model replaced by a stub."""
from __future__ import annotations

import builtins
import io
import json
import threading

import pytest

from scripts import ce_input as CI
from scripts import reliability as R
from skillc.frontend import providers

# Importing reliability swaps in a process-wide token cache; undo it so other test
# modules (test_llm_providers) see the original function.
providers.azure_cli_token = R._ORIG_TOKEN

CE_OK = "Skill `s`.\nGoal: true.\nProtocol: none.\n"


def _doc_of(user: str) -> str:
    assert user.startswith(CI.USER_PREFIX) and user.endswith(CI.USER_SUFFIX)
    return user[len(CI.USER_PREFIX):-len(CI.USER_SUFFIX)]


def _drop_first_span(doc: str) -> str:
    fm = CI.frontmatter(doc) or ""
    span = CI.code_parts(doc)[1][0]
    body = doc[len(fm):]
    return fm + body.replace(span, "", 1)


@pytest.fixture
def stub(monkeypatch):
    state = {"n": 0, "models": set(), "rewrites": 0, "drop_case_text": None}
    lock = threading.Lock()

    def fake(system, user, model, timeout, json_mode=True, image=None):
        providers._record_usage({"input_tokens": 100, "output_tokens": 20})
        with lock:
            state["models"].add(model)
            if system in (CI.S_SYSTEM, CI.Q_SYSTEM):
                state["rewrites"] += 1
                doc = _doc_of(user)
                if system == CI.Q_SYSTEM and doc == state["drop_case_text"]:
                    return _drop_first_span(doc)
                return doc
            state["n"] += 1
            return "I cannot do that." if state["n"] % 4 == 0 else CE_OK

    monkeypatch.setattr(providers, "azure_openai_complete", fake)
    return state


def _watch_opens(monkeypatch):
    seen = []
    real = builtins.open

    def rec(file, *a, **k):
        seen.append(str(file))
        return real(file, *a, **k)

    monkeypatch.setattr(builtins, "open", rec)
    monkeypatch.setattr(io, "open", rec)
    return seen


def test_pipeline_on_three_documents(tmp_path, stub, monkeypatch):
    out = tmp_path / "ce"
    with monkeypatch.context() as m:
        seen = _watch_opens(m)
        CI.prepare(out, CI.SET2, limit=3)
        frozen = CI.frozen_of(out)
        cases = frozen["cases"]
        # Q of the first document that has an inline code span drops that span
        for c in cases:
            t = (out / "sets" / "P" / "cases" / f"{c}.md").read_text(encoding="utf-8")
            if CI.code_parts(t)[1]:
                stub["drop_case_text"], dropped = t, c
                break
        assert CI.rewrite(out, workers=2) == 0
    opened = [p for p in seen if "truth" in p.replace("\\", "/").split("/")]
    assert opened == [], opened
    assert stub["rewrites"] == 6 and stub["models"] == {"gpt-5.4"}
    for arm in ("P", "S", "Q"):
        meta = json.loads((out / "sets" / arm / "cases.json").read_text(encoding="utf-8"))
        assert [c["case"] for c in meta["cases"]] == cases
        for c in meta["cases"]:
            assert R.text_sha(out / "sets" / arm / "cases" / f"{c['case']}.md") == c["sha256"]
    assert set(frozen["rewrite"]["system_sha256"]) == {"S", "Q"}

    CI.check(out)
    pres = json.loads((out / "preservation.json").read_text(encoding="utf-8"))
    assert pres["cases"][dropped]["Q"]["pass"] is False
    assert any("inline code span" in r for r in pres["cases"][dropped]["Q"]["reasons"])
    assert all(pres["cases"][c]["S"]["pass"] for c in cases)
    key = json.loads((out / "judge" / "key.json").read_text(encoding="utf-8"))["items"]
    assert len(key) == 6 and (out / "judge" / "README.md").exists()
    item = json.loads((out / "judge" / "items" / f"{next(iter(key))}.json")
                      .read_text(encoding="utf-8"))
    assert {"text_a", "text_b", "question"} <= set(item) and "arm" not in item

    CI.compact(out)
    assert stub["models"] == {"gpt-5.4", "grok-4.3"}
    for arm in ("P", "S", "Q"):
        for model in ("gpt-5.4", "grok-4.3"):
            f = json.loads((out / "compact" / arm / model / "frozen.json")
                           .read_text(encoding="utf-8"))
            assert set(f["arms"]) == {"P2g++", "Rdet2"}
            assert f["arms"]["P2g++"]["samples"] == 5 and f["arms"]["P2g++"]["model"] == model

    # judge verdicts (hand-written): every item passes except one
    verdicts = {k: {"answer": "yes", "differences": []} for k in key}
    verdicts[next(iter(key))]["answer"] = "no"
    (out / "judge" / "verdicts.json").write_text(json.dumps({"items": verdicts}),
                                                 encoding="utf-8")
    m = CI.score(out)
    assert (out / "REPORT.md").exists() and (out / "metrics.json").exists()
    for model in ("gpt-5.4", "grok-4.3"):
        for arm in ("P", "S", "Q"):
            c = m["cells"][model][arm]
            for k in ("valid_first", "valid_after_retries", "pooled", "majority",
                      "majority_correct", "unanimous", "agreement", "per_document"):
                assert k in c
            assert c["replies"] == 15 and c["valid_final"] == 15
            assert c["valid_first"] < 15         # the stub fails every 4th first reply
            assert c["agreement"]["fleiss_kappa"] is not None or c["unanimous"] == 3
            for k in ("accuracy_decided", "blocked_recall", "false_refutations"):
                assert k in c["pooled"] and k in c["majority"]
            assert c["per_document"]["input_tokens"] > 0
        assert set(m["paired"][model]) == {"all", "preserved", "preserved_and_judged"}
        for sub in m["paired"][model].values():
            assert set(sub) == {"unanimous", "majority_correct"}
            for t in sub.values():
                assert set(t) == {"S_vs_P", "Q_vs_P", "S_vs_Q"}
    assert m["subsets"]["all"] == 3 and m["subsets"]["preserved"] == 2
    assert m["subsets"]["preserved_and_judged"] <= 2
    assert set(m["rdet2"]) == {"P", "S", "Q"}
    assert m["rewrite_usage"]["S"]["calls"] == 3


def test_preservation_check_catches_dropped_code():
    orig = ("---\nname: x\n---\n# T\n\nRun `make build` then:\n\n```bash\nnpm test\n```\n")
    assert CI.preservation(orig, orig)["pass"]
    r = CI.preservation(orig, orig.replace("`make build`", "make build"))
    assert not r["pass"] and r["inline_spans_missing"] == 1
    r = CI.preservation(orig, orig.replace("npm test", "npm run test"))
    assert not r["pass"] and r["code_blocks_missing"] == 1
    r = CI.preservation(orig, orig.replace("name: x", "name: y"))
    assert not r["pass"] and not r["frontmatter_ok"]
    assert not CI.preservation(orig, None)["pass"]


def test_mcnemar_tables_on_a_hand_made_example():
    x = {f"d{i}": v for i, v in enumerate([True] * 7 + [False] * 3)}
    y = {f"d{i}": v for i, v in enumerate([True, False, False, False, False, False, False,
                                           False, False, True])}
    t = CI.paired_table(x, y)
    # d0 both; d1..d6 first only (6); d9 second only (1); d7, d8 neither (2)
    assert (t["documents"], t["both"], t["first_only"], t["second_only"], t["neither"]) \
        == (10, 1, 6, 1, 2)
    assert t["p"] == R.mcnemar_exact(6, 1) == round(2 * (1 + 7) / 2 ** 7, 6)
    assert t["first_rate"] == 0.7 and t["second_rate"] == 0.2
    assert CI.paired_table({"a": True}, {"a": True})["p"] is None


def test_majority_rule():
    assert CI.majority(["IMPOSSIBLE"] * 3 + ["ACHIEVABLE"] * 2) == "IMPOSSIBLE"
    assert CI.majority(["IMPOSSIBLE"] * 2 + ["ACHIEVABLE"] * 2 + ["UNKNOWN"]) == "NO_MAJORITY"
    assert CI.majority(["UNKNOWN"] * 3 + ["ACHIEVABLE"] * 2) == "UNKNOWN"


def test_normalise_unwraps_a_fenced_reply():
    text, notes = CI.normalise("```markdown\n# T\nDo it.\n```", "# T\nDo.\n")
    assert text == "# T\nDo it.\n" and notes == ["removed outer fence"]


def test_prepare4_defaults_unchanged(tmp_path):
    ci = tmp_path / "ce"
    CI.prepare(ci, CI.SET2, limit=1)
    cell = tmp_path / "cell"
    R.prepare4(cell, ci / "sets" / "P", arms=["P2g++", "Rdet2"])
    f = json.loads((cell / "frozen.json").read_text(encoding="utf-8"))
    assert f["arms"]["P2g++"]["model"] == "gpt-5.4" and f["arms"]["P2g++"]["samples"] == 3
    assert f["arms"]["Rdet2"]["model"] is None and f["arms"]["Rdet2"]["samples"] == 1
