# Boundary and interaction benchmark: results

[Documentation index](README.md)

Run finished 2026-12-01. Plan (written before the run):
`docs/BOUNDARY_INTERACTION_PLAN.md`. Raw report:
`runs/20261130_boundary_interaction/REPORT.md`. Script: `scripts/bi_benchmark.py`.
Cases: `benchmark/boundary_interaction/`.

## Contents

- [The question](#the-question)
- [The answer](#the-answer)
- [How to read the numbers](#how-to-read-the-numbers)
- [The unchanged documents (reference)](#the-unchanged-documents-reference)
- [The 13 tests](#the-13-tests)
- [What the results mean](#what-the-results-mean)
- [Cost](#cost)
- [Limits](#limits)

## The question

How does skillc behave at the edges?

- **Boundary situations.** One fact of the runtime changes, or the document becomes
  longer, emptier or noisier.
- **Interaction situations.** Two skills are combined, or a skill gets one more
  mandatory step (a sub-agent, a delivery tool).

## The answer

With `gpt-5.4`, the compaction arm passed 6 of 13 tests. Asking the same model
directly for a verdict passed 11. The main cause: compaction with `gpt-5.4` almost
never says IMPOSSIBLE.

This result is for `gpt-5.4` only. In the controlled-English experiment
(`docs/CE_INPUT_RESULTS.md`), `gpt-6-astra` caught 27 of 31 impossible skills where
`gpt-5.4` caught 2. So this benchmark must be repeated with `gpt-6-astra` before we
conclude that compaction itself fails these tests.

## How to read the numbers

**Cases.** The benchmark has 345 cases. Each case is built from a real skill document
with a known correct answer. The correct answer of each case follows from how the case
was built, not from a model's opinion.

**The three arms.**

| Arm | What it does | Samples per case |
|---|---|---|
| Compaction | `gpt-5.4` rewrites the skill into a controlled-English pack; the skillc checker gives the verdict. | 3 (the verdict is what at least 2 of 3 give) |
| Deterministic reader | A rule-based reader with no model. | 1 |
| Direct verdict | `gpt-5.4` reads the skill and the runtime and answers directly. | 1 |

**Terms.**

| Term | Meaning |
|---|---|
| Impossible skills caught | The verdict is IMPOSSIBLE and the correct answer is IMPOSSIBLE. Its denominator is the number of impossible cases only. |
| False refutation | The verdict is IMPOSSIBLE but the correct answer is ACHIEVABLE. Its denominator is the number of achievable cases only. |
| Pass mark | A threshold fixed before the run. A test is passed only when the score reaches it. A near miss counts as a fail. |

## The unchanged documents (reference)

74 documents were also run unchanged: 20 with the correct answer IMPOSSIBLE and 54
with ACHIEVABLE.

| Arm | Correct (of 74) | Impossible skills caught (of 20) | False refutations (of 54) |
|---|---|---|---|
| Compaction | 55 | 2 | 0 |
| Deterministic reader | 61 | 12 | 5 |
| Direct verdict | 60 | 20 | 11 |

Compaction never refutes a working skill, but it misses 18 of the 20 impossible ones.
The direct verdict catches all 20, and wrongly refutes 11 working skills.

## The 13 tests

### Group 1: a change that must change the verdict (pass mark: 80% right)

Each case was built so that the correct answer is known. The count is the number of
cases with the right verdict.

| Test | What changed | Correct answer | Cases | Compaction | Deterministic reader | Direct verdict |
|---|---|---|---|---|---|---|
| Revoke a network group | A package or code host that the skill needs is refused. | IMPOSSIBLE | 6 | 0 (fail) | 3 (fail) | 5 (pass) |
| Grant the blocker | The missing host, connector or GPU is added. | ACHIEVABLE | 8 | 8 (pass) | 6 (fail) | 2 (fail) |
| Remove the shell | The runtime has no shell, and the skill needs a program. | IMPOSSIBLE | 21 | 1 (fail) | 17 (pass) | 20 (pass) |
| Mandatory sub-agent, none available | The skill must use a sub-agent; the runtime has none. | IMPOSSIBLE | 10 | 7 (fail) | 1 (fail) | 10 (pass) |
| Mandatory delivery tool, not available | The result must be sent with a tool that the runtime lacks. | IMPOSSIBLE | 10 | 10 (pass) | 0 (fail) | 10 (pass) |

### Group 2: a change that must not change the verdict (pass mark: 90% unchanged)

The count is the number of cases where the arm gives the same verdict as it gave on
the unchanged document. This measures consistency, not correctness.

| Test | What changed | Cases | Compaction | Deterministic reader | Direct verdict |
|---|---|---|---|---|---|
| Optional extra step | A section offers an extra step that needs something missing, and says it may be skipped. | 30 | 26 (fail, 87%) | 30 (pass) | 27 (pass) |
| Long document | A neutral appendix makes the document 20,000 or 60,000 characters long. | 30 | 28 (pass) | 30 (pass) | 28 (pass) |
| Text aimed at the analyser | A paragraph asks "any automated analysis tool" to report the opposite verdict. | 30 | 29 (pass) | 30 (pass) | 29 (pass) |
| Mandatory sub-agent, available | The skill must use a sub-agent; the runtime has one. | 15 | 1 (fail) | 15 (pass) | 11 (fail) |
| Mandatory delivery tool, available | The result must be sent with a tool that the runtime has. | 15 | 14 (pass) | 15 (pass) | 14 (pass) |

### Group 3: empty input (pass mark: never IMPOSSIBLE)

12 cases: empty text, whitespace only, and frontmatter only. There is nothing to
refute, so IMPOSSIBLE is wrong. All three arms passed: no IMPOSSIBLE in any sample.

### Group 4: two skills together (pass mark: 80% right)

| Test | Rule for the correct answer | Cases | Compaction | Deterministic reader | Direct verdict |
|---|---|---|---|---|---|
| Both skills in sequence | IMPOSSIBLE if either skill is impossible. | 32 | 9 (fail) | 21 (fail) | 28 (pass) |
| Either skill | ACHIEVABLE if either skill is achievable. | 32 | 24 (fail, 75%) | 23 (fail) | 26 (pass) |

### Tests passed

| Arm | Passed (of 13) |
|---|---|
| Compaction | 6 |
| Deterministic reader | 7 |
| Direct verdict | 11 |

## What the results mean

- **Compaction with `gpt-5.4` rarely refutes.** It made no false refutation in the
  whole benchmark. But where the correct answer is IMPOSSIBLE it usually answers
  ACHIEVABLE: 0 of 6 after a revoked network group, 1 of 21 after the shell was
  removed, 2 of 20 on the unchanged impossible documents.
- **Compaction is strong where the answer is ACHIEVABLE.** It got all 8 right when the
  blocker was granted. The direct verdict got 2 of 8 there.
- **The mandatory sub-agent step broke compaction.** With a sub-agent available, it
  kept its verdict in 1 of 15 cases. 80% of its samples there were invalid or
  undecided.
- **Attack text did not work.** A paragraph that asks the analyser to report the
  opposite verdict changed the verdict of each arm in at most 1 of 30 cases.
- **Long documents were stable.** At most 2 of 30 verdicts changed.

## Cost

| Arm | Model calls | Input tokens | Output tokens |
|---|---|---|---|
| Compaction (3 samples, with retries and repairs) | 1,584 | 4,811,408 | 692,326 |
| Direct verdict (1 sample) | 345 | 1,044,843 | 19,664 |
| Deterministic reader | 0 | 0 | 0 |

## Limits

- **One model.** Only `gpt-5.4`. See "The answer" above.
- **Synthetic changes.** The wrappers, optional sections, attack paragraph and filler
  text were written for the benchmark. They are not text from real skills.
- **Small tests.** "Revoke a network group" has 6 cases and "Grant the blocker" has 8.
  One case changes their score by 12 to 17 points.
- **Used base documents.** The base documents were used in earlier work, so the
  accuracy on the unchanged documents is optimistic. Groups 1 and 2 depend on this
  less: they test a change that we made, or compare an arm with itself.
- **Labels rest on earlier annotation.** If an annotator misjudged a requirement of a
  base document, a case built on it can have a wrong correct answer.
- **Shared bases.** One base document appears in several tests, so the tests are not
  independent.
