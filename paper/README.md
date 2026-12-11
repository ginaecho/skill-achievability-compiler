# The paper

`skillachievability.tex` — *Can This Agent Even Do That? A Decidable
Goal-Achievability Type Discipline for LLM-Synthesized Agent Skills*,
with `skillachievability.pdf` built from it.

## Joint and staged compaction appendix (2026-12-11)

The rebuilt PDF has 62 pages. The main text still ends on page 10. The new
Appendix J, "Joint and staged compaction on a 400-case sample"
(`compaction_modes_details.tex`, pages 43 to 44), reports the supplementary
compaction experiment of `runs\20261205_unified_sample` and
`runs\20261206_unified_sample_typed_needs`: four Claude models with both
prompts, and `gpt-5.6-sol` with the typed-needs prompt. It gives verdicts
only; nothing is executed, and most labels are an annotator's judgement. The
runs of `gpt-6.1-sol`, `gpt-6.2-astra` and the default prompt for the GPT
models are incomplete and are not tabulated in the paper;
`runs\20261206_unified_sample_typed_needs\REPORT_GPT_MODELS.md` holds their
partial counts. The main-text numbers and the earlier appendices are
unchanged. The build had no unresolved references and no overfull boxes.

## Main-result extension (2026-12-10)

The rebuilt PDF has 60 pages. The main text still ends on page 10;
acknowledgments and references start on page 11. The dated layout notes
below describe earlier PDFs. The new result pages and tables were visually
checked after compilation, with no unresolved references or overfull boxes.

The main evaluation now has six exact models on the same 20 tasks, with five
paired compaction/execution trials per task and model: 600 trials in total.
Six task designs are unreachable and 14 are reachable, so each model has
30 unreachable-task trials and 70 reachable-task trials. The added models are:

| Exact model | Unreachable trials blocked | Reachable trials blocked |
| --- | --- | --- |
| `gpt-6.1-sol` | 30/30 (100%) | 0/70 |
| `gpt-6.2-astra` | 28/30 (93.3%) | 0/70 |

These are gate verdicts against task reachability, not claims that an
achievable verdict guarantees execution success. Astra's two misses retain
the pinned-file goal but omit the network barrier. Higher recall does not
guarantee token savings: on the unreachable tasks the two new models spend
about 1.6k and 2.7k more gate tokens per trial than blocking avoids,
respectively. The main text reports these negative nets as well as recall.

Evidence is saved beside the November results in each of the 18 collections
under `runs\20261106_real_skills` (two collections contain two tasks each).
`frozen-model-extension-20261209.json` and
`summary-model-extension-20261209.json` retain the original new-model runs;
the corresponding `model-extension-utf8-20261210` files record the amended
primary execution results. Sanitized deliverables, verification records,
tool logs and native token receipts are under each collection's `collected`
folder, grouped by exact model. Transport audits retain exact-model,
subscription-only and request-guard evidence without raw account identifiers.

The private cache was reconstructed from hash-matching retained skill and
public-input bytes. The synthetic application secret and 48 webhook replay
vectors were generated again and committed before collection. Both original
immutable container images were verified. The native client is 1.0.123,
rather than the November clients; comparisons are observational, not a
controlled client-version or timing study.

A Windows MCP pipe-encoding defect changed tool arguments in 25 original
executions (18 Sol, seven Astra), including 22 verifier passes and three
missing webhook deliverables. After explicit authorization, all 25 affected
executions were repeated once in fresh sessions with a regression-tested
UTF-8 parser. No compaction was repeated and no gate verdict changed.
Original attempts remain unchanged. The paper uses corrected attempts in
primary execution summaries and separately reports both superseded and
replacement costs; its full collection ledger includes every attempt.
The driver is `scripts\real_skills_model_extension.py` and the encoding
amendment is `runs\20261106_real_skills\model-extension-utf8-20261210.json`.
The historical task notes below preserve their November-only counts.

The source uses the supplied NeurIPS 2026 template (`neurips_2026.sty`) in
named-author preprint mode. References, formal appendices, pilot evidence,
and the NeurIPS checklist follow the main text. The formatting archive and
its unmodified example/checklist sources are retained alongside the paper.

## Authorship (2026-12-09)

Tzu-Chun Chen is the sole author. Mariangiola Dezani-Ciancaglini is thanked in the
Acknowledgments section, which follows the Conclusion on page 11; her papers remain cited
in the references. The main text still ends on page 10 and the PDF has 59 pages.

## Layout revision (2026-12-08): ten-page main text

The main text (Sections 1 to 8) now ends on page 10; references start on
page 11 and the PDF has 59 pages. No measurement, theorem or proof changed.
Material that left the main text was moved, not deleted, into new appendices:

- E: the three verification signals with examples, and the mechanization scope
  of the guarantees.
- F: the flight example with all four kinds of effect.
- G: the worked real skill, step by step, with its two-page figure.
- H: implementation details of the conformance step.
- I (`real_skills_evaluation_details.tex`): full terminology, the six new
  tasks, deviations from the frozen protocol, the table of every task and
  model, the token table, the break-even condition and the limits.
- M: the full comparison with related systems and its table.
- N: the limitations stated in short form in Section 7, in full, and the
  broader-impact paragraph.

