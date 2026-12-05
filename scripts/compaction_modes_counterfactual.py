"""What the staged mode decides when it composes every valid request piece,
instead of falling back to joint compaction on 'Not covered'.

Recomputed from the records of `compare_compaction_modes.py` with no model
call: the recorded skill pack and request piece are composed, bound to the
frozen runtime, checked, and given the same grounding step as every verdict.

    python scripts/compaction_modes_counterfactual.py runs/<name>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from compare_compaction_modes import load_cases, outcome  # noqa: E402
from skillc.checker import check  # noqa: E402
from skillc.frontend import staged  # noqa: E402
from skillc.frontend.ce import parse_ce_detailed  # noqa: E402
from skillc.frontend.contracts import abstain_ungrounded  # noqa: E402
from skillc.frontend.runtime import Runtime, bind_runtime  # noqa: E402


def composed_outcome(record: dict, case: dict) -> str:
    if record.get("error"):
        return "error"
    if record["uncovered"].startswith("the request could not be stated"):
        return "no valid piece"
    p = record["piece"]
    parsed = parse_ce_detailed(record["skill_pack"])
    piece = staged.RequestPiece(goal=p["goal"], given=p["given"], takes=p["takes"])  # first run: no Uses/Tool
    bound = bind_runtime(staged.compose(parsed.pack, piece), parsed.bindings,
                         Runtime.from_dict(case["runtime"]))
    v = abstain_ungrounded(check(bound.pack), extracted=set(), pack=bound.pack,
                           source_text=staged.join_text(case["skill"], case["request"]))
    return outcome({"verdict": v.label, "admissible": v.admissible})


def main() -> int:
    out = Path(sys.argv[1])
    cases = {c["key"]: c for c in load_cases()}
    result: dict = {}
    for folder in sorted(p for p in out.iterdir() if p.is_dir()):
        table: dict = {"joint": {}, "staged_composed_always": {}}
        rows = []
        for path in sorted(folder.glob("*/staged.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            case = cases[record["case"]]
            joint = outcome(json.loads((path.parent / "joint.json").read_text(encoding="utf-8")))
            composed = composed_outcome(record, case)
            for name, value in (("joint", joint), ("staged_composed_always", composed)):
                by = table[name].setdefault(case["label"], {})
                by[value] = by.get(value, 0) + 1
            rows.append({"case": record["case"], "label": case["label"], "joint": joint,
                         "staged_composed_always": composed, "uncovered": record.get("uncovered", "")})
        result[folder.name] = {"by_label": table, "cases": rows}
    (out / "counterfactual.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for model, entry in result.items():
        print(model)
        for name, by in entry["by_label"].items():
            for label in sorted(by):
                print(f"  {name:24} {label:12} {by[label]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
