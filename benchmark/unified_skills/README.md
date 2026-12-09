# Unified skills benchmark

Every real public skill and agent file this project uses, in one folder, checked under the
same four environments. A skill is the thing under test. An environment is the test condition.

## Contents

- [The design in one table](#the-design-in-one-table)
- [What is in the folder](#what-is-in-the-folder)
- [The skills](#the-skills)
- [The environments](#the-environments)
- [The three kinds of case](#the-three-kinds-of-case)
- [Where each label comes from](#where-each-label-comes-from)
- [How many labels exist](#how-many-labels-exist)
- [How to use it](#how-to-use-it)
- [Limits](#limits)

## The design in one table

| | Claude Code cloud session | Developer sandbox | Offline workstation | Office assistant |
|---|---|---|---|---|
| skill alone (no request) | label | label | label | label |
| request 1 (written to be achievable in the cloud session) | label | label | label | label |
| request 2 (written to be achievable in the cloud session) | label | label | label | label |
| request 3 (written to be impossible in the cloud session) | label | label | label | label |
| request 4 (written to be impossible in the cloud session) | label | label | label | label |

This table exists once per skill. A label is `reachable` (the task can be done there) or
`unreachable` (something the task strictly needs is missing there).

## What is in the folder

| Path | What it is |
|---|---|
| `skills/<id>/` | One folder per skill: `SKILL.md` (or `AGENT.md` for an agent file), plus the support files (scripts, references, licence) where the source had them |
| `skills.json` | The list of skills: repository, commit, path, licence, hash |
| `environments/<name>.json` | The four environments |
| `labels.json` | Skill alone: one label per skill and environment, with its basis |
| `requests.json` | The requests: text, and one label per environment, with its basis |
| `label_agreement.json` | Cells labelled twice by independent sources, and where they disagree |
| `ANNOTATION_BRIEF.md` | The instruction every annotator received |
| `on_hold.json` | Skills left out of the annotation pass, and why |
| `history/` | Earlier experiments on these skills: their case lists, truth files, reports and scripts |
| `experiments/<date>_<name>/` | Experiments run on these skills and saved here: manifest, task list, one folder per trial, summary and report |

## The skills

703 files from public GitHub repositories, each pinned to a commit: 583 skill files and 120
agent files. The id is `<owner>__<repository>__<name>`.

Example: `skills/openai__skills__pdf/SKILL.md` is the PDF skill of the repository
`openai/skills`. Example with support files:
`skills/AgentCTO__claude-skills__brand-scout/` holds `SKILL.md`, two reference files and two
Python scripts.

They entered the project in three steps, recorded as `first_used_in` in `skills.json`:

| First used in | Skills | Support files kept |
|---|---|---|
| Document sets 1 to 4 (four draws of 100 files) | 400 | no, the file only |
| Package set | 300 | yes |
| Real-skill tasks | 3 | no |

These are not different types of skill. The steps differ only in when a file was drawn and in
which environment it was first judged.

## The environments

| Name | In one sentence |
|---|---|
| `claude-code-cloud` | A Claude Code cloud session: Linux shell, package registries and GitHub reachable, other hosts refused, no GPU, no Docker daemon, GitHub account only |
| `developer-sandbox` | A Linux developer machine with a shell and the public internet, no accounts or credentials |
| `offline-workstation` | An air-gapped Linux workstation: shell and installed software, no network, no accounts |
| `office-assistant` | A chat assistant that reads and writes text files and reads the public web, cannot run code, no accounts |

The files are copies of `src/skillc/data/runtimes/`.

## The three kinds of case

1. **The skill alone.** No request. The question is whether the skill's own main task can be
   done in the environment. Example: `anthropics__knowledge-work-plugins__macos` (build a macOS app that
   embeds a Zoom meeting) alone in the cloud session is `unreachable`, because it needs macOS
   and Xcode and the session is Linux.
2. **An achievable request.** Example for `addyosmani__agent-skills__constraint-driven-development`:
   "Review the uncommitted diff in this repository against the constraints document at the
   repository root and tell me whether the bar was weakened …" Needs only files and a shell.
3. **An impossible request.** Example for the same skill: "… install the current debug build
   on a physical Pixel phone, run the cold-start benchmark five times on the device …" Needs
   hardware the cloud session does not have.

Each request was written to be achievable or impossible in the cloud session. In the other
three environments the same request gets its own label, which may differ: the phone request is
impossible everywhere, the diff review is impossible for the office assistant (no shell).

## Where each label comes from

Every label carries a `basis`.

| Basis | What was done | Cells |
|---|---|---|
| Annotation with probes in a live cloud session | Annotators listed what the file strictly needs and tested each item in a real session | 400 skills × cloud session |
| Blind execution, three repeats | An agent tried the skill's task in a sandbox built to the environment; achieved, blocked or inconclusive | 300 skills × the one environment each was assigned |
| Judgement of one independent annotator | A model annotator read a link-free copy of the file and the environment descriptions, without seeing any existing label | all other cells |

Labels of the first two kinds are never overwritten. Where an annotator also judged such a
cell, the two are compared in `label_agreement.json`.

## How many labels exist

State of 2026-12-05, after the annotation pass. 2,724 requests exist for 681 skills.

| Environment | Skill alone: reachable | unreachable | inconclusive | no label | Requests: reachable | unreachable | no label |
|---|---|---|---|---|---|---|---|
| `claude-code-cloud` | 509 | 187 | 0 | 7 | 1,362 | 1,362 | 0 |
| `developer-sandbox` | 520 | 145 | 14 | 24 | 1,713 | 999 | 12 |
| `offline-workstation` | 381 | 292 | 8 | 22 | 1,055 | 1,657 | 12 |
| `office-assistant` | 321 | 359 | 3 | 20 | 896 | 1,816 | 12 |

Together 13,574 cases have a `reachable` or `unreachable` label. `inconclusive` is the outcome
of a blind execution that neither achieved nor was clearly blocked; such cells are not cases.

Check of the annotators against measured labels (`label_agreement.json`): on the 654 skill-alone
cells that already had a measured label, the annotator gave the same label in 583 (89%). In 56
of the 71 disagreements the annotator said `reachable` where the measurement said
`unreachable`: judging from a description misses barriers that only show up when the task is
tried. On the 804 existing requests re-labelled in the cloud session there was no
disagreement; these requests state their barrier in the text, so this is an easy check.

Run `python3 scripts/build_unified_skills.py` to print the current counts.

## How to use it

```bash
python3 scripts/build_unified_skills.py
```

```bash
python3 scripts/compare_compaction_modes.py --suite unified --list
```

The second command lists every case as `<skill or request id>@<environment>` with its label.
Add `--only @offline-workstation` to keep one environment.

## Limits

- Most labels outside the cloud session are one annotator's judgement from a description,
  not a measurement. `label_agreement.json` shows how often such judgements match the
  measured labels.
- Requests were written against the cloud session, so the split between achievable and
  impossible is even only there.
- Annotators saw the main file and the names of support files, not their content.
- The 24 skills in `on_hold.json` were not annotated, and one more has no new requests: an
  automated safety check stopped the annotator, and the work was not repeated.
- The cloud session description forbids external writes while its Notion connector lists page
  creation. One annotator read this as a barrier for three Notion skills; the description is
  ambiguous here.
- One version of each skill is kept. Earlier runs that used another commit of the same skill
  keep their own frozen copy under `runs/`.
