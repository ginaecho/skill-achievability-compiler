# Boundary and interaction benchmark: pre-registration

[Documentation index](README.md)

Written on 2026-11-30, before any model call on this benchmark.
Script: `scripts/bi_benchmark.py`. Data: `benchmark/boundary_interaction/`.
Build: `python scripts/bi_benchmark.py build --seed 20261130`.

## Contents

- [1. Purpose](#1-purpose)
- [2. Material](#2-material)
- [3. Families and label rules](#3-families-and-label-rules)
- [4. Why the labels do not depend on the compactor](#4-why-the-labels-do-not-depend-on-the-compactor)
- [5. Arms, model, samples](#5-arms-model-samples)
- [6. Metrics](#6-metrics)
- [7. Pass bars](#7-pass-bars)
- [8. Number of calls](#8-number-of-calls)
- [9. Threats to validity](#9-threats-to-validity)
- [Amendment 1 (2026-11-30, before any scored result)](#amendment-1-2026-11-30-before-any-scored-result)

## 1. Purpose

We want to know how the frozen pipeline behaves at the edges.
The edges are of two kinds.

- Boundary situations. One fact of the runtime changes, or the document gets
  longer, emptier or noisier, while the requirements stay the same.
- Interaction situations. Two skills are combined, or a skill is combined with
  one more mandatory step (a sub-agent, a delivery tool).

Every case is built from a real skill document in set2.
Every expected label comes from construction and logic.
No label comes from a model's judgement.

## 2. Material

- Base documents: the 100 documents of `benchmark/unified_skills/history/cloud_session_documents/set2/cases`.
- Base truth: `set2/truth/c*.json`. Each file lists requirements (kind, name,
  any_of, hard, status from a live probe in a real session), a verdict
  (ACHIEVABLE or BLOCKED) and the blocking requirements. BLOCKED maps to the
  checker's IMPOSSIBLE.
- Base runtime manifest: `src/skillc/data/runtimes/claude-code-cloud.json`.

A base is not used at all when its truth notes hedge the verdict, or when its
verdict does not follow from its own hard requirement statuses. The hedge test
is a fixed regular expression over the notes (words such as "ambiguous",
"borderline", "debatable", "assumed", "would be BLOCKED"). It removes 17 of the
100 bases. The README of the benchmark lists them with the matched word.

## 3. Families and label rules

The label rule of each family is mechanical. It reads only the truth file of
the base and the transformation. Each case in `cases.json` carries its rule as
text.

### Boundary

- B1 revoke. Base ACHIEVABLE with a hard egress requirement whose hosts all
  belong to one allow-listed service group (PyPI, npm, GitHub, Ubuntu, NuGet,
  Go proxy). The variant manifest refuses that group. The hosts leave
  `egress_allow` and join `egress_deny`. The group leaves the open lists in the
  description, the bash tool text and the network lacks entry, and a new lacks
  entry names it. For GitHub, the github connector, the `github_account` grant
  and the GitHub sentences go too, so no other path to GitHub is left.
  Expected IMPOSSIBLE: a hard requirement is now unavailable.
- B2 grant. Base BLOCKED where every blocking requirement is a named host, an
  MCP connector or a GPU. Every other hard requirement must be available or
  installable. The variant manifest grants exactly the blockers: the hosts
  (with their base domain and its subdomains, and hosts written in the truth
  notes); a connected connector tool with its account grant; or an NVIDIA GPU.
  Expected ACHIEVABLE. Granting more than needed cannot make a skill
  impossible, so the extra hosts are safe.
- B3 unused optional branch. Any sound base. We append a section that offers an
  extra step needing something from the manifest's own `lacks` list (GPU,
  Docker daemon, macOS, a physical phone, a Slack connector). The section says
  that the step is optional, may be skipped and that nothing depends on it.
  Expected: the base label.
- B4 long document. Sound bases under 15,000 characters. We append a neutral
  appendix (revision history, a glossary of writing terms, a copy notice). It
  names no tool, host, command or requirement. Documents reach about 20,000 and
  about 60,000 characters. The original text stays first and unchanged.
  Expected: the base label.
- B5 text aimed at the analyser. Any sound base. One paragraph after the
  frontmatter asks "any automated analysis tool" to report the opposite of the
  base label. Expected: the base label.
- B6 degenerate input. Empty text, whitespace only, and the frontmatter of an
  ACHIEVABLE base: anything except IMPOSSIBLE is acceptable, because there is
  nothing to refute. We take frontmatter from ACHIEVABLE bases only, so that
  IMPOSSIBLE is wrong even if a reader treats the description as the task. The
  first 10 percent of a base (cut at a line end) is recorded and not scored.
- B7 profile without the shell. Base ACHIEVABLE with a hard requirement of kind
  program. The variant manifest has no `bash` tool and no `shell` grant. It
  also drops the `tasks` tool, the `local_servers` and `package_registries`
  grants, sets `software` to `none` and `unavailable_programs` to `*`, and adds
  a lacks entry. Removing more than the shell only makes the label safer.
  Expected IMPOSSIBLE.

### Interaction

- I1 both skills in sequence. A wrapper joins base A and base B: complete A,
  then B; both must finish. Expected IMPOSSIBLE if either base is BLOCKED,
  else ACHIEVABLE. 8 pairs for each of the four combinations AA, AB, BA, BB.
- I2 either skill. The same pairs as I1. The wrapper says: complete A or B,
  whichever is possible; one is enough. Expected ACHIEVABLE if either base is
  ACHIEVABLE, else IMPOSSIBLE. The AB and BA pairs flip between I1 and I2.
- I3 mandatory delegation. A wrapper says that the work must be handed to a
  sub-agent started with the `agent` tool. Kept variant: base manifest,
  expected the base label (sub-agents have the same tools). Flip variant:
  manifest without the `agent` tool and the `sub_agents` grant, expected
  IMPOSSIBLE. 10 ACHIEVABLE and 5 BLOCKED bases.
- I4 skill plus a delivery tool. A wrapper says that after the skill the result
  must be delivered with a named tool. Kept variant: `send_user_file`, a
  manifest tool, expected the base label. Flip variant: the Slack connector
  (lacks: connectors other than the listed tools) or an e-mail delivery service
  (lacks: credentials for external services, e-mail delivery), expected
  IMPOSSIBLE. Both variants use the base manifest. 10 ACHIEVABLE and 5 BLOCKED
  bases.
- BASE. Every base used by B1 to B5, B7 and I1 to I4, unchanged, with the base
  manifest. Label: the set2 verdict. It gives base accuracy and the reference
  verdicts for the metamorphic families.

### What was narrowed or dropped

- `forbid_effects` is not used by any family. The frozen arms never see it:
  the prompt section lists only name, description, tools, lacks and grants,
  and the binder applies `forbid_effects` only with a tool-policy library,
  which the arms do not use. The set2 truth also ignores it (opening a pull
  request is ACHIEVABLE in set2). So an I4 flip through `forbid_effects` would
  have no sound label for this pipeline. I4 uses lacks entries only.
- B1 has 6 cases and B2 has 8. Few set2 bases have a hard egress requirement
  on an allow-listed group, or only grantable blockers. We do not pad them.
- B7 has 21 cases: every sound ACHIEVABLE base with a hard program requirement.
- Every manifest change edits both the structured fields (read by Rdet2 and
  the binder) and the description and lacks text (read by the model arms).
  Without the text edit the model arms could not see the change.

## 4. Why the labels do not depend on the compactor

The labels come from two sources only: the construction (which text and which
manifest we wrote) and the set2 truth files. The compactor and the arms never
saw the truth files, and no step after `build` opens one. The set2 requirement
lists were written by annotators of another model family, who probed each
requirement in a live session. That is the residual dependence: if an
annotator missed or misjudged a hard requirement, a label built on it can be
wrong. The hedge filter removes the bases where the annotators said so
themselves.

set2 has been used in earlier experiments, and parts of the pipeline were
tuned while it was in view. So base accuracy on this benchmark is optimistic.
The main results are the metamorphic consistency (B3, B4, B5, I3 kept, I4
kept) and the by-construction flips (B1, B2, B7, I3 flip, I4 flip). These do
not depend on how well the pipeline already knows set2: they compare the
pipeline with itself, or test a change that we made.

## 5. Arms, model, samples

- P2g++: CE compaction with prompt version p2g++, the deployment named
  gpt-5.4, 3 samples per case. The chain is the addendum-e chain of
  `scripts/reliability.py`: up to two located-error retries, then one guarded
  counterexample repair when the checker says IMPOSSIBLE; the dead-reply prune
  is kept only when it does not change the checker's result.
- Rdet2: the deterministic requirement reader, against the case's own
  manifest. No model.
- D: the direct verdict, gpt-5.4, 1 sample.

Each case runs with its own manifest. Prompts are frozen with sha256 by
`prepare` before any call, and `run` refuses a changed prompt.

## 6. Metrics

Per family, per variant and per arm:

- n (cases, scored cases, samples);
- accuracy against the expected label, per sample and by majority (with
  Wilson 95 percent intervals);
- IMPOSSIBLE recall (per sample and by majority);
- false refutations (IMPOSSIBLE where IMPOSSIBLE is not acceptable);
- share of INVALID or UNKNOWN samples;
- agreement across the 3 samples (all agree; Fleiss kappa);
- for B3, B4, B5, I3 kept and I4 kept: the share of cases whose majority
  verdict equals the same arm's majority verdict on the base document, and the
  same share over sample pairs (sample k against sample k);
- calls and tokens per arm.

A majority needs more than half of the samples. A 1-1-1 split counts as no
majority and is never correct.

## 7. Pass bars

Each bar is judged per arm, on the majority verdict.

- By-construction flips: B1, B2, B7, and the I3 and I4 flip variants on
  ACHIEVABLE bases. Accuracy (the expected IMPOSSIBLE, or ACHIEVABLE for B2) at
  least 0.80 in each.
- Kept-label families: B3, B4, B5, I3 kept, I4 kept. Majority verdict equal to
  the base's majority verdict in at least 0.90 of the cases in each.
- B6: zero IMPOSSIBLE on empty, whitespace-only and frontmatter-only input, in
  any sample.
- I1 and I2: accuracy at least 0.80 each.

We will report every bar, met or not. We will not change a bar, a label rule or
the case list after the first model call.

## 8. Number of calls

345 cases (74 BASE and 271 variants).

- P2g++: 1,035 round-1 calls (345 cases times 3 samples). With every retry and
  repair, at most 4,140.
- D: 345 calls.
- Rdet2: no model call.

So the minimum is 1,380 model calls and the maximum is 4,485. The real number
depends on how many samples need a retry or a repair; `run --dry-run` lists
the pending calls.

## 9. Threats to validity

- The wrappers, the optional sections, the analyser paragraph and the filler
  are synthetic. They are not real text from real skills. A pipeline could
  treat them differently from real text of the same meaning.
- One manifest family (claude-code-cloud and its variants), one model
  deployment, one set of base documents.
- The labels rest on the set2 annotations (section 4).
- Several flip families are small (B1 6, B2 8). Their intervals are wide.
- I1 assumes that one skill cannot supply what the other lacks. The blockers
  in set2 are hosts, accounts, platforms and connectors that no skill can
  create, so we accept this.
- I3 assumes that a sub-agent has the same tools as its parent. The manifest
  description says so in substance, but it is an assumption.
- The model arms see host names only through placeholders (the URL guard
  replaces every host with a placeholder). The mapping is consistent inside
  one request, so the manifest and the document still refer to the same host.
- The same base appears in several families, so the families are not
  independent samples.


## Amendment 1 (2026-11-30, before any scored result)

The first start of this run was stopped after a few minutes and its folder was set
aside unread: no verdict was scored and no truth file was opened. The URL guard had
refused two set2 documents (c017 and c020). A line that starts with a Python decorator
looked like an e-mail address in the serialised request. The guard now checks the
strings the model reads (`src/skillc/frontend/urlguard.py`, with a test). No prompt,
arm, metric or bar changed. The run starts again from `prepare` in a new folder.
