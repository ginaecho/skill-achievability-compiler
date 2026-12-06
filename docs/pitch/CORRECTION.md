# Correction note for the pitch documents

[Documentation index](../README.md)

Date: 2026-11-30. The pitch files in this folder were not edited. This note lists the token-saving
claims found in them and what is now known.

## Contents

- [Measured net result](#measured-net-result)
- [Claims found](#claims-found)

## Measured net result

The best measurement in this repository is a 400-trial study (20 public-skill tasks, 6 unreachable
and 14 reachable, 4 models, 5 repeats, every execution really run). The gate avoided about 1,436k of
about 2,260k wasted execution tokens (64%). The gate itself used about 3,964k tokens, so it spent
about 2,528k more than it saved. Break-even needs a failed run to cost about 6 times one check; the
measured ratio was about 1.9. On unreachable tasks the net was negative for two models and slightly
positive for two. Details: `paper/real_skills_evaluation.tex` and the "Measured net result" section
of `docs/TOKEN_ECONOMICS.md`.

## Claims found

How the files were read: `.docx` and `.pptx` files were opened read-only as zip archives and their
text was extracted. Text inside the embedded images (3 in the Word file, 3 in the slides) was not
read. `KNOWLEDGE_GRAPH.md` and `KNOWLEDGE_GRAPH.html` were searched and contain no saving claim.

`Skillc_Agent_Compilers_Intro.docx`

| Claim in the document | Kind of evidence behind it | Status |
|---|---|---|
| "reducing wasted model tokens" (introduction), "the check saves tokens without sacrificing completion" | Stated goal, backed by the two studies below | Not supported as a general result: the 400-trial study found a net loss when the gate uses model compaction |
| "47% fewer tokens", 46.74% (18,758 vs 35,220), per-family 28.2% to 58.9% | Live backend comparison, 56 cases, deterministic gating on contract-bound tasks | The source file the paper notes cite for it (`docs/LIVE_BACKEND_BENCHMARK_20260921.md`) is not in the repository, so the figure cannot be re-derived here. It does not use model compaction, so it is not directly the same setting as the 400-trial study |
| "90% fewer tokens", 90.47% across repeated requests, "savings grow when a skill is reused" | Simulated-tool study; one compaction cost spread over 20 attempts on 4 impossible tasks (`docs/archive/BENCHMARK_CORRECTION_20260921.md`) | Modelled amortisation over a chosen number of repeats. The 400-trial study counted model compaction on every trial and found a net loss. Reuse does divide the gate cost, as the study says, but it was not measured to pay off |
| "Real skills: 88% of verdicts agree with execution" | Verdict accuracy against blind execution | Not a token claim; not changed by this note |

`SkillC_Agent_Compilers_Overview.pptx` (3 slides)

| Claim in the document | Kind of evidence behind it | Status |
|---|---|---|
| "catch structurally impossible skills before tokens, tools, or people are consumed" (slide 2) | Qualitative design statement, no number | True for the deterministic checker, which spends no tokens. It does not say the whole gate saves tokens in net terms |

No other saving claim, percentage or token count appears in the slide text.
