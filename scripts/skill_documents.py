"""Where a benchmark skill or agent file lives.

Every real skill is one folder, `benchmark/unified_skills/skills/<id>/`, with `SKILL.md`
(or `AGENT.md` for an agent file) and any support files.  Earlier experiments named a
document by a set folder and a case number (`set2`, `c017`); `document` maps that to the
skill folder through the set's `cases.json`.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNIFIED = ROOT / "benchmark" / "unified_skills"
SKILLS = UNIFIED / "skills"
DOCUMENT_SETS = UNIFIED / "history" / "cloud_session_documents"


def main_file(skill_id: str) -> Path:
    """The skill's own file: `SKILL.md`, or `AGENT.md` for an agent file."""
    folder = SKILLS / skill_id
    for name in ("SKILL.md", "AGENT.md"):
        if (folder / name).is_file():
            return folder / name
    raise FileNotFoundError(f"no SKILL.md or AGENT.md in {folder}")


@lru_cache(maxsize=None)
def _ids(set_dir: str) -> dict[str, str]:
    cases = json.loads((Path(set_dir) / "cases.json").read_text(encoding="utf-8"))["cases"]
    return {c["case"]: c["id"] for c in cases}


def document(set_dir: Path | str, case: str) -> Path:
    """The file of case `case` (e.g. `c017`) of a document set folder.  A set that carries
    its own `cases/` folder (a derived set written by an experiment) is read from there."""
    own = Path(set_dir) / "cases" / f"{case}.md"
    if own.is_file():
        return own
    return main_file(_ids(str(Path(set_dir).resolve()))[case])


def all_documents(set_dir: Path | str) -> dict[str, Path]:
    """Case number -> file, for every case of a document set folder."""
    return {case: main_file(i) for case, i in sorted(_ids(str(Path(set_dir).resolve())).items())}