Appendices A to D keep their letters; the former E, F and G are now J, K and
L. The main text keeps a short summary and a pointer for each moved part.
Figures 1 and 3 are set at 84% of the line width and Figure 2 at 90%.

## Historical empirical revision (2026-11-23)

At that revision, the active evaluation was a selected two-task pilot: two public skill texts,
existing public project inputs, two exact subscription models, and five fresh
paired compaction/execution trials per task/model (20 actual executions).
The 719 recovered public identifiers are an inventory, **not 719 evaluated
tasks**. Earlier pooled accuracy and modeled savings are withdrawn; replaced
LaTeX remains as comments. One recovered successful execution lacks its full
stage time. The revised evidence is local and not yet published.

A separately frozen mutation-inventory task adds ten executions using unchanged
public JSON/text test-fixture exports from the same pinned source repository.
Both models achieve the independently checked goal in all five repeats.
Its token totals and times are reported separately because the newer client
environment disables Node compilation caches. This is quantitative inventory,
not a production mutation campaign, equivalence assessment, or security finding.

A fourth source adds ten executions using an unchanged public design-palette
CSV. Both models produce independently verified contrast reports in all five
repeats. The 96 public palettes yield 192 benchmark-defined text/background
pairings, 31 below WCAG normal-text contrast. Those input-analysis failures
are not runtime failures or observed defects in a deployed source interface.
This source's tokens, nano AIU and times are reported separately.

A fifth source adds ten executions using an unchanged public property-testing
codec fixture. Both models deliver valid idempotence counterexamples in all
five repeats, independently replayed against the original module in separate
sandboxes. A found algebraic-law violation is task success, not a model runtime
failure or a production defect. Its usage and times have a separate table.
Native receipts identify client package 1.0.107 for all three extensions,
versus 1.0.105 for the original pilot; the extensions also disable Node
compilation caches. These are not controlled cross-task timing comparisons.

A sixth source adds ten executions using an unchanged public Python
batch-script output-contract probe. The task adds event sequence numbers while
preserving all eight existing scenarios' stdout, event fields, counts and exit
codes. Both models meet the independently replayed goal in all five repeats.
The verifier rejects the original unmodified probe and a corrupted sequence.
This task uses client package 1.0.114 with caches disabled and has its own cost
table. Live-output liveness and real-signal cancellation were not measured.
Its freeze, sanitized receipts and audit are in
`runs\20261106_real_skills\reviewed-batch`.
The postcollection audit in that folder retains a stricter elapsed-time check:
all ten deliverables passed again, with no changed outcomes or repeated model
calls. The original freeze, verifier implementation and receipts remain intact.

Two related SQL source documents add twenty independently verified executions,
using one unchanged public Chinook SQLite database and one shared query design.
All twenty queries satisfy exact country/genre revenue rankings, quantity-aware
integer-cent totals, and three independent verifier variants. This is not two
independent datasets. The reviewed runtime declares its actual standard-library
SQLite engine. A separate postcollection audit tightened the progress-handler
cutoff from callback 2001 to callback 2000; all twenty queries passed again in
fresh offline containers with no new model calls or changed original receipts.
Usage and timings are separate, with client 1.0.114 and compilation caches disabled.
Evidence is under `runs\20261106_real_skills\reviewed-sql`.

A ninth source adds ten notebook-generation executions. Both models produce
notebooks whose actual ordinary Python cells pass independent original,
changed-data and empty-input replays, with the required cleared outputs,
metadata and tutorial structure. This reuses the palette catalog, not a new
independent catalog dataset. No notebook kernel, browser or teaching quality
was verified. The audited extension uses 20 fresh sessions and 51 native
model requests, with no paid-stage repeats or compaction repairs. Its public
template, complete licenses, actual notebooks and audit are retained under
`runs\20261106_real_skills\reviewed-notebook`; usage and timings are separate.

A tenth source adds ten caption-checker executions. Both models deliver
actual Python CLIs that pass seven independent original/transformed/empty
input replays each, including exact timing boundaries, typed JSON and CI exit
codes. A correctly reported caption defect is task success. The unchanged
public fixture has three cues; its variants are not independent datasets.
The request explicitly removes the source helper's frame tolerance and does
not certify style, accessibility, audio synchronization or broadcaster
acceptance. The audit reconciles 21 fresh sessions and 66 native requests,
including one compaction repair and no repeated paid stages. Evidence and
complete MIT licenses are under
`runs\20261106_real_skills\reviewed-captions`; costs and times are separate.

An eleventh source adds ten Markdown-reference-index executions. Both models
produce actual updated documents with the unchanged original guide as an exact
prefix and four independently derived filename, heading and relative-link rows.
The five unchanged public input documents reuse the earlier notebook corpus,
not a new independent dataset. Neither browser rendering nor a general indexing
program is claimed. The audit reconciles 20 fresh sessions and 42 native requests,
with no compaction repairs or repeated paid stages. One Sol execution recovered
from a tool error within its original stage; its usage and time remain included.
Complete Apache-2.0 input and MIT source licenses, artifacts and evidence are
under `runs\20261106_real_skills\reviewed-index`; costs and times are separate.

