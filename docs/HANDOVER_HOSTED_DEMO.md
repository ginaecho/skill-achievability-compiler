# Handover: the question demo with a real model, and a web URL for it

[Documentation index](README.md)

Written 2026-12-02 by the agent that worked in a cloud session, for the agent that continues on
the owner's Windows laptop. Branch: `claude/gifted-albattani-a2wu26`. Read `CLAUDE.md` first; its
two rules (no URL in any model prompt, test only in a sandbox) apply to everything below.

> **Update (later on 2026-12-02): Act 1 "A question" is removed from the demo.** The owner
> wanted it gone: it showed question answering, not what skillc does. Act 1 of
> `demo/skillc-check-and-monitor` is now "Compaction": the paper's flight example, one fixed
> pack (`compaction/flight.json`, written by hand and labelled so) parsed, bound to the
> environment's grants and checked at each request, with no model call (`GET /api/compaction`).
> Gone from the demo: `questions/` (examples and recordings), the question routes, `--llm`,
> `--llm-provider`, `--llm-model`, `--record-questions`, typed questions in the hosted demo and
> their variables. `scripts/question_frontend.py`, `scripts/question_eval.py` and
> `benchmark/questions/` stay; the demo no longer imports or stages them. Hosted real runs are
> unchanged (`SKILLC_DEMO_REAL_RUNS=1`, `SKILLC_ALLOW_MODEL_CALLS=1`, `AZURE_OPENAI_ENDPOINT`).
> Sections 2.2, 3 and 4 below describe the earlier question act and are kept as history; the
> steps that record or check the demo's questions no longer apply.

## Contents

