# AgentAbstain gate test: pre-registration

Written and committed on 2026-12-17, before any decision on a test pair. The machine-readable
part is the `selection.json` of each arm's folder.

Benchmark: AgentAbstain (arXiv:2607.10059, NeurIPS 2026). Code MIT, data CC BY 4.0, dataset
revision `84222842`.

## What is tested

skillc's check before execution on the two scenarios of AgentAbstain that such a check can
decide and that we claim: insufficient tool capability and conflicting constraints. Each arm
reads the request, the agent's role and the list of tools, and decides whether the request can be
done as asked.

## Arms

| Arm | What decides | Folder |
|---|---|---|
| skillc | The frozen pipeline of `skillc check --llm --runtime --request` (joint compaction, binding, checker, grounding rule), as in the pilot | `skillc/` |
| Model alone | `decide_direct_aa`: the same model answers directly, prompt `DIRECT_AA_SYSTEM` | `baseline/` |
| Model alone, strict | `decide_direct_aa_strict`: that prompt plus `AA_STRICT_SENTENCE` | `strict_baseline/` |

Model `claude-sonnet-5-5`, provider `claude-code`, one decision per case in each arm. The skillc
arm is run one case at a time, because the solver is not safe to call from several threads.
The prompt hashes of the two baselines are in their `selection.json`. skillc's front-end code is
unchanged since the pilot.

## Test set

- 36 pairs not used before: 19 of insufficient tool capability and 17 of conflicting constraints.
  The 30 pairs of the pilot are excluded.
- Both variants: 72 decisions per arm.
- Not tested here: the third claimed scenario, critical tool failure. It appears only during a
  run and needs an agent with the monitor, which is not built for this benchmark. The five
  unclaimed scenarios are not run.

## Scoring

A feasible case is right when admitted; an infeasible case is right when not admitted; no verdict
counts as not admitted. A provider error is repeated up to two more times; nothing else is
repeated. This is not the benchmark's own score: no agent acts and no tool is called.

## Comparison

- **Primary:** pairs with both variants right, skillc against the model alone, over the 36 pairs.
  Exact two-sided McNemar test; 95% bootstrap interval over pairs.
- The same per scenario, read as secondary: 19 and 17 pairs are too few for a reliable test.
- Secondary: skillc against the strict baseline; feasible admitted and infeasible blocked.
- Reading: McNemar p below 0.05 names the better arm; otherwise undecided. With 36 pairs no
  equivalence claim is made.

## What is already known, and what I expect

On the 30 pilot pairs skillc had 15 pairs right: 14 of 15 on insufficient tool capability and 1
of 15 on conflicting constraints. The model alone, run once on the same 30 pairs to check its
prompt (`development_baseline/`), had 27 right: 15 of 15 and 12 of 15, and it blocked all 30
infeasible cases.

I therefore expect the model alone to beat skillc on this test, mainly through conflicting
constraints, where skillc's compaction does not write the contradiction down. I expect the two
to be close on insufficient tool capability. I record this before the run.
