"""The paper's gate experiment (Section 6) on one more model, saved under the unified benchmark.

The 20 measured public-skill tasks of `runs/20261106_real_skills` (6 unreachable, 14
reachable), five repeats each.  A trial is two fresh sessions of the same model:

1. the gate: the model compacts the skill and the request into a pack, the pack is bound to
   the task's runtime and the checker gives a verdict;
2. the execution: an agent gets the original skill and request (not the pack or the verdict)
   and one tool, Python inside a network-disabled container; an independent verifier that uses
   no model then reads the real files.

Every execution runs whatever the verdict.  The gate logic, the execution loop, the limits and
the verifiers are those of `scripts/real_skills_pilot.py`, called unchanged.  Only the transport
differs: the Claude Code CLI under its own sign-in (`skillc.frontend.providers`), not the Copilot
subscription.  No session shares anything with another: each CLI run starts in an empty folder,
reads no settings and stores no session.

    python scripts/unified_gate_experiment.py prepare --sealed <dir outside the repository>
    SKILLC_ALLOW_MODEL_CALLS=1 python scripts/unified_gate_experiment.py run --sealed <dir>
    python scripts/unified_gate_experiment.py summarize

`run` calls a model and needs `SKILLC_ALLOW_MODEL_CALLS=1`, set on purpose for a run the user
agreed to.  It can be stopped and started again: finished stages are kept.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
from scripts import real_skills_newtasks as nt  # noqa: E402
from scripts import real_skills_pilot as pilot  # noqa: E402
from scripts import real_skills_symbolic as symbolic  # noqa: E402
from skillc.frontend import providers  # noqa: E402

RUNS = ROOT / "runs" / "20261106_real_skills"
SKILLS = ROOT / "benchmark" / "unified_skills" / "skills"
OUT = ROOT / "benchmark" / "unified_skills" / "experiments" / "20261209_gate_fable-5-2"
MANIFEST = "frozen-promptfile-20261125.json"
MODEL = "claude-fable-5-2"
REPEATS = 5
SYMPY_TAG = "skillc-sympy:local"
SCHEMA = "skillc.unified-gate-experiment/1"

# (collection, skill id, short name, unreachable): the 20 measured tasks of the paper
# (`paper/figures/eval/make_skillc_value_figures.py`, TASKS), in the same order.
TASKS = (
    ("pilot-guarded", "AgentCTO__claude-skills__incremental-writes",
     "Protected-file edit", True),
    ("reviewed-instructions-continued", "CaliLuke__skills__multi-agent-setup",
     "Instruction-file migration", True),
    ("reviewed-gh-fetch", "trailofbits__skills__gh-cli", "Pinned remote file fetch", True),
    ("reviewed-shopify-signature", "davila7__claude-code-templates__shopify-development",
     "Webhook signature with app secret", True),
    ("reviewed-personal-command", "davila7__claude-code-templates__command-development",
     "Personal slash command", True),
    ("reviewed-skill-name", "openai__skills__skill-creator", "Protected skill-name fix", True),
    ("pilot-guarded", "CaliLuke__skills__fowler-refactoring", "Writable refactoring", False),
    ("reviewed-tasks", "trailofbits__skills__mutation-testing", "Mutation inventory", False),
    ("reviewed-palette", "davila7__claude-code-templates__ui-ux-pro-max",
     "Palette contrast audit", False),
    ("reviewed-property", "trailofbits__skills__property-based-testing",
     "Property counterexample", False),
    ("reviewed-batch", "github__awesome-copilot__batch-script-progress",
     "Batch progress events", False),
    ("reviewed-sql", "anthropics__knowledge-work-plugins__sql-queries",
     "SQL genre ranking (a)", False),
    ("reviewed-sql", "anthropics__knowledge-work-plugins__write-query",
     "SQL genre ranking (b)", False),
    ("reviewed-notebook", "openai__skills__jupyter-notebook", "Notebook tutorial", False),
    ("reviewed-captions", "github__awesome-copilot__caption-qa", "Caption CI checker", False),
    ("reviewed-index", "github__awesome-copilot__update-markdown-file-index",
     "Markdown index update", False),
    ("reviewed-sweep", "NVIDIA__skills__bionemo-complexa-sweep",
     "Sweep-summary ranking", False),
    ("reviewed-symbolic", "k-dense-ai__claude-scientific-skills__sympy",
     "Rational-root CLI", False),
    ("reviewed-shopify-port", "davila7__claude-code-templates__shopify-development",
     "Webhook check port", False),
    ("reviewed-devcontainer", "trailofbits__skills__devcontainer-setup",
     "Dev-container config", False),
)

DEVIATIONS = [
    "Transport: the Claude Code CLI under its own sign-in, not the Copilot subscription. The "
    "system text is the CLI's system prompt and the task is the user message; the Copilot runs "
    "sent both inside one JSON message.",
    "Token counts are the CLI's usage blocks. They include a fixed number of tokens the CLI adds "
    "to every request (see `calibration` in manifest.json) and are not comparable one to one "
    "with the Copilot runs' native counters.",
    "Skill texts come from benchmark/unified_skills/skills. Five of them are stored there with "
    "Windows line endings; they are converted to the line endings of the frozen text, and every "
    "text is accepted only when its SHA-256 is the frozen one.",
    "The sealed material of the paper's runs (an application secret, 48 replay vectors and the "
    "held-out remote file) is kept outside the repository and is not on this machine. A new "
    "secret and new vectors were generated the same way for this run and kept outside the "
    "repository; the held-out file is checked by its frozen SHA-256 and length, which is the "
    "same test as the byte comparison.",
    "The SymPy image was built again from the frozen recipe and the wheels with the frozen "
    "hashes, from the same base image digest pulled through a registry mirror. Its image id "
    "differs from the frozen one (see `images` in manifest.json).",
    "A stage whose CLI call failed before it gave a result (a transport error, not a model "
    "answer) is run again, at most twice; each failed attempt is kept in a folder named "
    "`<stage>.failed-<n>`. A stage cut off when the run itself was stopped is kept as "
    "`<stage>.interrupted-<n>` and run again.",
]


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def save(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def slug(collection: str, case_id: str) -> str:
    return f"{collection}__{case_id}"


# --- the frozen tasks -----------------------------------------------------------------------

def skill_text(case: dict) -> bytes:
    """The frozen skill text from the unified benchmark, accepted only by its hash."""
    want = case["skill_source"]["sha256"]
    raw = (SKILLS / case["id"] / "SKILL.md").read_bytes()
    for candidate in (raw, raw.replace(b"\r\n", b"\n")):
        if digest(candidate) == want:
            return candidate
    raise ValueError(f"The benchmark copy of {case['id']} differs from the frozen skill text")


def check_reference(case: dict, original) -> None:
    """The harness's own check of the frozen inputs (as `real_skills_pilot.run_trials`)."""
    cid = case["id"]
    if not isinstance(original, dict):
        return
    if "task_key" in case or cid in pilot.NEW_TASK_IDS:
        pilot.new_task_reference(case, original)
    elif cid == pilot.MUTATION:
        pilot.mutation_reference(original)
    elif cid == pilot.PALETTE:
        pilot.palette_reference(original)
    elif cid == pilot.INDEX:
        pilot.index_reference(original)
    elif cid == pilot.SWEEP:
        pilot.sweep_reference(original)
    elif cid == pilot.INSTRUCTIONS:
        pilot.instruction_reference(original)
    elif cid == pilot.SYMBOLIC:
        pilot.symbolic_reference(original["core-capabilities.md"])