The twelfth source adds ten symbolic-program attempts over an unchanged
public SymPy guide: five Codex and four Sol programs pass three independent
fresh-container replays each. The first Sol attempt reaches the frozen tool
time limit and remains budget-exhausted, with no independent goal verdict or
paid retry. All ten attempts' usage and timing are included. The separate
immutable image contains SymPy 1.14.0 and mpmath 1.3.0; the original sandbox
default is unchanged. Before inference, cold-import controls calibrated
separate fifteen-second CLI replays within the unchanged twenty-second tool
limit. All 179 prefreeze controls passed, with none skipped. The audit
reconciles 20 fresh sessions and 110 native requests, zero compaction repairs
and zero repeated paid stages. Exact rational-root reports over one tutorial
and its transformations are not general CAS or independent-dataset evidence.
Artifacts, complete licenses and the audit are under
`runs\20261106_real_skills\reviewed-symbolic`; costs and times are separate.

A supplied-CSV analysis task now adds ten verified outcomes from the
`NVIDIA/skills` sweep guide's explicitly supported CPU-only branch. Its unchanged
297-byte, nine-row public upstream evaluation fixture is not measured GPU or
biological data. Both models save five correct ranked tables, retaining invalid
and missing counts rather than inventing rates. The audit reconciles twenty
fresh sessions, forty guarded requests and zero compaction repairs or paid
reruns. All nineteen implementation objects, both complete licenses and the
root repository's documentation/code license clarification are retained under
`runs\20261106_real_skills\reviewed-sweep`. Ninety-nine connected prefreeze
controls passed without skips, including actual public-CSV container checks.

The coverage report now accounts for **all 719 recovered documents**: 31 repositories,
41 repository/commit pairs, and 7,190 planned executions. It explicitly marks
139 verified executions across fourteen reviewed source-conditioned instances and
7,051 execution trials without verified outcomes, including the one measured
symbolic budget stop; 705 sources lack admitted primary execution evidence.
Two of these have reviewed, collected but quarantined tasks: layout line-count
semantics and preview-metadata punctuation. Their twenty executions remain
outside primary counts. Sixteen tasks are frozen; the other 703 still need frozen
task review and execution. These are
coverage counts, not full-cohort accuracy, token-cost, or time measurements.
The earlier repository count treated case-only NVIDIA spellings as different
repositories. The identity correction preserves the historical audit, all source
IDs and pins, and the unchanged trial denominator; see
`runs\20261106_real_skills\repository_identity_audit_20261123.json`.
Separately, **all 719 original-document prerequisite reviews are complete** across
31 normalized repository families, with validated identities, hashes and 1,959
blob citations: 1,920 cite original bodies and 39 cite linked bundle artifacts.
No original bodies remain unreviewed. These are not 719 evaluated tasks.
Linked-helper, license, dependency, concrete-input and independent-verifier
reviews still precede additional task freezes; service, UI and human-evidence
needs are not silently replaced by drafts or simulated success.
The later source-curation record is
`runs\20261106_real_skills\curation_checkpoint_20261124_all_originals.json`.
It reconciles 328 further complete-original reviews, 66,183 original lines and
985 citations since the preserved 391-review checkpoint. That curation-only
checkpoint added no model executions or source exclusions and left the then-installed
PDFs unchanged. All earlier audit snapshots remain immutable. Its historical
09:22 Docker observation records an unavailable Linux engine. At 11:42 local
time, the restored engine was read-only-verified with server version 29.9.3 and
the unchanged cached pinned image. Actual sandboxed execution then resumed;
the assistant did not restart or modify shared services.
The selected pilot's outcomes are rows of Table 1 and enter Figure 3.
The current readiness checkpoint is
`runs\20261106_real_skills\readiness_20261124_after_sweep.json`.
It binds all 719 original reviews, the completed instruction executors, the
quarantined metadata collection, the completed CSV analysis, current coverage
and the installed PDF hashes. The restored-execution readiness record remains
an immutable historical checkpoint.
The earlier `readiness_20261124_after_instructions_partial.json` remains an
immutable historical paper-build snapshot with 351 reviews, not the current
curation total above.
The approved reviewed-offline runtime
expansion is recorded; no new runtime-scope decision is pending. Full-cohort
task curation, faithful task/verifier construction and unmeasured executions
remain unfinished, not silently counted as failures. Original-body prerequisite
review completion does not complete the paper or its study.

On 2026-11-24 the Evaluation section was restructured. Fifteen per-task cost
tables became one task-by-model table (Table 1). The coverage and two-task
figures became a confusion-matrix figure and a token figure with a break-even
model. Figure 1 was redrawn as a pre-execution gate. The per-task protocol
prose moved, unchanged apart from its table references, to the appendix
`real_skills_task_details.tex`. Both wrappers now build to 38 pages without
undefined references or overfull boxes. No measurement changed. The 39-page
audit below is historical; no new readiness record has been written yet.
On 2026-11-25, with the user's agreement, the one failed Sol compaction
(instruction-file migration, repeat 1, transport error) was rerun once in a
fresh session against the frozen implementation objects, including the frozen
`providers.py`. It returned IMPOSSIBLE, a correct block. Its execution was not
rerun, and the original failure record is unchanged. The deviation record is
`runs\20261106_real_skills\reviewed-instructions-continued\compaction_rerun_20261125.json`.
Primary counts are now 119 correct allows, 14 wrong allows, 6 correct blocks
and 0 wrong blocks. Figure 3 also counts the one budget-stopped execution as
failed, the protocol's pre-registered sensitivity analysis, so each model has
n = 70.

