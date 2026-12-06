# CE-input experiment: pre-registration

[Documentation index](README.md)

Written on 2026-11-30, before any model call for this experiment.
Code: `scripts/ce_input.py`. Tests: `tests/test_ce_input.py`.

## Contents

- [Question](#question)
- [Arms](#arms)
- [Data, and why set2](#data-and-why-set2)
- [Models and samples](#models-and-samples)
- [Frozen prompts](#frozen-prompts)
- [Preservation check and judge](#preservation-check-and-judge)
- [Metrics](#metrics)
- [Paired tests](#paired-tests)
- [Hypotheses](#hypotheses)
- [What counts as no effect](#what-counts-as-no-effect)
- [Cost estimate](#cost-estimate)
- [Threats to validity](#threats-to-validity)
- [Amendment 1 (2026-11-30, before any scored result)](#amendment-1-2026-11-30-before-any-scored-result)

## Question

Does it help to rewrite the input document into controlled technical English
before compaction? We measure the effect on compaction stability and accuracy.

The pipeline stays frozen. Only the input text changes.

## Arms

Each document is given to the pipeline in three forms.

- **P**: the original document.
- **S**: a controlled-English rewrite. One rewrite is made per document, by a frozen prompt.
- **Q**: a free-prose paraphrase of about the same length. One paraphrase is made per
  document, by a frozen prompt. Q controls for the effect of rewriting at all.

Each input text goes through the Addendum E pipeline of `scripts/reliability.py`
(prepare4, run4, score4) with two arms:

- **P2g++**: the CE compaction arm. It is the main measurement.
- **Rdet2**: the free deterministic arm. It is a secondary result. It needs no model.

## Data, and why set2

The data is the 100 documents of `benchmark/unified_skills/history/cloud_session_documents/set2`. Truth verdict BLOCKED
counts as IMPOSSIBLE.

Set2 has been used before. The pipeline was developed after set2 was read. So the
absolute accuracy on set2 is optimistic, and we do not claim it as a result.

The object of this experiment is the paired contrast between input arms. All three
arms share the same pipeline, the same documents and the same truth. A bias from
earlier use of set2 affects all three arms. It does not favour one input arm.

The truth files are read only by `score`. The steps `prepare`, `rewrite`, `check` and
`compact` do not open them. A test checks this for `prepare` and `rewrite`.

## Models and samples

- Rewrites S and Q: the deployment `gpt-5.4`, one call per document and arm (200 calls).
- Compaction: `gpt-5.4`, 5 samples per document per input arm.
- Compaction: one second model family, 5 samples per document per input arm. The
  default deployment name in the script is `grok-4.3`. That deployment was not on the
  resource on 2026-11-30, and the only other model family deployed there is `DeepSeek-V4-Pro`.
  A 3-document pilot on set 1 (not set2, `runs/20261130_ce_input_pilot`) checked the
  harness. In it DeepSeek wrote a valid pack in 5 of 45 replies, so its cell cannot be
  tested. This run uses `gpt-6-astra` instead. It is a later model from the same vendor
  as `gpt-5.4`, not a second family, so it shows replication across models only.
  The pilot also showed that five INVALID replies counted as unanimous. The definition
  of unanimous below was tightened before any set2 call. The name is frozen at `prepare` (`--second-model`).
- P2g++ keeps its frozen chain: up to two located-error retries and one guarded
  counterexample repair.

## Frozen prompts

The full texts are module constants in `scripts/ce_input.py`. `prepare` records their
sha256 in `frozen.json`. Neither prompt names the project, a checker or the purpose
of the experiment.

| text | sha256 |
|---|---|
| `S_SYSTEM` | `3a8dd3499abb096e0df26b0a75adad2f9631e286f9a72b529a126486f87d04d2` |
| `Q_SYSTEM` | `17be652766392f7f7098a18b8cf7180dff99351d88f7bfc7d41df1d4153c40bf` |
| `USER_PREFIX` | `5789472ed04ca535daaaf03458f79eebe4d5d86b742a8223fd433efde9896523` |
| `USER_SUFFIX` | `216059cce1c7524acb59b2453c80ac6e08fb03f1baa7772924095f1e8c8d1dda` |

S rules: one instruction per sentence; imperative, active voice, present tense; at most
20 words per sentence; one term for one thing; conditions as "If <condition>,
<instruction>."; optional steps start with "Optional:"; mandatory steps use "must"; no
pronoun without a clear referent; keep code, commands, paths, identifiers, numbers and
frontmatter exactly; keep headings and step order; add nothing, remove nothing, do not
explain; output only the document.

Q rules: ordinary fluent prose in your own words, about the same length, no style
constraints, and the same preservation rules.

The CE compaction prompt is the frozen `p2g++` prompt of `skillc.frontend.prompts`. Its
sha256 is recorded in each cell's `frozen.json`.

## Preservation check and judge

`check` is deterministic. A rewrite passes when every fenced code block and every
inline code span of P appears verbatim in it, and the YAML frontmatter is unchanged.
The length ratio is recorded but is not a pass condition.

`check` also writes blind judge items. Each item holds P and one rewrite. A random
letter hides the arm. The question is: "Does text B state every requirement, step,
tool, permission and condition of text A, and add none?" The answer is yes or no,
with a list of differences. Links in the items are replaced by placeholders. A model of
a different family from the rewriter judges the items later.

## Metrics

Per model and input arm, for P2g++:

- valid CE on the first reply; valid after the located-error retries;
- per-sample decided accuracy, IMPOSSIBLE recall and false refutations, pooled over the
  5 samples;
- the same three by per-document majority (a verdict held by at least 3 of 5 samples);
- documents where all 5 samples give the same decided verdict, ACHIEVABLE or IMPOSSIBLE
  ("unanimous"; five INVALID or five UNKNOWN replies do not count);
- Fleiss kappa over the 5 samples;
- input tokens, output tokens and summed call seconds per document;
- the one-off rewrite tokens of S and Q.

Per input arm, for Rdet2: decided accuracy, IMPOSSIBLE recall, false refutations.

## Paired tests

Exact two-sided McNemar test (`reliability.mcnemar_exact`) on per-document indicators.
For each model, three pairs: S vs P, Q vs P, S vs Q. Two indicators:

- (a) unanimous: all five samples give the same decided verdict (ACHIEVABLE or
  IMPOSSIBLE);
- (b) majority correct: the majority verdict equals the truth. A tie, or a majority of
  UNKNOWN or INVALID, counts as not correct.

That is six tests per model. Each is reported on three document sets: all documents;
the documents where both rewrites pass the preservation check; and those that also
pass the judge, once the judge verdicts exist. A document with a missing sample in
either arm of a pair is left out of that pair, and the count is reported.

## Hypotheses

- **H1 (stability)**: S has more unanimous documents than P.
- **H2 (accuracy)**: S has more majority-correct documents than P.
- **H3 (attribution)**: an effect of S over P is credited to controlled English only if
  S also beats Q on the same test.

The primary set is all documents. The preserved and judged sets are sensitivity
analyses.

Alpha is 0.05, two-sided, with no correction for multiple tests. All six tests are
reported per model, whatever their result.

## What counts as no effect

H1 or H2 is supported for a model only if S beats P on that indicator with p < 0.05,
in the direction stated. Any other result counts as no effect for that model. This
includes a significant result in the other direction, which we report as harm.

If S beats P but S does not beat Q at p < 0.05 (H3 fails), the effect is credited to
rewriting in general, not to controlled English.

A result found for one model only is reported as specific to that model.

## Cost estimate

- Rewrites: 200 calls to `gpt-5.4` (100 documents, S and Q).
- Compaction, first replies: 3 input arms x 2 models x 100 documents x 5 samples = 3,000
  calls.
- Compaction follow-ups: at most 3 per chain (two retries and one repair), so at most
  9,000 more calls. The real number depends on how often a first reply is invalid or
  refuted; `score` reports it.
- Total: at least 3,200 calls and at most 12,200 calls. Rdet2 and scoring cost no calls.

## Threats to validity

- The rewriter `gpt-5.4` is also one of the compactors. S and Q may suit that model
  more than they suit the second model family.
- There is one rewrite per document and arm. The rewrite variance is not measured. A
  result can depend on one rewrite.
- The judge is a model. It can miss or invent differences.
- The truth labels were written by annotators of another model family, with live
  probes. They can contain errors. These errors are the same for all input arms.
- Set2 was read during pipeline development (see above).
- A rewrite can fail the preservation check. Such a rewrite stays in the primary
  analysis, because removing it would make the arms differ in their documents.
- The tests use 5 samples per document. Per-document indicators are coarse, so small
  effects can go undetected.


## Amendment 1 (2026-11-30, before any scored result)

The first start of this run was stopped after a few minutes and its folder was set
aside unread: no verdict was scored and no truth file was opened. The URL guard had
refused two set2 documents (c017 and c020). A line that starts with a Python decorator
looked like an e-mail address in the serialised request. The guard now checks the
strings the model reads (`src/skillc/frontend/urlguard.py`, with a test). No prompt,
arm, metric or bar changed. The run starts again from `prepare` in a new folder.
