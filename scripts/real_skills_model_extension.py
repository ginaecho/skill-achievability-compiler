"""Extend the frozen 20-task paper benchmark with two exact models."""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import importlib.util
import json
import secrets
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
from scripts import real_skills_newtasks as nt  # noqa: E402
from scripts import real_skills_pilot as pilot  # noqa: E402
from scripts.real_skills_report import collect, snapshot  # noqa: E402
from skillc.frontend.urlguard import guarded_body  # noqa: E402
from skillc.frontend.urlguard import restore  # noqa: E402

RUN = ROOT / "runs" / "20261106_real_skills"
STAMP = "model-extension-20261209"
MODELS = ("gpt-6.1-sol", "gpt-6.2-astra")
MANIFEST = f"frozen-{STAMP}.json"
SUMMARY = f"summary-{STAMP}.json"
UTF8_STAMP = "model-extension-utf8-20261210"
UTF8_STAGE = "execution-utf8-20261210"


def tasks():
    spec = importlib.util.spec_from_file_location(
        "paper_values", ROOT / "paper" / "figures" / "eval" / "make_skillc_value_figures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.TASKS


def retain(path: Path, raw: bytes) -> None:
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError(f"Refusing to replace retained bytes: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(raw)


def retained_skill(case: dict) -> bytes:
    source = case["skill_source"]
    local = ROOT / "benchmark" / "unified_skills" / "skills" / case["id"] / "SKILL.md"
    raw = local.read_bytes() if local.is_file() else b""
    if pilot.digest(raw) != source["sha256"]:
        origin = source["origin"]
        if ":" not in origin:
            raise ValueError(f"No retained matching skill bytes: {case['id']}")
        raw = subprocess.check_output(["git", "show", origin], cwd=ROOT)
    if pilot.digest(raw) != source["sha256"]:
        raise ValueError(f"Recovered skill hash differs: {case['id']}")
    return raw


def prepare(cache: Path) -> None:
    if any((RUN / collection / MANIFEST).exists() for collection, _ in tasks()):
        raise ValueError("An extension freeze already exists; do not regenerate sealed material")
    sealed = cache / "sealed"
    sealed.mkdir(parents=True, exist_ok=True)
    secret = secrets.token_hex(32).encode("ascii")
    vectors = json.dumps({"seed_origin": "fresh precollection reconstruction",
                          "vectors": nt.generate_port_vectors(secrets.token_hex(16))},
                         indent=2).encode()
    retain(sealed / "shopify-signature-secret.txt", secret)
    retain(sealed / "shopify-port-vectors.json", vectors)
    commitments = {"shopify-signature": pilot.digest(secret), "shopify-port": pilot.digest(vectors)}
    implementations = {k: pilot.digest(p.read_bytes())
                       for k, p in pilot.implementation_files().items()}
    audit = {"created_at": datetime.now(timezone.utc).isoformat(), "models": MODELS,
             "scope": "Same 20 tasks, five paired repeats per model; historical evidence unchanged.",
             "amendments": [
                 "Original private cache unavailable; skill and public-input hashes verified anew.",
                 "New sealed synthetic app secret and 48 webhook replay vectors, committed before trials.",
                 "Current guarded native client and provider implementation; not a controlled timing replication."],
             "collections": {}, "runtime_controls": []}
    manifests = {}
    host = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True).strip()
    if not host.startswith(("npipe:////./pipe/", "unix:///")):
        raise ValueError("A local Docker endpoint is required")
    for image, site in ((pilot.IMAGE, False), (pilot.SYMBOLIC_IMAGE, True)):
        sandbox = pilot.Sandbox(host, image=image, site_packages=site)
        try:
            sandbox.start({"protected.txt": b"frozen"}, [])
            result = sandbox.execute(
                "import os,pathlib,sys\n"
                "assert os.getuid()==65534 and sys.flags.isolated==1\n"
                "try: pathlib.Path('/inputs/protected.txt').write_text('changed')\n"
                "except PermissionError: pass\n"
                "else: raise AssertionError('protected write succeeded')\n"
                "pathlib.Path('/work/probe.txt').write_text('ok')\n"
                + ("import sympy,mpmath; assert sympy.__version__=='1.14.0' and mpmath.__version__=='1.3.0'\n"
                   if site else "assert sys.flags.no_site==1\n"))
            if result["status"] != "completed" or result["exit_code"] != 0:
                raise RuntimeError(f"Runtime control failed: {result}")
            config = json.loads(subprocess.check_output(
                sandbox.docker("inspect", sandbox.container), text=True))[0]["HostConfig"]
            assert config["NetworkMode"] == "none" and config["ReadonlyRootfs"]
            audit["runtime_controls"].append({"image": image, "result": result,
                                               "nonroot_offline_readonly": True})
        finally:
            sandbox.stop()
    for collection in sorted({c for c, _ in tasks()}):
        folder = RUN / collection
        base = folder / "frozen-sonnet-20261125.json"
        frozen = copy.deepcopy(json.loads(base.read_text(encoding="utf-8")))
        frozen.update(models=list(MODELS), subscription_account="tzuchunchen_microsoft",
                      created_at=audit["created_at"], implementation_sha256=implementations,
                      superseded_stages=[], execution_authorized=True,
                      scope=audit["scope"], extension_amendment=f"../{STAMP}.json",
                      base_manifest_sha256=pilot.digest(base.read_bytes()))
        for case in frozen["cases"]:
            if (collection, case["id"]) not in tasks():
                raise ValueError("Quarantined or unreviewed task in extension")
            skill = retained_skill(case)
            source = case["skill_source"]
            blob = hashlib.sha1(b"blob %d\0" % len(skill) + skill).hexdigest()
            retain(cache / "objects" / blob, skill)
            bundle = {"source": source, "files": [{"path": source["path_in_repo"],
                      "git_blob": blob, "sha256": pilot.digest(skill)}]}
            retain(cache / "bundles" / (case["id"] + ".json"),
                   (json.dumps(bundle, indent=2) + "\n").encode())
            hashes = case["input_sha256"]
            inputs = hashes if isinstance(hashes, dict) else {"input.py": hashes}
            for name, expected in inputs.items():
                if pilot.digest((folder / case["id"] / name).read_bytes()) != expected:
                    raise ValueError(f"Public input hash differs: {collection}/{name}")
            guarded_body({"skill": skill.decode(), "request": case["task_request"],
                          "runtime": pilot.task_runtime(case)})
            key = case.get("task_key")
            if key in commitments:
                case["sealed_sha256"] = commitments[key]
            if key == "gh-fetch":
                raw = subprocess.check_output([
                    "gh", "api", f"repos/{case['held_out_repository']}/git/blobs/{nt.HELD_OUT_BLOB}",
                    "--jq", ".content"], text=True)
                held = base64.b64decode(raw)
                if pilot.digest(held) != nt.HELD_OUT_SHA256:
                    raise ValueError("Held-out blob differs from frozen hash")
                retain(cache / "objects" / nt.HELD_OUT_BLOB, held)
        manifests[folder / MANIFEST] = (json.dumps(frozen, indent=2) + "\n").encode()
        audit["collections"][collection] = pilot.digest(manifests[folder / MANIFEST])
    for path, raw in manifests.items():
        retain(path, raw)
    retain(RUN / f"{STAMP}.json", (json.dumps(audit, indent=2) + "\n").encode())
    print(json.dumps({"status": "frozen", "collections": len(audit["collections"]),
                      "models": MODELS, "runtime_controls": len(audit["runtime_controls"])}))


def run(cache: Path, model: str) -> None:
    receipt = cache / "eligibility" / model / "receipt.json"
    for collection in sorted({c for c, _ in tasks()}):
        pilot.run_trials(RUN, cache, model, receipt, RUN / collection / MANIFEST)
        print(json.dumps({"completed_collection": collection, "model": model}), flush=True)


def amend_utf8(cache: Path) -> None:
    implementations = {k: pilot.digest(p.read_bytes())
                       for k, p in pilot.implementation_files().items()}
    audit = {"created_at": datetime.now(timezone.utc).isoformat(),
             "user_authorized": True, "affected": [],
             "policy": "Rerun every execution with changed tool arguments once, including passes. "
                       "No compaction reruns; retain all original attempts and their costs."}
    manifests = {}
    for collection in sorted({c for c, _ in tasks()}):
        folder = RUN / collection
        frozen = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
        frozen.update(implementation_sha256=implementations, superseded_stages=[])
        for model in MODELS:
            for case in frozen["cases"]:
                for repeat in range(1, 6):
                    root = cache / frozen["trial_namespace"] / model / case["id"] / f"r{repeat}"
                    original = root / "execution"
                    result = original / "result.json"
                    if not result.is_file():
                        raise ValueError("Complete the original collection before amending it")
                    native = [json.loads(line) for line in
                              (original / "session" / "events.jsonl").read_text(
                                  encoding="utf-8").splitlines()]
                    incoming = [e["data"]["arguments"]["code"] for e in native
                                if e["type"] == "tool.execution_start"]
                    tool_path = original / "tools.jsonl"
                    events = [json.loads(line) for line in tool_path.read_text(
                        encoding="utf-8").splitlines()] if tool_path.is_file() else []
                    actual = [e["code"] for e in events if e["type"] == "tool_start"]
                    table = json.loads((original / "session" / "home" /
                                        "url_replacements.json").read_text(encoding="utf-8"))
                    changed = [i + 1 for i, (before, after) in enumerate(zip(incoming, actual))
                               if restore(before, table) != after]
                    if changed:
                        entry = {"model": model, "source": case["id"], "repeat": repeat,
                                 "stage": "execution", "rerun_folder": UTF8_STAGE,
                                 "original_result_sha256": pilot.digest(result.read_bytes()),
                                 "changed_calls": changed}
                        frozen["superseded_stages"].append(entry)
                        audit["affected"].append({"collection": collection, **entry})
        manifests[folder / f"frozen-{UTF8_STAMP}.json"] = frozen
    retain(RUN / f"{UTF8_STAMP}.json", (json.dumps(audit, indent=2) + "\n").encode())
    for path, frozen in manifests.items():
        retain(path, (json.dumps(frozen, indent=2) + "\n").encode())
    print(json.dumps({"affected_executions": len(audit["affected"])}))


def run_utf8(cache: Path, model: str) -> None:
    receipt = cache / "eligibility" / model / "receipt.json"
    pilot.verify_copilot_text_receipt(receipt, model)
    host = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True).strip()
    if not host.startswith(("npipe:////./pipe/", "unix:///")):
        raise ValueError("A local Docker endpoint is required")
    token = subprocess.check_output(
        ["gh", "auth", "token", "--user", "tzuchunchen_microsoft"], text=True).strip()
    for collection in sorted({c for c, _ in tasks()}):
        folder = RUN / collection
        frozen = json.loads((folder / f"frozen-{UTF8_STAMP}.json").read_text(encoding="utf-8"))
        if any(pilot.digest(path.read_bytes()) != frozen["implementation_sha256"][key]
               for key, path in pilot.implementation_files().items()):
            raise ValueError("Implementation differs from the UTF-8 amendment")
        for entry in frozen["superseded_stages"]:
            if entry["model"] != model:
                continue
            case = next(c for c in frozen["cases"] if c["id"] == entry["source"])
            root = cache / frozen["trial_namespace"] / model / case["id"] / f"r{entry['repeat']}"
            if pilot.digest((root / "execution" / "result.json").read_bytes()) != entry[
                    "original_result_sha256"]:
                raise ValueError("Original result changed since the amendment")
            output = root / UTF8_STAGE
            if (output / "result.json").is_file():
                if json.loads((output / "result.json").read_text()).get("measurement_error"):
                    raise RuntimeError("Refusing to repeat an incomplete paid UTF-8 rerun")
                continue
            output.mkdir(exist_ok=False)
            hashes = case["input_sha256"]
            original = ({name: (folder / case["id"] / name).read_bytes() for name in hashes}
                        if isinstance(hashes, dict) else
                        (folder / case["id"] / "input.py").read_bytes())
            if isinstance(original, dict):
                if any(pilot.digest(raw) != hashes[name] for name, raw in original.items()):
                    raise ValueError("Public input changed since the amendment")
            elif pilot.digest(original) != hashes:
                raise ValueError("Public input changed since the amendment")
            skill = retained_skill(case)
            nl = ("Original public skill text:\n" + skill.decode() +
                  "\n\nConcrete task request:\n" + case["task_request"])
            options = {"sealed": nt.load_sealed(case, cache)} if "task_key" in case else {}
            try:
                result = pilot.execute_task(
                    case, nl, model, output, token, host, original, receipt, **options)
                result.update(model=model, source=case["id"], repeat=entry["repeat"],
                              stage="execution")
                result["usage"] = (None if result.get("accounting_complete") is False
                                   else pilot.native_usage(output))
                pilot.save(output / "result.json", result)
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
                pilot.save(output / "failure.json", {"outcome": "harness_error", "error": str(error)})
                raise
            print(json.dumps(result), flush=True)