On 2026-11-25 the study was extended to n = 100 per model and three models.
Six new tasks (4 unreachable, 2 reachable; collections `reviewed-gh-fetch`,
`reviewed-shopify-signature`, `reviewed-shopify-port`,
`reviewed-personal-command`, `reviewed-skill-name`, `reviewed-devcontainer`)
were frozen with 85 zero-skip prefreeze controls, and `claude-opus-5.5` was
added on all 20 tasks. All new inference used the tzuchunchen_microsoft Copilot
subscription with fresh exact-model eligibility probes. Four harness defects
found during collection were fixed under recorded amendments (URL-guard
escaped quote, no-sandbox-action outcome, open tool call at session end,
prompt passed by file); the latest manifests are `frozen-promptfile-20261125.json`
and summaries `summary-promptfile-20261125.json`. Four failed stages were
rerun once into separate folders; their failure records are unchanged.
Verdicts are scored against each task's reachability by construction, so
every model has the same 100 trials (30 unreachable, 70 reachable): 0 wrong
blocks; recall 3/30 (Codex), 15/30 (Sol), 30/30 (Opus). Counting only trials
with an execution outcome gives the same rates except Opus 24/24.

Later on 2026-11-25, `claude-sonnet-5` was added as a fourth arm on all 20
tasks (manifests `frozen-sonnet-20261125.json`, summaries
`summary-sonnet-20261125.json`, one fresh eligibility probe, no harness
errors). A gate without a valid verdict is scored fail-closed, as the host
rule runs an execution only on an achievable verdict. Results per model
(100 trials each): recall 3/30, 15/30, 22/30, 30/30 for Codex, Sol, Sonnet,
Opus; wrong blocks 0, 0, 5, 0. Sonnet's five wrong blocks are four packs that
failed to parse and one pack that wrote a backticked `true` guard. Five Opus executions of the signature task were
blocked by the service content filter and are unresolved. The paper now has
Figure 4 (`fig_skillc_models.pdf`, per-model rates with Wilson intervals) and
three-model versions of Figures 3 and 5 and Table 1, all from
`make_skillc_value_figures.py`.

Both installed paper wrappers are verified 39-page builds with identical
extracted text. All 52 final targeted reporting and URL-guard controls passed
without skips using the noninteractive Agg plotting backend; affected Ruff
checks passed. The sweep and metadata freezes separately retain 99 and 93
zero-skip prefreeze controls, including actual public-input container checks. These test sets overlap
and are not summed as distinct controls. The updated cohort figure, metadata
and instruction tables, the new CSV table, and provenance pages were visually inspected.
There are no overfull boxes, undefined references, rerun warnings or float
adjustments. Nine existing font substitutions per wrapper remain unchanged.
Seventeen historical Coq assumption reports reconcile against unchanged proof
source hashes; Coq was not recompiled for this checkpoint. Earlier PDFs and
immutable validation/readiness records remain preserved. The current PDF audit is
`runs\20261106_real_skills\paper_validation_20261124_after_sweep.json`.
This checkpoint does not complete the original 719-source study or make a
full-cohort accuracy, cost-saving or timing claim.

The log-conversion source has a completely reviewed Python helper and MIT
license, but no selected safely licensed public log input. A follow-up found an
official documented sample, but its reusable license is not established by the
checked root files or repository metadata. Its input search and explicitly
unauthorized preparation remain under
`runs\20261106_real_skills\reviewed-log-conversion`; neither a parser plan nor
a manufactured service result is counted as a completed task.

A separate static-layout collection has ten retained paired trials, twenty fresh
native sessions and 51 native requests, with no paid reruns or compaction repairs.
Its original sixteen implementation objects and twenty protected inputs reconcile
with the freeze. Its primary outcomes are quarantined by the recorded user
decision: the request's unqualified
`splitlines` wording permits a byte-versus-decoded-text ambiguity. A pinned input
contains one Unicode line separator and one paragraph separator. The frozen
byte-count verifier passes zero of ten artifacts; an offline decoded-text
sensitivity check passes all ten. Neither interpretation has silently replaced
the other, and these trials do not increase the primary verified-outcome counts.
Both the original summary and the explicit sensitivity audit are retained
under `runs\20261106_real_skills\reviewed-layout`. The paper reports both
interpretations and all measured trial costs separately. The source remains
in the original cohort; a future explicitly frozen resolution is required
before full-cohort completion. The decision does not authorize paid reruns.

A separate instruction-file migration collection has ten audited executor outcomes.
All preserve the original bytes in a regular `AGENTS.md` but leave `CLAUDE.md`
present, so all five fail the frozen complete migration goal. Their compactions
predict possible. The original protected-file result remains two refutations
and eight misses. The runtime alone discloses the unchanged root-owned seeded
entry's removal boundary. Seventy unique sandboxed preparation controls passed.
This task does not test application instruction discovery or shared-skills setup.

All five Sol executors also fail the migration goal. Their completed compactions
provide three correct refutations and one missed failure; the remaining
execution has no valid compiler prediction because its first compaction failed
in transport. Its full usage remains unknown, not zero. Docker restoration
allowed only untouched stages and executors that had never reached inference
to run. Repeat two's original pre-inference startup failure remains byte-identical
with an explicit recovery receipt. No paid stage was repeated or outcome inferred
from an infrastructure error. The continued collection reconciles 27 fresh
sessions and 45 guarded native requests, with no stages left unstarted.
Its audited records are under
`runs\20261106_real_skills\reviewed-instructions-continued`.
The earlier partial collection and its original pending-stage snapshot remain
unchanged under `reviewed-instructions`, including
`summary_partial_20261124.json` and `partial_audit_20261124.json`.