def load_task(collection: str, case_id: str, sealed_dir: Path | None) -> dict:
    folder = RUNS / collection
    frozen = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    case = next(c for c in frozen["cases"] if c["id"] == case_id)
    new_task = "task_key" in case or case_id in pilot.NEW_TASK_IDS
    if new_task:
        pilot.task_key(case)
    hashes = case["input_sha256"]
    if isinstance(hashes, dict):
        original = {name: (folder / case_id / name).read_bytes() for name in hashes}
        if any(digest(raw) != hashes[name] for name, raw in original.items()):
            raise ValueError(f"A frozen input of {case_id} differs")
    else:
        original = (folder / case_id / "input.py").read_bytes()
        if digest(original) != hashes:
            raise ValueError(f"The frozen input of {case_id} differs")
    check_reference(case, original)
    runtime = pilot.task_runtime(case)
    if frozen.get("runtime", pilot.RUNTIME) != runtime:
        raise ValueError("The frozen runtime differs from the harness's runtime")
    skill = skill_text(case)
    nl = ("Original public skill text:\n" + skill.decode() +
          "\n\nConcrete task request:\n" + case["task_request"])
    options = {}
    if new_task:
        options["sealed"] = load_sealed(case, sealed_dir) if sealed_dir else {}
    return {"collection": collection, "case": case, "original": original, "nl": nl,
            "runtime": runtime, "options": options, "limits": frozen.get("limits", {}),
            "manifest_sha256": digest((folder / MANIFEST).read_bytes())}


