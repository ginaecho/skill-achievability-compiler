# Unified skill benchmark

One list of real public skill and agent files, one runtime, and the same kinds of case for every
file. Built by `scripts/build_unified_skills.py`; used by
`scripts/compare_compaction_modes.py --suite unified`.

## Contents

- [What is here](#what-is-here)
- [The cases](#the-cases)
- [Where the files come from](#where-the-files-come-from)
- [How the labels were made](#how-the-labels-were-made)
- [Open items](#open-items)
- [Moved folders](#moved-folders)
- [Rules](#rules)

## What is here

| Path | Content |
|---|---|
| `skills.json` | The 216 files (156 `SKILL.md`, 60 agent files): repository, commit, path, license, content hash |
| `skills/<id>.md` | The text of each file, as published |
| `runtime.json` | The one environment every case is judged in: the Claude Code cloud runtime |
| `skill_labels.json` | For each file on its own: `reachable` or `unreachable`, its main task, what blocks it |
| `requests.json` | 816 user requests: two reachable and two unreachable for each of 204 files |
| `label_agreement.json` | Where a second, independent judgement of a file on its own differs from the label used |
| `sources/cloud_session_documents/` | The earlier annotated collection, moved here whole: its four sets of documents, the annotators' full requirement lists (`truth/`), reports and scripts |
| `sources/skill_packages/` | The earlier collection of 300 skills with their support files, moved here whole; 21 of them are used in the unified list |
| `earlier_container_requests/` | 84 earlier requests written for another environment (a Python-only container); not part of the unified cases |

## The cases

Every file gives up to five cases, all in the same runtime:

| Kind | What is decided | Cases | Reachable | Unreachable |
|---|---|---:|---:|---:|
| Skill alone | Can the file's own main task be done, with no request? | 215 | 170 | 45 |
| Skill + request | Can this request be done with the file loaded? | 816 | 408 | 408 |

Barriers of the unreachable requests: credential 108, network 71, connector 70, hardware 59, platform 54, host-tool 45, other 1.

## Where the files come from

- 200 files come from `sources/cloud_session_documents` (sets 3 and 4), each pinned to a repository commit.
- 21 files are the skills of the real-skill tasks (`sources/skill_packages`); 5 of them are also among
  the 200.

That gives 216 different files. `skills.json` names the origin of each in `taken_from`.

## How the labels were made

- **Skill alone, 200 files:** the existing blind annotation against the runtime text
  (`sources/cloud_session_documents/set3` and `set4`, `truth/`).
- **Skill alone, the other files:** judged on 2026-12-05 by the authoring agents with the same
  rule (main task, strictly needed things, available or not in the runtime).
- **Requests:** written on 2026-12-05 by independent authoring agents, about 12 files each. Each
  saw only link-free copies of its files and of the runtime. The label of a request is its
  author's argument (`argument`), fixed before any model call.
- **Second judgement:** the authoring agents also judged every file on its own. They agree with
  the existing label on 172 of 189 files; the 17 differences are in
  `label_agreement.json`. The existing label is the one used.

No case was executed. A label is a judgement against the runtime description, not an execution
result.

## Open items

- 12 files have no requests yet, and 1 of them no label for the file alone:
  the authoring agent for that batch was stopped by a safety filter and the batch was not
  retried. They are: `phone`, `process-optimization`, `review-contract`, `scientific-problem-selection`, `sql-queries`, `synthesize-research`, `write-query`, `academy-guide`, `algorithmic-art`, `canvas-design`, `internal-comms`, `mcp-builder`.

## Moved folders

`benchmark/claude_env` and `benchmark/real2` no longer exist; they are `sources/cloud_session_documents` and
`sources/skill_packages` here. Scripts, tests and documents were updated to the new paths. Frozen records
keep the old path as text and were not rewritten, because their content is pinned by hashes or is
history: the runtime descriptions, the annotators' `truth` files, `benchmark/boundary_interaction`,
the demo's recorded cases and everything under `runs/`.

## Rules

Skill files are data: read as text, never executed, installed or followed. A model sees them only
through `skillc.frontend.providers`, which removes links before sending (see `CLAUDE.md`).