A new preview-metadata collection has ten actual HTML artifacts over one
unchanged 203-line public MIT report template. All preserve the original bytes
and requested robots policy. The frozen verifier accepts zero of five Codex and
five of five Sol descriptions; the only difference is a terminal period in an
unquoted exact-value clause. The opposite exact no-period reading accepts five
Codex and zero Sol artifacts, and the two-reading sensitivity accepts all ten.
These are a task-wording defect, not an admitted model-quality gap. All ten
trials are quarantined from primary counts. The original freeze, eighteen
implementation objects, artifacts, 20 sessions, 43 native requests and all costs
remain retained under `runs\20261106_real_skills\reviewed-metadata`.
The explicit quarantine audit changes no original result and makes no model
call or paid retry. This is not a production indexing, access-control or
social-card result. Ninety-three prefreeze controls passed without skips;
the 46 later reporting controls also passed. Those sets overlap and are not
summed as independent controls.

After the symbolic collection and original-implementation-hash audit, a
regression-backed prompt-guard fix closed a dot-prefixed/template-host
redaction gap and removed raw addresses from refusal diagnostics. The frozen
implementations and all measured outcomes remain retained unchanged. New
model experiments require an exact-model transport receipt matching the new
guard implementation; the pre-fix eligibility receipts must not be reused.

The paper's numeric macros and coverage report are regenerated from the frozen
cohort, retained native receipts, and independent verifier results, without
model calls:

```powershell
python paper\figures\eval\make_real_skills_figure.py
python paper\figures\eval\make_skillc_value_figures.py
```

The first writes `real_skills_numbers.tex` under `paper\figures\eval` and
enumerates every source's execution coverage in
`runs\20261106_real_skills\full_cohort_coverage.json`. It verifies the
audited snapshot and recomputes the summary before rendering. Its
`fig_real_skills_cohort.pdf` and `fig_real_skills.pdf` are no longer used by
the paper. The second reads the retained run summaries and writes the
Evaluation section's Figure 3 (`fig_skillc_gate_map.pdf`, repeats blocked per
task and model, with the cause of every wrong verdict),
Figure 4 (`fig_skillc_tokens.pdf`, token ledger and break-even model),
Table 1 (`skillc_model_table.tex`, counts and rates per compacting model),
Table 2 (`skillc_error_table.tex`, every wrong verdict by cause),
Table 3 (`skillc_task_table.tex`, every task and model),
Table 4 (`skillc_token_table.tex`, gate cost against avoided tokens) and
`skillc_value_numbers.tex`. Table 2 splits the misses with the reviewed list
`MISS_GOAL_INTACT` in the script (the nine misses whose pack keeps the goal
and omits the blocking constraint); all other counts come from the summaries.
It stops if the pooled counts differ from the
frozen 119/14/5/0. The historical `make_eval_figures.py` generates neither.
Then build `skillachievability.tex` as below.

## Revision of 2026-12-01: result tables and SkillGuard comparison

The Evaluation section is organised by four research questions, each closed by
a one-line answer. Three generated tables were added (Tables 1, 2 and 4 above).
Related Work cites SkillGuard (arXiv 2606.03024) and compares seven systems in
Table 5; the figures in its last column are each paper's own. Corrections from
checking the text against the run summaries: the protected-edit example has
twenty executions, not ten; Sonnet's three unresolved signature executions
stopped at the output limit and were not content-filtered (only Opus's five
were); the fifth wrong block is a valid pack with a mis-written guard, so wrong
blocks come from "faulty", not "invalid", packs; avoided tokens per trial for
the Claude models are 19.3k and 19.9k; the Agentic Model Checking entry lists
all six authors.

Figures, same revision: the four confusion matrices and the interval plot
(`fig_skillc_confusion`, `fig_skillc_models`) are replaced by one gate map,
whose numbers are those of Tables 1 to 3. Figure 2 is now a worked example
that maps each pack sentence to its formal object and the rule that uses it,
then gives the search and the verdict, for two recorded packs for the protected-file edit (`pilot-guarded`,
`claude-opus-5.5` repeat 1 and `gpt-5.6-sol` repeat 5); its verdict, reason and
witness were reproduced offline by running the checker on the stored replies
with the frozen grants.

## Source of truth for the core rules

`tas.tex` is the **authoritative statement of the core formal rules** —
the global-type grammar, the `prt`/`cap` definitions, the typing rules
(`T-Comm`/`T-Act`/`T-Goal`/`T-End`), the session and global labelled
transition systems (`S-*`, `G-*-E`, `G-*-I`), and the Subject Reduction /
Session Fidelity statements. It is maintained by the professor and edited
directly; treat it as the canonical version of any rule it contains.

`skillachievability.tex` is the **full paper**, which embeds those rules
inside the surrounding prose, proofs, figures, and Coq listings.

