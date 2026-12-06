# Controlled-English input experiment: results

[Documentation index](README.md)

Run finished 2026-12-02. Plan (written before the run): `docs/CE_INPUT_PLAN.md`.
Raw report: `runs/20261130_ce_input/REPORT.md`. Script: `scripts/ce_input.py`.

## Contents

- [The question](#the-question)
- [The answer](#the-answer)
- [How to read the numbers](#how-to-read-the-numbers)
- [Results](#results)
- [The tests](#the-tests)
- [Other findings](#other-findings)
- [Cost](#cost)
- [Limits](#limits)

## The question

Does it help to rewrite a skill document into controlled English before skillc
compacts it?

## The answer

No. The rewrite did not make the verdicts more accurate for either model. It did not
make them more stable either, and for `gpt-5.4` it made them less stable.

## How to read the numbers

The test set has **100 skill documents**. Each document has a known correct answer:

| Correct answer | Documents |
|---|---|
| IMPOSSIBLE (the skill cannot run in this runtime) | 31 |
| ACHIEVABLE (the skill can run) | 69 |
| Total | 100 |

Each number in this document has its own denominator. That is why they differ.

| Term | Meaning | Out of |
|---|---|---|
| Correct | The verdict equals the correct answer. | 100 (all documents) |
| Impossible skills caught | The verdict is IMPOSSIBLE and the correct answer is IMPOSSIBLE. This is "recall". | 31 (only the impossible documents can be caught) |
| False refutation | The verdict is IMPOSSIBLE but the correct answer is ACHIEVABLE. This is the harmful error: skillc stops a skill that would have worked. | 69 (only the achievable documents can be refuted wrongly) |
| Impossible skill answered ACHIEVABLE | The verdict is ACHIEVABLE but the correct answer is IMPOSSIBLE. skillc lets a skill start that cannot finish. | 31 (only the impossible documents) |
| Undecided | The verdict is UNKNOWN, INVALID, or the samples do not agree. It counts as not correct. | 100 |
| Unanimous | All 5 samples of a document give the same decided verdict. This measures stability, not correctness. | 100 |

**Samples and the majority verdict.** A model does not always give the same reply. So
each document was compacted 5 times ("5 samples"). The verdict of a document is the
verdict that at least 3 of its 5 samples give. All counts below use this majority
verdict.

**The three inputs.** Each document was given to skillc in three forms:

- **Original**: the document as written.
- **Controlled English**: a rewrite with strict rules (one instruction per sentence,
  at most 20 words, "must" for mandatory steps, one term for one thing).
- **Free paraphrase**: a rewrite in ordinary prose, with no style rules. It is the
  control. If controlled English helps only as much as the paraphrase does, the gain
  comes from rewriting in general, not from the controlled style.

`gpt-5.4` wrote both rewrites. Two models then did the compaction: `gpt-5.4` and
`gpt-6-astra`.

## Results

### Compaction with `gpt-5.4`

| Input | Correct (of 100) | Impossible skills caught (of 31) | Achievable skills confirmed (of 69) | False refutations (of 69) | Impossible skills answered ACHIEVABLE (of 31) | Undecided (of 100) | Unanimous (of 100) |
|---|---|---|---|---|---|---|---|
| Original | 70 | 2 | 68 | 0 | 28 | 2 | 78 |
| Controlled English | 70 | 3 | 67 | 0 | 27 | 3 | 67 |
| Free paraphrase | 73 | 4 | 69 | 0 | 26 | 1 | 70 |

Check on one row: for the original documents, 2 caught + 68 confirmed = 70 correct.
The other 30 are not correct: 28 impossible skills were answered ACHIEVABLE, and 2
documents were undecided. Every row adds up the same way: correct + false refutations
+ impossible answered ACHIEVABLE + undecided = 100.

Reading: `gpt-5.4` almost never says IMPOSSIBLE. It never refutes a working skill, but
it catches only 2 to 4 of the 31 impossible ones. Most of its 70 correct answers are
achievable skills that it confirms.

### Compaction with `gpt-6-astra`

| Input | Correct (of 100) | Impossible skills caught (of 31) | Achievable skills confirmed (of 69) | False refutations (of 69) | Impossible skills answered ACHIEVABLE (of 31) | Undecided (of 100) | Unanimous (of 100) |
|---|---|---|---|---|---|---|---|
| Original | 86 | 27 | 59 | 8 | 2 | 4 | 85 |
| Controlled English | 81 | 24 | 57 | 10 | 5 | 4 | 81 |
| Free paraphrase | 84 | 26 | 58 | 9 | 3 | 4 | 90 |

Reading: `gpt-6-astra` catches most impossible skills (27 of 31 on the originals), but
it also refutes 8 to 10 working skills.

### The deterministic reader (no model)

| Input | Correct (of 100) | Impossible skills caught (of 31) | False refutations (of 69) |
|---|---|---|---|
| Original | 78 | 14 | 5 |
| Controlled English | 78 | 15 | 6 |
| Free paraphrase | 78 | 14 | 5 |

The input style does not change its accuracy.

## The tests

The plan fixed three hypotheses and one test before the run. The test compares two
inputs on the same 100 documents and gives a p-value. A p-value below 0.05 counts as
a real difference. Above 0.05, the difference can be chance.

| Hypothesis | `gpt-5.4` | `gpt-6-astra` | Supported? |
|---|---|---|---|
| H1. Controlled English gives more unanimous documents than the original. | 67 against 78, p = 0.035. The difference is real, but in the wrong direction. | 81 against 85, p = 0.34. No real difference. | No. For `gpt-5.4` it is harm. |
| H2. Controlled English gives more correct documents than the original. | 70 against 70, p = 1.0. | 81 against 86, p = 0.18. | No. |
| H3. Controlled English beats the free paraphrase (so a gain belongs to the controlled style). | Unanimous 67 against 70, p = 0.70. Correct 70 against 73, p = 0.25. | Unanimous 81 against 90, p = 0.035, in the wrong direction. Correct 81 against 84, p = 0.45. | No. There is no gain to attribute. |

## Other findings

- **The model matters more than the input style.** On the original documents,
  `gpt-6-astra` is correct on 86 and `gpt-5.4` on 70. The gap between models (16
  documents) is much larger than any gap between inputs (at most 5).
- **The two models fail in opposite ways.** On the original documents `gpt-5.4`
  catches 2 of the 31 impossible skills and makes no false refutation. `gpt-6-astra`
  catches 27 of 31 and makes 8 false refutations.
- **The rewrite can lose content.** A deterministic check tested that every code block
  and code span of the original is still in the rewrite. 18 of the 100
  controlled-English rewrites failed it. 3 of the 100 paraphrases failed it.
- **Blind judges.** Sub-agents of another model family read each rewrite beside its
  original, without knowing which kind of rewrite it was. They judged 146 of the 200
  rewrites faithful and 54 not faithful.
- **Stricter document sets give the same answer.** On the 81 documents where both
  rewrites passed the deterministic check, and on the 42 that also passed the judges,
  controlled English still shows no gain.

## Cost

| Item | Calls | Input tokens | Output tokens |
|---|---|---|---|
| Controlled-English rewrites (one per document) | 100 | 203,657 | 189,523 |
| Free paraphrases (one per document) | 100 | 195,957 | 182,977 |

Compaction used about 38,000 to 44,000 input tokens per document (all 5 samples and
their retries together) for both models. `gpt-6-astra` was much slower than `gpt-5.4`.

## Limits

- **Used test set.** These 100 documents were used in earlier work, and the pipeline
  was developed with them in view. The absolute accuracies are optimistic. The
  comparison between inputs is still fair, because all three inputs share the same
  documents, pipeline and correct answers.
- **One rewrite per document.** A result can depend on that one rewrite.
- **Same vendor.** `gpt-6-astra` is a later model from the same vendor as `gpt-5.4`.
  A model of another family was planned, but it produced a valid pack in only 5 of 45
  replies in the pilot.
- **Uneven judges.** Some judges counted "should" changed to "must" as a failure, and
  others counted it as style. The 42-document set is a rough filter.
- **Run problems.** A sign-in token expired during the run and about 1,300 calls
  failed. They were repeated. 5 follow-up calls failed in the end, all in the
  controlled-English cell of `gpt-6-astra`; all 500 samples of that cell still ended
  with a valid pack. `REPORT_partial_before_resume.md` in the run folder is the
  incomplete first scoring. Do not use it.
- **Small effects.** With 100 documents and 5 samples, a small effect can go
  undetected.
