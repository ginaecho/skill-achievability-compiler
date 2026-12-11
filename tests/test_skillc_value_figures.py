import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


@pytest.mark.parametrize("tampered", [False, True])
def test_extension_costs_include_superseded_attempts_and_verify_their_hash(tmp_path, tampered):
    script = (Path(__file__).resolve().parents[1] / "paper" / "figures" / "eval" /
              "make_skillc_value_figures.py")
    spec = importlib.util.spec_from_file_location("skillc_value_figures", script)
    figures = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(figures)
    figures.RUNS = tmp_path
    entry = {"collection": "task", "model": "gpt-6.1-sol", "source": "skill",
             "repeat": 1, "rerun_folder": "corrected"}
    root = tmp_path / "task" / "collected" / "trials" / entry["model"] / "skill" / "r1"

    def stage(total):
        return json.dumps({"usage": {"disjoint_tokens": {
            "input": total, "cache_read": 0, "cache_write": 0, "output": 0}}}).encode()

    original = stage(5000)
    entry["original_result_sha256"] = hashlib.sha256(original).hexdigest()
    for folder, raw in (("execution", stage(6000) if tampered else original),
                        ("corrected", stage(7000))):
        (root / folder).mkdir(parents=True)
        (root / folder / "result.json").write_bytes(raw)
    (tmp_path / "model-extension-utf8-20261210.json").write_text(
        json.dumps({"affected": [entry]}), encoding="utf-8")
    (tmp_path / "task" / "frozen-model-extension-utf8-20261210.json").write_text(
        json.dumps({"trial_namespace": "trials"}), encoding="utf-8")
    rows = [{"model": "SolNew", "compile_tokens": 2000, "execute_tokens": 7000}]
    if tampered:
        with pytest.raises(AssertionError):
            figures.extension_costs(rows)
    else:
        costs = figures.extension_costs(rows)
        assert costs["ValueExtensionSupersededExecK"] == "5.0"
        assert costs["ValueExtensionRerunExecK"] == "7.0"
        assert costs["ValueExtensionCampaignK"] == "14.0"


def test_compile_once_charges_one_compaction_and_repeats_its_verdict():
    script = (Path(__file__).resolve().parents[1] / "paper" / "figures" / "eval" /
              "make_skillc_reuse_analysis.py")
    spec = importlib.util.spec_from_file_location("skillc_reuse_analysis", script)
    reuse = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reuse)
    hard = next(t for t, v in reuse.vf.TASKS.items() if v[1])
    easy = next(t for t, v in reuse.vf.TASKS.items() if not v[1])
    rows = [{"model": "Opus", "task": task, "repeat": k, "compile_tokens": 100,
             "execute_tokens": 1000,
             "verdict": "IMPOSSIBLE" if (task == hard) == (k == 1) else "ACHIEVABLE"}
            for task in (hard, easy) for k in range(1, 6)]
    nets = reuse.compile_once(rows)
    # Cached repeat 1 blocks all five unreachable runs and wrongly blocks no reachable run.
    assert nets[0] == (5 * 1000 - 2 * 100, 0)
    # Cached repeat 2 allows the unreachable task and wrongly blocks all five reachable runs.
    assert nets[1] == (-2 * 100, 5)