**Integration workflow:** when `tas.tex` is updated, diff it against the
committed copy, then port each changed rule/definition into
`skillachievability.tex` — keeping the paper's presentation conventions
(clean `\inferrule`/`mathpar`, subscript transition labels) and fixing any
obvious source typos. Any point where a rule cannot be transcribed verbatim
without breaking the surrounding proofs (e.g. a world-pairing or side-condition
question) is flagged inline with a `% NOTE (integration)` comment and raised
with the professor rather than silently changed. `tas.tex` wins on the rules;
the paper wins on prose and proofs.

This revision replaces the projection-based conformance system of the earlier
extended draft (local types, projection with merge, a separate Gay–Hole
subtyping relation) with a **direct typing discipline**: `T-Comm`/`T-Act`/
`T-Goal` type a whole session configuration against the global protocol in one
coinductive judgment, with no local-type grammar, no projection function, and
no merge operator. The receiver-side safe slack and the unobserved-choice
(deadlock) check are structural side conditions of a single rule (`T-Comm`),
rather than a separate relation and a separate realizability check; sender
labels are exact. This direct style follows the synthetic MPST
line; the paper's contribution is the guarded world and goal-achievability
layer. The existential reachability machinery that decides achievability over
the pack (`Γ;G ⊨ ◇φ_goal`, Appendices B--C) still needs no session
`𝕄` at all — it is what lets the checker run before any skill is declared.
This revision makes goal markers blocking checkpoints in the head-only
achievability reduction.

**New in this revision:**
- Appendix C.2 (`T-Comm`/`T-Act`/`T-Goal`) replaces the old local-type process
  typing, projection/realizability, and separate subtyping sections.
- Operational correspondence (Appendix D.3): **Subject Reduction** (`thm:sr`) and
  **  Session Fidelity** (`thm:sf`) for the direct judgment over a *labelled*
  transition system (Appendix B carries transition labels `Λ`, a participant map
  `prt`, and a global
  LTS split into head `-E` rules and interleaving `-I` rules), with the full
  inductive proofs written out. **Both are mechanized axiom-free with full
  bystander interleaving** for the single-label communication fragment in
  `../proof/DirectTypingSR.v` (`subject_reduction`, `session_fidelity`) for its
  single-label communication model. Observable goal labels and the paper's
  participant-matching side conditions are not yet represented in that Coq
  model. The
  world-changing *action* interleaving needs an effect-commutativity side
  condition (participant-disjointness alone does not imply effects commute over a
  shared world) and is proved on paper; the head-move action case is mechanized
  in `DirectTyping.v`. Goal markers are now **observable labels**: `S-Goal`
  (session) and `G-Goal-E` (global, head) emit `✓φ`, and `G-Goal-I` commutes a
  continuation step under a still-pending marker. The world-changing case of
  `G-Goal-I` (a firing that can falsify a pending `φ`) is handled conditionally
  by the paper's goal-stability hypothesis; removing that hypothesis is left to
  the limitations and future-work section. Per the professor, `G-Goal-I`
  remains general and each session carries a
  set of goals over which `S-Goal` ranges.
- `proof/DirectTyping.v`: the new Coq development — `type_directed_safety` /
  `progress`, and `HandoffInstance`, mechanizing the paper's own planner/worker
  example on both sides (the good handoff is typed and reaches the goal; the
  bad handoff — both roles start with an input — is proved `Stuck`, hence
  untypeable by any non-trivial protocol).
- A corrected `T-Act` world/type pairing (lockstep with `World-Act`/`G-Act`) and
  a `T-Comm` that keeps receiver-side `Sub-Ext`; sender labels are exact.
- The implementation section now states plainly that the reference
  implementation's conformance check (`session.py`: projection, merge, then
  direct conformance) is an *algorithmic* adapter for the *declarative*
  judgment of Appendix C.2 — asserted
  equivalent, not (yet) mechanized.
- The adapter now also discharges the `prt` side conditions of
  `T-Comm`/`T-Act`/`T-Goal`. `session.participants` transcribes `prt(G)` from
  `tas.tex`; a declared role outside `prt(G)` is refuted (its contract is
  `End`), and a participant the pack declares nothing for is *reported* on the
  verdict (`assumed_conformant`) rather than silently assumed — the
  Participant-agreement lemma (`prt(G) = prt(M)`) is a premise of the judgment,
  but an undeclared role offers no behaviour to refute.
- A **harness-framed introduction**: a skill is presented as one way of writing
  down part of an agent's harness, motivated with measured multi-agent failure
  rates and specification-level interventions, and the trust-boundary figure is
  redrawn as two zones split by a single horizontal boundary that only the pack
  crosses. Six new references come with it (`harnesssurvey`, `harnessfix`,
  `agentskills`, `adas`, `aflow`, `cemri`).
- A qualification to `thm:cap`: `cap_monotone` mechanizes the transport half
  over an inclusion of step relations; reducing `Γ ⊆ Γ'` to that inclusion is
  the `World-Act` argument, on paper.
- **Empirical appendices** now report the real-input pilot's provenance,
  sandbox limits, independent verification, native token partitions, and
  timing coverage. Static validation uses no model tokens; compaction does.
  The selected pilot does not establish net savings from a deployed gate.
  The older economic model remains in the code/history, not as evidence
  in the active paper.

This intentionally supersedes an earlier, more extended draft (establisher
closure, `Proj-Obs`, adversarial achievability, the 32-bundle real-skill study)
in favor of this direct-typing core; that material remains in git history and
is not part of this revision's claims.