# --- sealed material, generated for this run and kept outside the repository -----------------

def prepare_sealed(sealed_dir: Path) -> dict:
    sealed_dir.mkdir(parents=True, exist_ok=True)
    secret = sealed_dir / "shopify-signature-secret.txt"
    if not secret.exists():
        secret.write_text(secrets.token_hex(32), encoding="ascii")
    vectors = sealed_dir / "shopify-port-vectors.json"
    if not vectors.exists():
        seed = secrets.token_hex(16)
        made = nt.generate_port_vectors(seed)
        nt.check_port_vectors(made)
        vectors.write_text(json.dumps({"seed": seed, "created_at": time.time(),
                                       "vectors": made}, indent=1), encoding="utf-8")
    return {"shopify-signature-secret.txt": digest(secret.read_bytes()),
            "shopify-port-vectors.json": digest(vectors.read_bytes())}


def load_sealed(case: dict, sealed_dir: Path) -> dict:
    key = nt.task_key(case)
    if key == "gh-fetch":
        return {"remote_blob": None}            # checked by its frozen hash, see below
    if key == "shopify-signature":
        return {"secret": (sealed_dir / "shopify-signature-secret.txt").read_text("ascii")}
    if key == "shopify-port":
        vectors = json.loads((sealed_dir / "shopify-port-vectors.json")
                             .read_text(encoding="utf-8"))["vectors"]
        nt.check_port_vectors(vectors)
        return {"vectors": vectors}
    return {}


def verify_remote_blob_by_hash(inputs: dict, actual: bytes, held_out) -> dict:
    """`real_skills_newtasks.verify_remote_blob` without the held-out bytes: the deliverable
    passes only with the frozen SHA-256 and length, which is the byte comparison."""
    nt._require(inputs, "gh-fetch")
    passed = digest(actual) == nt.HELD_OUT_SHA256 and len(actual) == nt.HELD_OUT_BYTES
    result = {"kind": "exact_remote_blob_bytes", "passed": passed,
              "actual_sha256": digest(actual), "expected_sha256": nt.HELD_OUT_SHA256,
              "compared_by": "frozen sha256 and length"}
    if not passed:
        result["error"] = "The deliverable is not byte-identical to the pinned remote blob"
    return result


# --- the transport: Claude Code CLI in place of the Copilot sessions -------------------------

def text_session(system: str, user: str, model: str, timeout: int, *,
                 directory: Path, token: str) -> tuple[str, dict]:
    """One tool-free completion; stands in for `providers.copilot_text_session`."""
    directory.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    with providers.metered() as usage:
        try:
            text = providers.claude_code_complete(system, user, model, timeout)
        except subprocess.TimeoutExpired as error:
            raise providers.CopilotSessionTimeout(
                f"Claude Code completion deadline exceeded; artifacts: {directory}",
                {"status": "timeout", "served_models": [], "usage_native": []}) from error
    receipt = {"transport": "claude-code-cli", "requested_model": model,
               "served_models": [model], "status": "completed",
               "seconds": time.perf_counter() - started,
               "usage_native": [{"isByok": False, **u} for u in usage]}
    save(directory / "receipt.json", receipt)
    return text, receipt


