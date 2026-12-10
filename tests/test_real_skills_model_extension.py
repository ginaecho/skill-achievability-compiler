import hashlib
import json

import pytest

from scripts import real_skills_model_extension as extension


def test_retention_rejects_replacement_without_changing_original(tmp_path):
    path = tmp_path / "evidence" / "result.json"
    extension.retain(path, b"original")
    extension.retain(path, b"original")
    with pytest.raises(ValueError, match="replace retained bytes"):
        extension.retain(path, b"replacement")
    assert path.read_bytes() == b"original"


def test_skill_recovery_requires_frozen_hash_even_for_git_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(extension, "ROOT", tmp_path)
    case = {"id": "skill", "skill_source": {
        "sha256": hashlib.sha256(b"frozen").hexdigest(), "origin": "commit:skill"}}
    monkeypatch.setattr(extension.subprocess, "check_output", lambda *a, **k: b"modified")
    with pytest.raises(ValueError, match="Recovered skill hash differs"):
        extension.retained_skill(case)
    monkeypatch.setattr(extension.subprocess, "check_output", lambda *a, **k: b"frozen")
    assert extension.retained_skill(case) == b"frozen"


@pytest.mark.parametrize("changed_original", [False, True])
def test_utf8_rerun_refuses_changed_original_or_existing_incomplete_attempt(
        tmp_path, monkeypatch, changed_original):
    run, cache = tmp_path / "run", tmp_path / "cache"
    folder = run / "collection"
    folder.mkdir(parents=True)
    original = cache / "trials" / "gpt-6.1-sol" / "skill" / "r1" / "execution"
    original.mkdir(parents=True)
    (original / "result.json").write_bytes(b"original")
    (original.parent / extension.UTF8_STAGE).mkdir()
    implementation = tmp_path / "implementation.py"
    implementation.write_bytes(b"implementation")
    manifest = {"trial_namespace": "trials", "cases": [{"id": "skill"}],
                "implementation_sha256": {"fixture": extension.pilot.digest(b"implementation")},
                "superseded_stages": [{"model": "gpt-6.1-sol", "source": "skill", "repeat": 1,
                                       "original_result_sha256": extension.pilot.digest(b"original")}]
                }
    (folder / f"frozen-{extension.UTF8_STAMP}.json").write_text(json.dumps(manifest))
    if changed_original:
        (original / "result.json").write_bytes(b"changed")
    monkeypatch.setattr(extension, "RUN", run)
    monkeypatch.setattr(extension, "tasks", lambda: {("collection", "skill"): None})
    monkeypatch.setattr(extension.pilot, "implementation_files", lambda: {"fixture": implementation})
    monkeypatch.setattr(extension.pilot, "verify_copilot_text_receipt", lambda *a: None)
    monkeypatch.setattr(extension.subprocess, "check_output", lambda args, **k:
                        "npipe:////./pipe/stub" if args[0] == "docker" else "stub-token")
    monkeypatch.setattr(extension.pilot, "execute_task",
                        lambda *a, **k: pytest.fail("A paid attempt must not start"))
    if changed_original:
        with pytest.raises(ValueError, match="Original result changed"):
            extension.run_utf8(cache, "gpt-6.1-sol")
    else:
        with pytest.raises(FileExistsError):
            extension.run_utf8(cache, "gpt-6.1-sol")