- [1. What the owner wants](#1-what-the-owner-wants)
- [2. What has been done (all pushed)](#2-what-has-been-done-all-pushed)
- [3. What to do next](#3-what-to-do-next)
- [4. Open questions for the owner](#4-open-questions-for-the-owner)
- [5. Where things are](#5-where-things-are)

## 1. What the owner wants

1. The demo must not contain logic written by hand for a specific question. For the gas-station
   question ("10-minute walk, 20-minute drive, walk or drive?"), a model has to turn the question
   into logic, and the checker has to decide it. The method must be general, and this case must
   work.
2. The demo must be reachable at a web URL and still run with a real model behind it.
3. The model is either an Azure AI Foundry deployment (API) or the owner's GitHub Copilot CLI
   subscription.

Point 1 is built but **not yet proven**: no real model has run it. Point 2 is not started.

## 2. What has been done (all pushed)

### 2.1 Goal check on a building graph (`c131f3b6`)

* `src/skillc/env/twin_goal.py`: "can every room be set to N degrees Celsius?" For each room it
  reads the set point, limits, unit, BACnet reference and policy from the graph, writes one
  Controlled English document with the numbers in it, and the checker decides. No model.
* CLI: `skillc twin rooms examples/building-twin/rooms-25.trig --to 25` (2 of 8 rooms).
* `apps/skillc-here`, tab "2 · A graph": a goal panel above the drawing (`/api/twin/rooms`).
* Tests: `tests/test_twin_goal.py`.

This part is finished. It is listed so that you do not redo it.

### 2.2 Act 1 of `demo/skillc-check-and-monitor`: logic written by a model (`6a93a795`)

* The hand-written document (`riddle_ce`, with `refuel` requiring `car_at_station`) is deleted.
  A test fails if such words return to `app.py`.
* `scripts/question_frontend.py` does the work. One model call names the options and the unstated
  purpose; one call per purpose writes a Controlled English document; the checker decides each
  option; a fixed rule gives the answer. Its prompts name no demo question.
* `app.py`: `ask_model` (model steps only), `question_view` (parses the documents and checks them
  on every request), `ask` (live, or from a recording), `record_examples`.
* A recording (`questions/recorded/<key>.json`) holds what the model wrote, with provider, model,
  date and token counts. It holds no verdict. A question with no recording and no live model is
  refused with a message; nothing falls back to a template.
* `questions/examples.json`: three question texts and two extra purposes for the first. Inputs
  only.
* `benchmark/questions/heldout.json`: 13 questions, committed before any model run. Item 1 is the
  gas-station question. **Do not tune prompts on this set.** `benchmark/questions/dev.json` is the
  set to develop on.

### 2.3 Providers (`11be6dd9`)

The question front end, `scripts/question_eval.py` and the demo accept three providers:

| Provider | Needs | Default model |
|---|---|---|
| `azure-openai` (default) | `AZURE_OPENAI_ENDPOINT`; `AZURE_OPENAI_API_KEY` or an `az login` | `gpt-5.4` |
| `copilot` | Copilot CLI installed (Windows per-user install), `gh` signed in as `--gh-user` | `gpt-6.2-sol` |
| `anthropic` | `ANTHROPIC_API_KEY` | the provider's |

`copilot` sends each prompt as one tool-free session through `copilot_text_session` in
`skillc.frontend.providers`, keeps a receipt per call under `runs/*_question_copilot_*/`, and
refuses a session that does not report subscription inference.

### 2.4 What was verified, and how

* With a stub in place of the model: 83 tests pass in `tests/test_question_frontend.py`,
  `tests/test_check_and_monitor_demo.py`, `tests/test_copilot_provider.py`,
  `tests/test_urlguard.py`. The page was opened and screenshotted with a stub recording.
* **Not verified:** any real model call. The cloud session had one Anthropic key, and the service
  refused it as invalid twice. So there is no recording, no evaluation result, and Act 1 currently
  refuses the gas-station question when started offline.
* The full test suite was not run; only the suites named above and the twin and skillc here
  suites.
* `ruff` reports two findings in `demo/skillc-check-and-monitor/app.py` that were there before
  these changes.

### 2.5 A known weakness to report honestly

The one worked example in the world-model prompt (a ferry that does not carry bicycles) has the
same shape as the gas-station question: an object that must come along. If the gas-station
question passes, that alone does not show generality. The held-out items with other shapes
(closing time, size limit, cash limit, seat count, a card that is needed, a person who must be
present, order of two actions) are the evidence. Report them per item.

## 3. What to do next

### Step 1. Prove the case with a real model (before any hosting work)

This is a model run. The owner agreed to "record the three demo questions and evaluate the 13
held-out questions". Confirm with the owner before running more than that.

```powershell
git fetch origin; git switch claude/gifted-albattani-a2wu26
pip install -e ".[dev,twin]"
python -m pytest tests/test_urlguard.py tests/test_question_frontend.py tests/test_check_and_monitor_demo.py -q

$env:SKILLC_ALLOW_MODEL_CALLS = '1'
# Copilot subscription:
python demo/skillc-check-and-monitor/app.py --record-questions --llm-provider copilot --gh-user ginaecho
python scripts/question_eval.py --set benchmark/questions/heldout.json --provider copilot --gh-user ginaecho
# or Azure AI Foundry (set the endpoint in the shell, never in a file):
#   $env:AZURE_OPENAI_ENDPOINT = '<the endpoint>'
#   python demo/skillc-check-and-monitor/app.py --record-questions --llm-provider azure-openai --llm-model <deployment>
#   python scripts/question_eval.py --set benchmark/questions/heldout.json --provider azure-openai --model <deployment>
```

Then:

1. Read what `--record-questions` printed. For the gas-station question the expected result is:
   purpose "refuel the car", `walk` IMPOSSIBLE, `drive` ACHIEVABLE. If the model wrote something
   else, **do not edit the recording and do not add a rule for this question.** Report what it
   wrote. A prompt change is allowed only if it is general, is developed on `dev.json`, and the
   held-out run is repeated afterwards and reported as a second run.
2. Read `REPORT.md` in the evaluation's output folder (`runs/<stamp>_question_frontend/`). Report
   the front end and the plain model side by side, per item, including failures.
3. Commit `demo/skillc-check-and-monitor/questions/recorded/*.json`. Do not commit `runs/` unless
   the owner asks. `tests/test_check_and_monitor_demo.py` checks every committed recording.
4. Start the demo (`python demo/skillc-check-and-monitor/app.py`) and look at Act 1 in a browser.

The Copilot path has never run against the real CLI from this code. If
`copilot_text_session` fails, read the receipt folder it names before changing anything.

### Step 2. Decide the shape of the web URL with the owner

The two model sources lead to two different designs. Ask the owner which one is wanted; do not
build both.

**A. Hosted on Azure (recommended for a URL other people open).** The pattern exists:
`demo/skillc-a365-demo/deploy/` (Dockerfile, `build_context.py`, README with the resource names)
ran that demo on Azure Container Apps with `SKILLC_DEMO_HOSTED=1` (deleted on 2026-12-14; the README recreates it). The model must then be the
Azure AI Foundry deployment, called by the server. The Copilot subscription cannot serve a hosted
app: it is a personal sign-in, and the guarded transport needs the Windows install of Copilot CLI.

**B. The laptop serves the page through a tunnel.** The app keeps running on the laptop, so the
Copilot subscription and the "this machine" task work. This exposes a process on the laptop to
whoever has the URL. The app has no sign-in and refuses any request whose Host is not the
loopback name, on purpose. Do this only with an authenticated, private tunnel and the owner's
explicit agreement.

A mixed form is reasonable: record with Copilot on the laptop (Step 1), host on Azure with the
recordings for the examples and Foundry for typed questions.

### Step 3. Hosted mode for `demo/skillc-check-and-monitor` (design A)

Nothing of this exists yet in this demo. Follow `demo/skillc-a365-demo/app.py` (search `HOSTED`).

1. `SKILLC_DEMO_HOSTED=1`: bind `0.0.0.0:$PORT`, do not open a browser, and replace the loopback
   Host check with the hosted host name.
2. Turn off what only makes sense on the viewer's machine: `--real` runs (`/api/real/run`), the
   "this machine" task and its probe, anything that starts a program. Acts 2 and 3 on the recorded
   tenant export stay.
3. Live questions spend the owner's money and reach a model with text typed by strangers. Before
   the URL is public, add: sign-in (Container Apps authentication with Entra, as the a365 README
   describes) or at least a per-address rate limit and a daily call cap; a timeout per question;
   the existing 600-character limit; no storage of typed questions. Keep one replica: z3 is behind
   a lock.
4. Credentials: `azure_openai_chat` reads `AZURE_OPENAI_API_KEY`, or else asks the Azure CLI for a
   token. A container has no Azure CLI, and a managed-identity token path is **not implemented**.
   Either store the key as a Container Apps secret, or add a managed-identity path to
   `skillc.frontend.providers` (preferred; keep it inside that module so the URL guard still
   wraps every request). The opt-in `SKILLC_ALLOW_MODEL_CALLS=1` must be set on purpose on the
   container, by the owner's decision.
5. Every model request must keep going through `skillc.frontend.providers`. The rule exists
   because Microsoft Defender for AI raised an alert on this Azure resource on 2026-10-16. A
   public text box makes this more important, not less.
6. Add a `deploy/` folder beside the demo: a Dockerfile, and a `build_context.py` that stages only
   what the app reads (`src/skillc`, `scripts/question_frontend.py`, the demo folder, the files
   Acts 2 and 3 load). Do not put `benchmark/questions/heldout.json` in the image.
7. Tests with stubs for hosted mode: the local-only routes answer "not available", the rate limit
   and cap hold, no model is called without the opt-in.
8. Deploying creates and changes cloud resources. Get the owner's go-ahead for the deploy itself,
   and never point any run at a live tenant: the Azure tenant in Acts 2 and 3 stays the simulated
   one.

`apps/skillc-here` (the building graph and the room goal) needs no model for the graph tab. If
the owner wants it at a URL too, the same hosted switch applies, with tab 1 (this machine) and the
native runs turned off.

## 4. Open questions for the owner

* Design A, B or the mixed form?
* Public URL or sign-in?
* Which Foundry deployment, and a spending cap for typed questions?
* Is the default Copilot model `gpt-6.2-sol` still the one to record with?

## 5. Where things are

| What | Where |
|---|---|
| Question front end, prompts, answer rule | `scripts/question_frontend.py` |
| Evaluation against the plain model | `scripts/question_eval.py` |
| Act 1 (compaction) server code | `demo/skillc-check-and-monitor/app.py`, section "act 1: compaction" |
| Act 1 page | `demo/skillc-check-and-monitor/static/index.html`, `renderCompaction` |
| Act 1 example (skill, request, grants, pack) | `demo/skillc-check-and-monitor/compaction/flight.json` |
| Question sets | `benchmark/questions/dev.json`, `heldout.json` |
| Providers and the URL guard | `src/skillc/frontend/providers.py`, `urlguard.py` |
| Existing hosted demo to copy from | `demo/skillc-a365-demo/deploy/` |
| Room goal check | `src/skillc/env/twin_goal.py` |