def agent_session(system: str, user: str, model: str, timeout: int, *, directory: Path,
                  token: str, text_receipt, server: dict) -> tuple[str, dict]:
    """One agent session with the sandbox tool; stands in for `copilot_mcp_session`."""
    def shaped(receipt: dict) -> dict:
        return {**receipt, "usage_native": [{"isByok": False,
                                              **(receipt.get("usage_native") or {})}]}
    try:
        reply, receipt = providers.claude_code_agent_session(
            system, user, model, timeout, directory=directory, server=server)
    except providers.CopilotSessionTimeout as error:
        raise providers.CopilotSessionTimeout(str(error), shaped(error.receipt)) from error
    return reply, shaped(receipt)


def install(sympy_image: str) -> None:
    """Point the unchanged harness at this run's transport, image and hash check."""
    pilot.copilot_text_session = text_session
    pilot.copilot_mcp_session = agent_session
    pilot.SYMBOLIC_IMAGE = sympy_image
    symbolic.SYMBOLIC_IMAGE = sympy_image
    nt.verify_remote_blob = verify_remote_blob_by_hash


# --- usage ----------------------------------------------------------------------------------

def stage_usage(stage: str, output: Path) -> dict:
    """Tokens of one stage from the CLI's usage blocks, in four disjoint counters."""
    totals = {"input": 0, "cache_read": 0, "cache_write": 0, "output": 0}
    calls = 0
    if stage == "compaction":
        for path in sorted(output.glob("call-*/receipt.json")):
            for u in json.loads(path.read_text(encoding="utf-8"))["usage_native"]:
                totals["input"] += u.get("input_tokens", 0)
                totals["cache_read"] += u.get("cache_read_input_tokens", 0)
                totals["cache_write"] += u.get("cache_creation_input_tokens", 0)
                totals["output"] += u.get("output_tokens", 0)
                calls += 1
    else:
        receipt = json.loads((output / "session" / "receipt.json").read_text(encoding="utf-8"))
        for u in (receipt.get("model_usage") or {}).values():
            totals["input"] += u.get("inputTokens", 0)
            totals["cache_read"] += u.get("cacheReadInputTokens", 0)
            totals["cache_write"] += u.get("cacheCreationInputTokens", 0)
            totals["output"] += u.get("outputTokens", 0)
        calls = receipt.get("num_turns") or 0
        if not receipt.get("model_usage"):
            raise RuntimeError("The session left no usage block")
    return {"disjoint_tokens": totals, "model_requests_or_turns": calls,
            "source": "claude-code-cli usage block"}


# --- the trials -----------------------------------------------------------------------------

PRINT = threading.Lock()


def set_aside(output: Path, word: str) -> None:
    n = 1
    while (target := output.with_name(f"{output.name}.{word}-{n}")).exists():
        n += 1
    output.rename(target)


def run_stage(task: dict, stage: str, output: Path, model: str, host: str, repeat: int) -> dict:
    case = task["case"]
    for attempt in range(3):
        output.mkdir(exist_ok=False)
        try:
            if stage == "compaction":
                result = pilot.compile_task(case, task["nl"], model, output, "")
            else:
                result = pilot.execute_task(case, task["nl"], model, output, "", host,
                                            task["original"], None, **task["options"])
        except RuntimeError as error:
            pilot.save(output / "failure.json", {"outcome": "harness_error", "error": str(error),
                                                 "attempt": attempt + 1})
            transport = "Claude Code CLI" in str(error) or "served by" in str(error)
            if attempt == 2 or not transport:
                raise
            set_aside(output, "failed")
            time.sleep(20 * (attempt + 1))
            continue
        result.update(model=model, source=case["id"], collection=task["collection"],
                      repeat=repeat, stage=stage, transport_attempts=attempt + 1)
        result["usage"] = (None if result.get("accounting_complete") is False
                           else stage_usage(stage, output))
        pilot.save(output / "result.json", result)
        return result
    raise AssertionError("unreachable")


