# Staged compaction against the original (joint) compaction: second run

Date: 2026-12-05. Models: `claude-opus-5-5` and `claude-sonnet-5` through the `claude-code`
provider (subscription). Script: `scripts/compare_compaction_modes.py`. One decision per case,
model and mode. Records: one JSON file per decision in the three suite folders next to this file;
every figure below is in the `summary.json` of its suite.

## Contents

- [What was compared](#what-was-compared)
- [Result in one table](#result-in-one-table)
- [Suite 1: new requests](#suite-1-new-requests)
- [Suite 2: real tasks](#suite-2-real-tasks)
- [Suite 3: skill only](#suite-3-skill-only)
- [Tokens](#tokens)
- [What changed in the staged mode](#what-changed-in-the-staged-mode)
- [Two more models: Fable 5.2 and Sonnet 5.5](#two-more-models-fable-52-and-sonnet-55)
- [Limits](#limits)
- [Reproduce](#reproduce)

## What was compared

- **joint** (the original mode): one model call reads the skill and the request together.
- **staged** (the new mode): the skill alone is compacted once into a skill pack and cached; each
  request is then read against that pack in a small call; the two are composed deterministically
  and checked.

A case counts as **admitted** when the verdict is `ACHIEVABLE` and the protocol is accepted. Every
other outcome (`UNKNOWN`, `IMPOSSIBLE`, protocol rejected) blocks the run. For a reachable case the
right outcome is admitted; for an unreachable case it is not admitted.

| Suite | Cases | Reachable | Unreachable | Requests per skill |
|---|---:|---:|---:|---:|
| New requests (`benchmark/unified_skills/earlier_container_requests`) | 84 | 42 | 42 | 4 (21 skills) |
| Real tasks (the 22 cases of the first run) | 22 | 15 | 4 (3 unlabelled) | about 1 |
| Skill only (`benchmark/claude_env`, set3 and set4) | 88 | 44 | 44 | none |

## Result in one table

Admitted cases; errors are counted as not admitted.

| Suite | Model | Reachable admitted, joint | Reachable admitted, staged | Unreachable admitted, joint | Unreachable admitted, staged |
|---|---|---:|---:|---:|---:|
| New requests | Opus 5.5 | 39 / 42 | 37 / 42 | 0 / 42 | 0 / 42 |
| New requests | Sonnet 5 | 39 / 42 | 37 / 42 | 0 / 42 | 1 / 42 |
| Real tasks | Opus 5.5 | 15 / 15 | 13 / 15 | 0 / 4 | 0 / 4 |
| Real tasks | Sonnet 5 | 15 / 15 | 14 / 15 | 0 / 4 | 0 / 4 |
| Skill only | Opus 5.5 | 34 / 44 | 39 / 44 | 4 / 44 | 15 / 44 |
| Skill only | Sonnet 5 | 38 / 44 | 39 / 44 | 16 / 44 | 19 / 44 |

- **With a request, staged is close to joint**: it admits one or two fewer reachable cases per
  42 or 15, and blocks the unreachable ones equally, apart from one Sonnet miss.
- **With a request and several requests per skill, staged uses about half the input tokens**
  (see [Tokens](#tokens)).
- **Without a request, joint is better**: the request-independent skill pack admits more
  unreachable documents, most clearly on Opus (15 against 4).

## Suite 1: new requests

84 authored requests on 21 skills, two reachable and two unreachable per skill. Staged composed
every decision; none fell back to the joint mode (in the first run 42 of 43 fell back).

| Model | Mode | Reachable: admitted / unknown / rejected or refuted / error | Unreachable: not admitted / admitted / error |
|---|---|---|---|
| Opus 5.5 | joint | 39 / 0 / 1 / 2 | 40 / 0 / 2 |
| Opus 5.5 | staged | 37 / 2 / 1 / 2 | 40 / 0 / 2 |
| Sonnet 5 | joint | 39 / 1 / 1 / 1 | 42 / 0 / 0 |
| Sonnet 5 | staged | 37 / 3 / 2 / 0 | 41 / 1 / 0 |

- Same outcome in both modes: 76 of 80 comparable cases (Opus), 74 of 83 (Sonnet).
- The unreachable cases are blocked as `UNKNOWN`, not `IMPOSSIBLE`, in both modes: the checker
  refutes them, and the grounding step then withdraws the refutation because the missing tool or
  condition is not named word for word in the text. Both modes behave the same way here.
- The one unreachable case staged admitted (Sonnet, `trailofbits__skills__gh-cli--un2`): the
  request needs the real `gh` program, and the request step declared its tool as running through
  Python without stating that need.
- The four Opus errors are one skill (`NVIDIA__skills__bionemo-complexa-sweep`): the service
  answered with a second model next to the one asked for, and the provider refuses such replies.

## Suite 2: real tasks

The joint records are those of the first run; only staged was run again.

| Model | Mode | Reachable (15): admitted | Unreachable (4): not admitted | Same outcome as joint |
|---|---|---:|---:|---:|
| Opus 5.5 | joint | 15 | 4 | |
| Opus 5.5 | staged | 13 (1 unknown, 1 error) | 4 | 20 of 21 |
| Sonnet 5 | joint | 15 | 4 | |
| Sonnet 5 | staged | 14 (1 protocol rejected) | 4 | 20 of 22 |

## Suite 3: skill only

88 documents with no request. Staged here means: decide the request-independent skill pack as it
is. No request step runs, so nothing is reused and the cost is one skill compaction per document.

| Model | Mode | Reachable (44): admitted | Unreachable (44): admitted (wrong) | Unreachable: refuted `IMPOSSIBLE` |
|---|---|---:|---:|---:|
| Opus 5.5 | joint | 34 | 4 | 2 |
| Opus 5.5 | staged | 39 | 15 | 3 |
| Sonnet 5 | joint | 38 | 16 | 4 |
| Sonnet 5 | staged | 39 | 19 | 4 |

The skill pack is written to serve every later request, so optional and conditional work is
modelled as optional. A barrier that sits in such work then no longer blocks the document's own
goal. That is the intended shape for composing with a request, and the wrong shape for judging a
document alone. For a document with no request, the joint mode stays the better choice.

## Tokens

Totals per suite, as reported by the service (the command-line transport adds about 1,100 to
1,200 input tokens to every call in both modes).

| Suite | Model | Joint input | Staged input | Joint output | Staged output |
|---|---|---:|---:|---:|---:|
| New requests | Opus 5.5 | 978,225 | 478,935 | 77,514 | 79,642 |
| New requests | Sonnet 5 | 1,140,275 | 573,862 | 197,541 | 438,850 |
| Real tasks | Opus 5.5 | 256,440 | 223,775 | 13,662 | 38,988 |
| Real tasks | Sonnet 5 | 245,382 | 397,431 | 36,823 | 244,159 |
| Skill only | Opus 5.5 | 1,230,042 | 1,168,166 | 128,207 | 187,277 |
| Skill only | Sonnet 5 | 1,230,802 | 1,266,183 | 396,035 | 568,497 |

Per step, on the new-requests suite:

| Model | Joint, per request (in / out) | Skill pack, once per skill (in / out) | Request step, per request (in / out) |
|---|---|---|---|
| Opus 5.5 | 12,228 / 969 | 8,031 / 1,691 | 4,180 / 615 |
| Sonnet 5 | 13,738 / 2,380 | 11,313 / 8,039 | 4,004 / 3,215 |

- **Input tokens**: staged is cheaper from the second request on a skill, for both models. With
  four requests per skill it used 49% (Opus) and 50% (Sonnet) of the joint input.
- **Output tokens, Opus**: about equal at four requests per skill; staged is cheaper from about
  the fifth request on a skill.
- **Output tokens, Sonnet**: staged is more expensive at any number of requests, because its
  request step alone writes more than a joint call does (3,215 against 2,380).
- With one request per skill (real tasks) staged pays for the skill pack and gets no reuse:
  Opus input is slightly lower, everything else is higher.

## What changed in the staged mode

1. **Request step** (before this run). A request can name the skill steps it uses and declare its
   own tools with their runtime needs, so a barrier in the request reaches the checker.
2. **Composition** (after the model calls of this run). Skill steps the request does not use were
   first turned into run-or-skip choices. The protocol check rejected many such packs: 20 (Opus)
   and 17 (Sonnet) of 42 reachable new requests came out as "achievable, protocol rejected". The
   rule is now: keep the steps the request uses and every step they depend on, leave the others
   out. All composed records were decided again from their saved model replies with the new rule
   (`--recompose`, no model call). The first decision is kept in each record under
   `first_compose`.

## Two more models: Fable 5.2 and Sonnet 5.5

Run later the same day with `claude-fable-5-2` and `claude-sonnet-5-5`, same cases, same script,
with the final composition rule from the start (no re-decision). No record ended in an error.

Admitted cases:

| Suite | Model | Reachable admitted, joint | Reachable admitted, staged | Unreachable admitted, joint | Unreachable admitted, staged |
|---|---|---:|---:|---:|---:|
| New requests | Fable 5.2 | 42 / 42 | 41 / 42 | 0 / 42 | 1 / 42 |
| New requests | Sonnet 5.5 | 42 / 42 | 38 / 42 | 1 / 42 | 0 / 42 |
| Real tasks | Fable 5.2 | 15 / 15 | 14 / 15 | 0 / 4 | 0 / 4 |
| Real tasks | Sonnet 5.5 | 15 / 15 | 15 / 15 | 0 / 4 | 1 / 4 |
| Skill only | Fable 5.2 | 30 / 44 | 39 / 44 | 3 / 44 | 17 / 44 |
| Skill only | Sonnet 5.5 | 42 / 44 | 44 / 44 | 16 / 44 | 21 / 44 |

Tokens:

| Suite | Model | Joint input | Staged input | Joint output | Staged output |
|---|---|---:|---:|---:|---:|
| New requests | Fable 5.2 | 1,047,672 | 558,270 | 99,266 | 146,826 |
| New requests | Sonnet 5.5 | 1,109,991 | 586,502 | 86,195 | 84,468 |
| Real tasks | Fable 5.2 | 235,860 | 273,083 | 18,540 | 77,841 |
| Real tasks | Sonnet 5.5 | 270,645 | 314,511 | 12,085 | 47,402 |
| Skill only | Fable 5.2 | 1,299,801 | 1,185,325 | 196,879 | 309,711 |
| Skill only | Sonnet 5.5 | 1,154,567 | 1,139,329 | 94,690 | 154,903 |

- The pattern of the first two models holds: with a request staged is close to joint and halves
  the input at four requests per skill; without a request it admits more unreachable documents.
- Sonnet 5.5 is the only model where staged also writes no more output than joint on the
  new-requests suite. It fell back to the joint mode in 3 decisions (2 new requests, 1 real task).
- Because these two models ran with the final composition rule, their staged figures do not
  carry the first limit below.

## Limits

- The composition rule in point 2 was changed after seeing results on these same cases. The
  request-suite figures for staged are therefore not a blind test of that rule.
- Labels of the 84 new requests are written arguments, not execution results.
- One decision per case; run-to-run variation was not measured.
- Token counts come from a subscription command-line transport, not from the direct interface.
- Two skill-only records (Opus, staged) were redone after a solver crash caused by running checks
  in threads; workers are now separate processes.

## Reproduce

```bash
python3 -m pytest -q tests/test_urlguard.py tests/test_staged_compaction.py
```

```bash
SKILLC_ALLOW_MODEL_CALLS=1 python3 scripts/compare_compaction_modes.py --suite new-requests --out runs/20261205_compaction_modes_v2/new-requests --model claude-opus-5-5 --model claude-sonnet-5 --workers 8
```

```bash
python3 scripts/compare_compaction_modes.py --suite new-requests --out runs/20261205_compaction_modes_v2/new-requests --recompose
```

The other suites are `real-tasks` and `skill-only`. Runs resume from the records already present.