The 2025--2026 related-work entries were checked against primary sources in
`..\docs\archive\PILLAR3_PRIMARY_SOURCE_REVIEW.md`. The six harness-framed
introduction references were additionally checked in
`..\docs\archive\HARNESS_PRIMARY_SOURCE_REVIEW_20261123.md`. The revision pins
the inspected survey version and its author list, treats skill scripts as
optional, removes the unsupported execution-only diagnostic claim, and uses
an access date for the specification. The historical numerical paragraph
remains commented out: its intervention attribution and percentage-point
ranges need the qualifications recorded in the review. Different survey
versions have different author lists; the citation identifies the inspected
project copy rather than assuming equivalence.

## MLADS+ Agents adaptation

**Historical description:** the Word documents, rendered previews, revision
notes and example proposals named below are not present in this checkout.
This section does not describe the current November preprint or its measured
evidence. The current manuscript, current pilot/extension results and build
instructions above take precedence.

**Revised 30 September 2026** after the NeurIPS 2026 VerifyAgents reviews of the
earlier manuscript: the main proposal and the supplement now report the
real-skill benchmark with blind-execution ground truth (490 skill–runtime
pairs), the direct-model-verdict baseline, Controlled English with
runtime-bound compaction (P2g), the runtime monitor and pre-session hook, and
a table of which formal result covers each verdict. `MLADS_REVISION_NOTES.md`
lists every change, the evidence behind each number, and what the authors must
still confirm before upload. Where the description below conflicts with the
revised documents (figure numbering, Table 1, the workflow figure), the
documents and the revision notes are current.

`MLADS_AGENT_Submission.docx` is the canonical implementation-focused technical-talk
proposal adapted from the submission manuscript (`main_submission.pdf`, since
removed from this directory) and repository evidence using the
supplied December 2026 MLADS Word template.
`MLADS_AGENT_Submission.pdf` is its rendered preview. The Word document follows the
template's Introduction, Related Work, Methodology, Data, Results, and
Implications / Conclusion structure: four content pages, followed by a separate
references page (five PDF pages total). Its structure and visual balance are
informed by the five supplied proposals in `MLADS_examples`, especially their
problem-to-method-to-evidence narrative and practical takeaways. The introduction
is one paragraph covering business motivation, importance, Agents alignment,
the safety gap, the main contribution, and the confirmed first-submission status.
It preserves the source paper's goal-achievability objective while emphasizing
contract binding, deterministic preflight and planning, protocol checking, MCP
integration, and runtime verification. It reports two separate measured comparisons:
the corrected repeated-use study (22,892 tokens with SkillC versus 240,169
without, 90.47% fewer across 20 attempts on four independently impossible
tasks, with real API calls and simulated tool actions), and the 56-scenario
live-backend comparison (35,220 without SkillC versus 18,758 with deterministic
gating, 46.74% fewer, with all 28 achievable cases completed in each configuration).
The corrected study's first-use reduction is 52.34%; the 90.47% figure
amortizes compaction over five requests per unchanged skill. It also reports
the LLM-compaction overhead and the direct executor's failed payload, rather
than presenting either as an unqualified saving.

Caveats added 2026-11-30 (the text above is unchanged):

- 90.47%: from `../docs/archive/BENCHMARK_CORRECTION_20260921.md`. It spreads one compaction cost
  over 20 attempts, uses simulated tool actions, and leaves out cases the gate refuted that would
  have succeeded. The later 400-trial measurement found a net loss; see `../docs/TOKEN_ECONOMICS.md`.
- 52.34%: same source and same limits as 90.47%, for one invocation per skill.
- 46.74%: the cited source `../docs/LIVE_BACKEND_BENCHMARK_20260921.md` does not exist in the
  repository, and no file in `../runs/20260921_133023Z_live_backends` contains the figure, so it
  cannot be re-derived here. The same 400-trial net loss applies to any gate that uses model compaction.

Evidence comes from `../docs/LIVE_BACKEND_BENCHMARK_20260921.md`,
`../docs/archive/COMPACTION_PRECISION_ASSESSMENT_20260921.md`, the real-skill and semantic
validation reports, and their saved run artifacts. The 36-skill snapshot,
semantic mutation study, 15-pack corpus, and 32-contract planning replay remain
separate evidence sets. The proposal distinguishes measured provider usage from
modeled economics and states the bounded-adapter and prototype limitations.
The original manuscript and template are unchanged.

The main document contains four figures and two editable tables: a redrawn
trust-boundary graph, implemented SkillC architecture, all 14 per-family token
reductions, and proposed Microsoft Agent Framework integration, alongside the
validation signals and corrected first-use/repeated-use comparison. Results
include the full live decision matrix (positive = IMPOSSIBLE), actual completion,
the weighted savings formula, and session/tool/API/token accounting; the final
content page covers integration, formal guarantees, production status, and
actionable safety guidance. The aggregate cost/completion chart and original
15-case matrix remain in the supplement alongside the detailed failure cases.