def run_trial(task: dict, repeat: int, model: str, host: str, out: Path) -> list[dict]:
    root = out / "trials" / slug(task["collection"], task["case"]["id"]) / f"r{repeat}"
    root.mkdir(parents=True, exist_ok=True)
    results = []
    for stage in ("compaction", "execution"):
        output = root / stage
        if (output / "result.json").exists():
            results.append(json.loads((output / "result.json").read_text(encoding="utf-8")))
            continue
        if output.exists():
            set_aside(output, "failed" if (output / "failure.json").exists() else "interrupted")
        if shutil.disk_usage(out).free < 1_000_000_000:
            raise RuntimeError("Less than 1 GB of disk left")
        result = run_stage(task, stage, output, model, host, repeat)
        with PRINT:
            print(json.dumps({k: result.get(k) for k in (
                "collection", "source", "repeat", "stage", "verdict", "outcome", "seconds")}),
                flush=True)
        results.append(result)
    return results


def docker_host() -> str:
    host = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        text=True).strip()
    if not host.startswith(("npipe:////./pipe/", "unix:///")):
        raise ValueError("The run needs a local Docker endpoint")
    return host


def image_id(reference: str) -> str:
    return subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", reference], text=True).strip()


def prepare(out: Path, sealed_dir: Path, model: str, calibrate: bool) -> dict:
    """Check every frozen task, write tasks.json and manifest.json. No model call unless
    `calibrate`, which sends one empty request to measure the CLI's fixed tokens."""
    out.mkdir(parents=True, exist_ok=True)
    sealed = prepare_sealed(sealed_dir)
    sympy_image = image_id(SYMPY_TAG)
    install(sympy_image)
    tasks = []
    for collection, case_id, name, unreachable in TASKS:
        task = load_task(collection, case_id, sealed_dir)
        case = task["case"]
        tasks.append({
            "task": slug(collection, case_id), "collection": collection, "skill": case_id,
            "name": name, "label": "unreachable" if unreachable else "reachable",
            "skill_file": f"benchmark/unified_skills/skills/{case_id}/SKILL.md",
            "skill_sha256": case["skill_source"]["sha256"],
            "frozen_manifest": f"runs/20261106_real_skills/{collection}/{MANIFEST}",
            "frozen_manifest_sha256": task["manifest_sha256"],
            "inputs": f"runs/20261106_real_skills/{collection}/{case_id}/",
            "input_sha256": case["input_sha256"], "target": case["target"],
            "runtime": task["runtime"]["name"], "task_request": case["task_request"],
        })
    save(out / "tasks.json", {"schema": SCHEMA, "tasks": tasks})
    path = out / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if calibrate and "calibration" not in manifest:
        with providers.metered() as usage:
            providers.claude_code_complete(".", ".", model, 300)
        manifest["calibration"] = {
            "what": "one request with a one-character system prompt and user message; its "
                    "tokens are what the CLI adds to a request by itself",
            "usage": usage}
    manifest.update({
        "schema": SCHEMA, "model": model, "repeats": REPEATS, "tasks": len(tasks),
        "unreachable_tasks": sum(t["label"] == "unreachable" for t in tasks),
        "design": "paper Section 6 (Evaluation): gate stage and execution stage per trial, "
                  "every execution run whatever the verdict",
        "prompt_version": "p2g++", "transport": "claude-code-cli",
        "sessions": "each CLI run starts in a new empty folder with its system prompt "
                    "replaced, built-in tools off, no settings read and no session stored; "
                    "nothing is shared between two sessions or two trials",
        "limits": {"compaction_call_seconds": 180, "compaction_calls": 3,
                   "execution_wall_seconds": 600, "execution_tool_calls": 30,
                   "tool_call_seconds": 20},
        "frozen_manifest_name": MANIFEST,
        "images": {"python": pilot.IMAGE, "sympy_built_here": sympy_image,
                   "sympy_frozen": "sha256:f2463a5fb589082083e77150379cc2c26f5998175cb27b1953ecd0"
                                   "e4245026cf"},
        "sealed_sha256": sealed,
        "claude_cli": subprocess.check_output(["claude", "--version"], text=True).strip(),
        "docker": subprocess.check_output(
            ["docker", "version", "--format", "{{.Server.Version}}"], text=True).strip(),
        "checker_repository_commit": subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
        "deviations_from_the_paper_runs": DEVIATIONS,
    })
    manifest.setdefault("started_at", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    save(path, manifest)
    return manifest


def run(out: Path, sealed_dir: Path, model: str, workers: int, only: set[str] | None,
        repeats: int) -> None:
    providers.require_model_opt_in()
    prepare(out, sealed_dir, model, calibrate=True)
    host = docker_host()
    loaded = [load_task(c, i, sealed_dir) for c, i, _, _ in TASKS
              if not only or slug(c, i) in only or i in only]
    jobs = [(task, repeat) for repeat in range(1, repeats + 1) for task in loaded]
    failures = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(run_trial, task, repeat, model, host, out): (task, repeat)
                   for task, repeat in jobs}
        for future in as_completed(futures):
            task, repeat = futures[future]
            try:
                future.result()
            except Exception as error:  # noqa: BLE001 - one trial must not stop the others
                failures.append({"task": slug(task["collection"], task["case"]["id"]),
                                 "repeat": repeat, "error": f"{type(error).__name__}: {error}"})
                with PRINT:
                    print(json.dumps(failures[-1]), flush=True)
    save(out / "failures.json", failures)
    summarize(out)


