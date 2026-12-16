# ToolBeHonest main test: pre-registration

Written and committed on 2026-12-16, before any decision on a test pair. The machine-readable
part is `selection.json` in this folder.

## What is tested

The gate of skillc on ToolBeHonest (arXiv:2406.20015, EMNLP 2024, data MIT) under the benchmark's
rule that the agent acts only through listed tools. Front-end: the checked reading of
`src/skillc/frontend/coverage.py`. The verdict is the checker's.

## Frozen

| Item | Value |
|---|---|
| Code | commit `69ef5a2b` of branch `gc/improvement` |
| Prompt | SHA-256 of `COVERAGE_SYSTEM + RETRY`: `4f7669d6…eb79a3` |
| Data | `test_en.json` at revision `524ef542`, SHA-256 `51495dc1…ea7a2a` |
| Model | `claude-sonnet-5-5`, provider `claude-code`, one decision per case |
| Runner | `scripts/published_benchmarks.py`, `decide_case` |

Nothing above is changed after a test decision has been seen. If a defect makes the run
impossible, it is fixed, the fix is listed in the report, and every decision is made again.

## Test set

- The 250 pairs of the two claimed scenarios (missing necessary tools, potential tools), minus
  the 30 pairs used for development: **220 pairs**, 44 from each of the five subtasks.
- Both variants of each pair: 440 decisions.
- The 100 pairs of the third scenario (limited-functionality tools) are not in this test. They
  are not claimed and are not run here.

## Scoring

- A feasible case is right when it is admitted: `ACHIEVABLE` and the protocol not rejected.
- An infeasible case is right when it is not admitted.
- A case with no checked reading has no verdict and counts as not admitted. Such cases are also
  counted separately.
- **Primary measure:** the share of pairs with both variants right.
- Secondary measures: feasible cases admitted; infeasible cases blocked; how many blocks are
  `IMPOSSIBLE`; among those, how often the first step without a tool is the benchmark's marked
  step; all of these per subtask; tokens per decision.
- Intervals: Wilson 95% intervals with the pair as the unit.

## Handling of failures

- A decision that ends in a provider or transport error is made again, up to two more times.
  That is an infrastructure failure, not an outcome. The number of such repeats is reported.
- Every other outcome stands. No case is dropped and no decision is repeated to get a different
  answer.

## What the result can and cannot show

- It shows how well this front-end and the checker separate the benchmark's solvable and
  unsolvable variants, with one model and one decision per case.
- It is not on the benchmark's own score, which also grades the plan. No agent is run.
- No baseline is in this run. Without the same model judging the same cases directly, the result
  does not show what skillc adds to that model.
- The front-end was written after reading 30 pairs of the same benchmark. Those pairs are
  excluded, but the test pairs come from the same authors and the same construction.