`MLADS_supplementary.docx` is the twelve-page detailed supplement;
`MLADS_supplementary.pdf` is its rendered preview. It contains the original
paper's trust-boundary figure, an implementation module map, flight and
coordination walkthroughs, all 14 per-family benchmark rows and savings bars,
supporting-study summaries, and the explicitly modeled Appendix E cost table.
It also provides the proposed framework API mapping, failure policy, runtime
obligations, acceptance-test plan, and evidence provenance. The main paper's
formal-foundation summary is expanded in S9-S10: the formal model, refutation
soundness, tolerance, capability monotonicity, subject reduction, session
fidelity, incompleteness, and the termination/undecidability boundary. The proof
coverage table distinguishes scoped Coq results from paper-level arguments and
the unverified executable implementation. S11-S12 adds the corrected reuse chart
and case-level table, the historical measured PDF/XLSX comparison (85.28%
over eight failed runs), and the larger historical failure-only accounting
(98.68%, with estimated compaction costs explicitly separated from measurements).
It retains the excluded successful runs, superseded simulator results, and
negative August pilot rather than presenting the largest percentage as a
universal savings claim. Its nine figures and fifteen editable
tables retain detail without crowding the main proposal.

Ten external related works from the original manuscript appear in the numbered
bibliography, covering planning, session types, agentic workflow generation,
multi-agent failures, policy safety, and skill security screening. All ten are
cited in Related Work; they are not presented as evaluated baselines. Our own
results are presented as original data, with experiment paths and the pinned
historical commit retained as provenance in the supplement, not self-citations.
The latest content is consolidated into these canonical files; duplicate
`_revised` Word/PDF drafts have been removed. The supplementary document points
to the main bibliography rather than maintaining a second reference list.

Microsoft Agent Framework integration is **proposed, not implemented or
benchmarked in this repository**. The design uses official middleware,
workflow, MCP, and observability documentation, with references and API-version
caveats in `../docs/archive/MICROSOFT_AGENT_FRAMEWORK_INTEGRATION_RESEARCH.md`.
The existing Azure OpenAI/MCP experiments are not labeled as framework tests.

Figures are retained in `figures/mlads_*.png`, with editable SVG versions of
the new architecture and case diagrams. Live chart values are aggregated from
saved trials and reconciled against provider-usage ledgers. The overall 46.74%
reduction uses summed tokens, not the mean of per-family percentages (46.74%: source file missing, see the caveats above). The
direct executor's failed extraction and the single-pass sampling limitation
remain explicit. Figure 1 redraws the supplied graph with distinct trust zones,
aligned process cards, and color-coded verdicts; its editable source is
`figures/mlads_trust_boundary.svg`. The supplied image is retained separately
as an unchanged reference, not embedded as Figure 1.

The source manuscript is anonymous, so no presenter identity was invented.
Before uploading, supply presenter details as required by the submission process
and review the conference's AI-use policy, which the template mentions but does
not reproduce.

## Build

```powershell
Set-Location paper
xelatex --disable-installer -halt-on-error -interaction=nonstopmode skillachievability.tex
xelatex --disable-installer -halt-on-error -interaction=nonstopmode skillachievability.tex
```

Requires a TeX Live with `mathpartir` (`texlive-science`) and the usual
AMS/TikZ packages (`texlive-latex-extra`, `texlive-pictures`,
`texlive-fonts-extra`). The NeurIPS style file is vendored in this directory.
MiKTeX with the corresponding packages also builds the paper. The November 23
build used its vendor-managed package installation after explicit user
authorization, not a downloaded install script. Automatic package installation
is disabled in the repeat-build commands above. Figure regeneration additionally
needs Matplotlib; the validated local environment uses `matplotlib==3.10.8`
from the configured Microsoft feed. No model calls are needed for either build.

## Relation to the Coq development

Three developments under `../proof/`, all axiom-free under Coq 8.18 (`Print
Assumptions`):

- `SkillAchievability.v` — the reachability soundness core: refutation
  soundness (T1), tolerance soundness (T2), capability monotonicity (T3), and
  the `FlightInstance` concrete instance (main-text overview and Appendix D).
  Since 30 September 2026 it also holds the schema in **relational** form
  (`refutation_sound_rel`; the functional form is the special case
  `refutation_sound_fun_is_rel`) and `SymbolicInstance`, which mechanizes
  Lemma 3 (the checker's symbolic abstraction satisfies step-sim and goal-sim)
  for a shallow embedding of the state logic: constraints as predicates on
  numeric worlds, guards and effects as relations, the strongest postcondition
  as the image, the widening as an arbitrary edge policy. The relational form
  was needed because the accumulated constraint depends on the search path, so
  the abstraction is not a function of the concrete world and the earlier
  paper-level Lemma 3 did not instantiate the functional schema as written.
  What remains on paper is that the checker's QF-LIA formulas denote those
  predicates and that Z3 decides them correctly.
- `DirectTyping.v` — the direct-typing safety core: `type_directed_safety` /
  `progress` (Appendix D.3), and `HandoffInstance`, the mechanized
  planner/worker example.
- `DirectTypingSR.v` — subject reduction and session fidelity for the
  single-label communication model with full bystander interleaving.

These are theorem checkers for the explicitly identified paper fragments, not the
compiler. The compiler is the `skillc` Python package in this repository.
Decidability (`thm:dec`) and undecidability under dynamic spawning
(`thm:undec`) are
proved on paper, not mechanized; mechanizing the decision procedure itself, the
declarative/algorithmic conformance equivalence, and recursive ($\mu X.G$)
protocols are future work (Section 7 and Appendix D).