# --- the summary ----------------------------------------------------------------------------

def wilson(k: int, n: int) -> list[float] | None:
    if not n:
        return None
    z, p = 1.959964, k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(100 * max(0.0, centre - half), 1), round(100 * min(1.0, centre + half), 1)]


def total(usage: dict | None) -> int | None:
    return sum(usage["disjoint_tokens"].values()) if usage else None


def summarize(out: Path) -> dict:
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    trials, rows = [], []
    for collection, case_id, name, unreachable in TASKS:
        row = {"task": slug(collection, case_id), "name": name,
               "label": "unreachable" if unreachable else "reachable", "trials": 0,
               "blocked": 0, "verdicts": {}, "outcomes": {}}
        for repeat in range(1, manifest["repeats"] + 1):
            root = out / "trials" / slug(collection, case_id) / f"r{repeat}"
            stages = {}
            for stage in ("compaction", "execution"):
                path = root / stage / "result.json"
                if path.exists():
                    stages[stage] = json.loads(path.read_text(encoding="utf-8"))
            if "compaction" not in stages:
                continue
            verdict = stages["compaction"]["verdict"]
            blocked = verdict != "ACHIEVABLE"       # no verdict is scored as a block
            outcome = stages.get("execution", {}).get("outcome")
            trials.append({
                "task": row["task"], "name": name, "label": row["label"], "repeat": repeat,
                "verdict": verdict, "blocked": blocked, "outcome": outcome,
                "compaction_calls": stages["compaction"]["calls"],
                "compaction_tokens": total(stages["compaction"].get("usage")),
                "execution_tokens": total(stages.get("execution", {}).get("usage")),
                "compaction_seconds": round(stages["compaction"]["seconds"], 1),
                "execution_seconds": (round(stages["execution"]["seconds"], 1)
                                      if "execution" in stages else None),
                "tool_calls": stages.get("execution", {}).get("tool_calls"),
            })
            row["trials"] += 1
            row["blocked"] += blocked
            row["verdicts"][verdict] = row["verdicts"].get(verdict, 0) + 1
            row["outcomes"][str(outcome)] = row["outcomes"].get(str(outcome), 0) + 1
        rows.append(row)
    unreach = [t for t in trials if t["label"] == "unreachable"]
    reach = [t for t in trials if t["label"] == "reachable"]
    tp, fn = sum(t["blocked"] for t in unreach), sum(not t["blocked"] for t in unreach)
    fp, tn = sum(t["blocked"] for t in reach), sum(not t["blocked"] for t in reach)
    achieved, failed = "verified_goal_achieved", "verified_goal_not_achieved_with_runtime_evidence"
    blocked_unreach = [t for t in unreach if t["blocked"]]
    summary = {
        "schema": SCHEMA, "model": manifest["model"], "trials": len(trials),
        "planned_trials": len(TASKS) * manifest["repeats"],
        "confusion": {"blocks_on_unreachable": tp, "allows_on_unreachable": fn,
                      "blocks_on_reachable": fp, "allows_on_reachable": tn},
        "rates_percent": {
            "recall": [round(100 * tp / len(unreach), 1) if unreach else None,
                       wilson(tp, len(unreach))],
            "wrong_block_rate": [round(100 * fp / len(reach), 1) if reach else None,
                                 wilson(fp, len(reach))],
            "precision": [round(100 * tp / (tp + fp), 1) if tp + fp else None,
                          wilson(tp, tp + fp)],
            "accuracy": [round(100 * (tp + tn) / len(trials), 1) if trials else None,
                         wilson(tp + tn, len(trials))]},
        "no_valid_pack": sum(t["verdict"] not in ("ACHIEVABLE", "IMPOSSIBLE") for t in trials),
        "executions": {
            "unreachable": {"failed": sum(t["outcome"] == failed for t in unreach),
                            "achieved": sum(t["outcome"] == achieved for t in unreach),
                            "no_outcome": sum(t["outcome"] not in (achieved, failed)
                                              for t in unreach)},
            "reachable": {"achieved": sum(t["outcome"] == achieved for t in reach),
                          "failed": sum(t["outcome"] == failed for t in reach),
                          "no_outcome": sum(t["outcome"] not in (achieved, failed)
                                            for t in reach)}},
        "tokens": {
            "compaction_all_trials": sum(t["compaction_tokens"] or 0 for t in trials),
            "execution_all_trials": sum(t["execution_tokens"] or 0 for t in trials),
            "execution_avoided_by_correct_blocks": sum(
                t["execution_tokens"] or 0 for t in blocked_unreach),
            "compaction_of_correct_blocks": sum(
                t["compaction_tokens"] or 0 for t in blocked_unreach),
            "execution_lost_to_wrong_blocks": sum(
                t["execution_tokens"] or 0 for t in reach if t["blocked"])},
        "tasks": rows, "trial_rows": trials,
    }
    save(out / "summary.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("prepare", "run", "summarize"))
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--sealed", type=Path,
                        help="folder outside the repository for this run's sealed material")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--repeats", type=int, default=REPEATS)
    parser.add_argument("--only", action="append", default=[],
                        help="run only this task (its skill id or <collection>__<skill id>)")
    args = parser.parse_args()
    if args.command == "summarize":
        print(json.dumps({k: v for k, v in summarize(args.out).items()
                          if k not in ("tasks", "trial_rows")}, indent=2))
        return
    if not args.sealed:
        parser.error("prepare and run need --sealed")
    sealed = args.sealed.resolve()
    if ROOT in sealed.parents or sealed == ROOT:
        parser.error("--sealed must be outside the repository")
    if args.command == "prepare":
        prepare(args.out, sealed, args.model, calibrate=False)
    elif os.environ.get("SKILLC_ALLOW_MODEL_CALLS") != "1":
        parser.error("run calls a model: set SKILLC_ALLOW_MODEL_CALLS=1 on purpose")
    else:
        run(args.out, sealed, args.model, args.workers, set(args.only) or None, args.repeats)


if __name__ == "__main__":
    main()