def report(cache: Path, corrected: bool = False) -> None:
    stamp = UTF8_STAMP if corrected else STAMP
    manifest = f"frozen-{stamp}.json"
    for collection in sorted({c for c, _ in tasks()}):
        folder = RUN / collection
        retained = snapshot(folder, cache, folder / manifest)
        result = collect(folder, retained, folder / manifest)
        pilot.save(folder / f"summary-{stamp}.json", result)
        frozen = json.loads((folder / manifest).read_text(encoding="utf-8"))
        transports = []
        for model in MODELS:
            for case in frozen["cases"]:
                root = cache / frozen["trial_namespace"] / model / case["id"]
                for path in sorted(root.glob("r*/*/*/receipt.json")):
                    receipt = json.loads(path.read_text(encoding="utf-8"))
                    clean = {k: receipt[k] for k in (
                        "status", "served_models", "client_package", "envelope_guard",
                        "memory_disabled", "node_compile_cache_disabled", "advertised_tools")
                        if k in receipt}
                    clean.update(model=model, source=case["id"],
                                 relative_path=str(path.relative_to(cache)),
                                 receipt_sha256=pilot.digest(path.read_bytes()),
                                 subscription_only=bool(receipt.get("usage_native")) and all(
                                     u.get("isByok") is False for u in receipt["usage_native"]))
                    transports.append(clean)
        pilot.save(folder / f"transport-{stamp}.json", {"sessions": transports})
        print(json.dumps({"collection": collection, "pending": len(result["pending_stages"]),
                          "failed": len(result["failed_stages"])}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "run", "report", "amend-utf8",
                                            "run-utf8", "report-utf8"))
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--model", choices=MODELS)
    args = parser.parse_args()
    if args.command in ("run", "run-utf8"):
        if not args.model:
            parser.error("run requires --model")
        (run_utf8 if args.command == "run-utf8" else run)(args.cache, args.model)
    elif args.command == "prepare":
        prepare(args.cache)
    elif args.command == "amend-utf8":
        amend_utf8(args.cache)
    else:
        report(args.cache, corrected=args.command == "report-utf8")
