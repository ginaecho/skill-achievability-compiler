# Hosted demo (Azure Container Apps)

https://skillc-check-and-monitor.lemonbay-f30b1bef.swedencentral.azurecontainerapps.io/
(Entra sign-in, this tenant only). Deployed 2026-12-02, image tag `20261202b`. Names in angle
brackets below are placeholders for these names. The commands create and change cloud
resources; run them only on purpose.

| Resource | Name |
|---|---|
| Resource group | `rg-skillc-demo` (swedencentral), shared with `skillc-a365-demo` |
| Container registry | `acrskillcdemo` (admin user off; the app pulls with its system identity) |
| Container Apps environment | `cae-skillc-demo` |
| Container app | `skillc-check-and-monitor`: 0.5 CPU, 1 GiB, **exactly one replica** (0 to 1) |
| Azure AI Foundry resource and deployment | `foundary-tzuc06` (`rg-tzuc06`), `gpt-5.4`; the app's system identity has "Cognitive Services OpenAI User" on the resource |
| Entra app | `skillc-a365-demo`, app id `7556ea51-0424-415b-8c53-df1ab2b5238e`, shared with the other demo; the secret named `check-and-monitor` ends 2026-12-30 |

Typed questions and real agent runs are on (`SKILLC_ALLOW_MODEL_CALLS=1` and `SKILLC_DEMO_REAL_RUNS=1` on the container), with the default limits.

The image runs `app.py` with `SKILLC_DEMO_HOSTED=1`: it binds `0.0.0.0:$PORT` (8000), never
opens a browser, answers only the host names in `SKILLC_DEMO_ALLOWED_HOSTS`, and turns off what
reads the server's machine or needs a personal sign-in (the "this machine" task and its probe,
`--record-questions`, the Copilot provider and the Copilot CLI engine). Real agent runs are off
unless switched on (see "Real agent runs" below). Act 1 answers the example questions from
`questions/recorded/` with no model call. Acts 2 and 3 run on the recorded, simulated tenant.

**One replica is required**: z3 runs behind a lock in the process, and the rate limit and the
daily cap are counted in memory. Two replicas would double the cap.

## Build and update

```bash
python demo/skillc-check-and-monitor/deploy/build_context.py <new-empty-dir>
az acr build -r <registry> -t skillc-check-and-monitor:<tag> <new-empty-dir>
az containerapp update -g <resource-group> -n <app-name> \
  --image <registry>.azurecr.io/skillc-check-and-monitor:<tag>
```

First creation (once):

```bash
az containerapp create -g <resource-group> -n <app-name> --environment <environment> \
  --image <registry>.azurecr.io/skillc-check-and-monitor:<tag> \
  --registry-server <registry>.azurecr.io --registry-identity system \
  --system-assigned --ingress external --target-port 8000 \
  --cpu 0.5 --memory 1Gi --min-replicas 0 --max-replicas 1 \
  --env-vars SKILLC_DEMO_ALLOWED_HOSTS=<app-host-name>
```

`build_context.py` stages only what the app reads: `src/skillc`, `scripts/question_frontend.py`,
the demo's `app.py`, `real_runs.py`, `sim_tenant.py` (the simulated tenant of a real run),
`hook_wrapper.py`, `static/`, `tasks/`, `questions/examples.json` and `questions/recorded/`, the
environment file the tasks load (`examples/environment/contoso-contributor.env.json`), and
`deploy/selfcheck.py` (staged as the demo's `selfcheck.py`). It never copies the benchmark
question sets (in particular `benchmark/questions/heldout.json`), `runs/` or docs, and it fails if
such a file is staged. The Dockerfile pins `z3-solver` and `pyyaml`; the build installs them from
the package index the build is configured with.

The Dockerfile then runs `selfcheck.py` as the app's non-root user: it plays one real run of the
"monitor" scenario and one of the "check" scenario with a stub in place of the model (every
model route of `skillc.frontend.providers` is replaced by one that fails, and the model
variables are removed first), and the build fails unless the shims work on Linux, the agent
alone shows both harmful effects, the lane with skillc refuses both harmful commands, the
IMPOSSIBLE check launches nothing, and no run folder is left behind.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `SKILLC_DEMO_HOSTED` | `1` (set in the image) | hosted mode |
| `PORT` | `8000` | the port the server binds |
| `SKILLC_DEMO_ALLOWED_HOSTS` | empty: **the app refuses to start** | comma-separated host names the app answers (the app's host name, and a custom domain if any) |
| `SKILLC_ALLOW_MODEL_CALLS` | unset: typed questions off | `1` turns on typed questions (the owner's decision; it spends money) |
| `AZURE_OPENAI_ENDPOINT` | unset | the Foundry resource root, needed for typed questions |
| `AZURE_OPENAI_DEPLOYMENT` | the front end's default | the deployment typed questions use |
| `AZURE_CLIENT_ID` | unset | client id of a user-assigned identity; unset uses the system identity |
| `SKILLC_DEMO_RATE_PER_CLIENT` | `5` | typed questions per address per window |
| `SKILLC_DEMO_RATE_WINDOW_SECONDS` | `600` | the rate-limit window |
| `SKILLC_DEMO_DAILY_QUESTION_CAP` | `50` | typed questions per UTC day that reach the model, for all viewers together |
| `SKILLC_DEMO_MAX_CONCURRENT_QUESTIONS` | `2` | typed questions in flight at once |
| `SKILLC_DEMO_QUESTION_TIMEOUT_SECONDS` | `120` | wall-clock limit per typed question (and per model call) |
| `SKILLC_DEMO_REAL_RUNS` | unset: real runs off | `1` turns on real agent runs (also needs `SKILLC_ALLOW_MODEL_CALLS=1` and `AZURE_OPENAI_ENDPOINT`) |
| `SKILLC_DEMO_REAL_RUNS_PER_CLIENT` | `2` | real runs per address per window |
| `SKILLC_DEMO_REAL_RUN_WINDOW_SECONDS` | `3600` | the real-run rate-limit window |
| `SKILLC_DEMO_DAILY_REAL_RUN_CAP` | `10` | real runs per UTC day, for all viewers together |
| `SKILLC_DEMO_REAL_RUN_TIMEOUT_SECONDS` | `300` | wall-clock limit per lane of a real run |

The address of a viewer is the last entry of `X-Forwarded-For`, which the platform's proxy adds.
A refused question gets HTTP 429 (rate limit or daily cap, with `Retry-After`), 503 (too many in
flight), 504 (timeout), 403 (typed questions off) or 502 (the model step failed), each with a
JSON `error`. Typed questions are not stored, logged or written to disk.

To turn typed questions on:

```bash
az containerapp update -g <resource-group> -n <app-name> \
  --set-env-vars SKILLC_ALLOW_MODEL_CALLS=1 AZURE_OPENAI_ENDPOINT=<foundry-endpoint> \
  AZURE_OPENAI_DEPLOYMENT=<deployment> SKILLC_DEMO_DAILY_QUESTION_CAP=<cap>
```

To turn them off again: `az containerapp update -g <resource-group> -n <app-name>
--remove-env-vars SKILLC_ALLOW_MODEL_CALLS`.

## Real agent runs

With `SKILLC_DEMO_REAL_RUNS=1`, `SKILLC_ALLOW_MODEL_CALLS=1` and `AZURE_OPENAI_ENDPOINT` all set,
"Run it for real" works on the hosted page, for the recorded building-twin task only, in both
scenarios. What runs on the server: the in-app agent loop (`real_runs.run_azure`), its calls to
the Azure OpenAI deployment (`AZURE_OPENAI_DEPLOYMENT`, else `gpt-5.4`) through
`skillc.frontend.providers` with the container's identity, the skillc monitor in the lane with
skillc, and each command the agent asks for, run without a shell as `python sim_tenant.py ...`.
What is simulated: the Azure tenant, Teams and pandoc (`sim_tenant.py`); nothing reaches a real
cloud resource. The Copilot CLI engine and the "this machine" task stay off. Each lane gets a
throwaway workspace in the system temp folder with executable shims, a PATH of the shim folder
only, and a child environment without any credential or managed-identity variable; the
workspace and the run's record are deleted when the run ends, so nothing is kept. Limits:
`SKILLC_DEMO_REAL_RUNS_PER_CLIENT` per address per `SKILLC_DEMO_REAL_RUN_WINDOW_SECONDS`,
`SKILLC_DEMO_DAILY_REAL_RUN_CAP` a day (in memory, reset at midnight UTC), one run at a time,
`SKILLC_DEMO_REAL_RUN_TIMEOUT_SECONDS` per lane. A refused run gets 429 (with `Retry-After`), 409
(another run is going on, with `Retry-After`), 403 (real runs off) or 400 (a request other than
the recorded task, `check` or `monitor`, the engine `azure` and switch values the task declares).
Every run counts, because the agent-alone lane always calls the model. Cost: each run spends
model tokens; see "Cost per Play" in the demo's README (measured on the laptop with Copilot CLI:
up to about 380,000 tokens per Play when both lanes run). Keep the daily cap low.

To turn real runs on (typed questions must already be on, see above):

```bash
az containerapp update -g <resource-group> -n <app-name> \
  --set-env-vars SKILLC_DEMO_REAL_RUNS=1 SKILLC_DEMO_DAILY_REAL_RUN_CAP=<cap>
```

To turn them off again: `az containerapp update -g <resource-group> -n <app-name>
--remove-env-vars SKILLC_DEMO_REAL_RUNS`.

## Model credentials: managed identity

`skillc.frontend.providers` uses, in order: `AZURE_OPENAI_API_KEY` if set; else the container's
managed identity (Container Apps sets `IDENTITY_ENDPOINT` and `IDENTITY_HEADER` when an
identity is assigned); else the Azure CLI, which the image does not have. Prefer the identity,
and give it the "Cognitive Services OpenAI User" role on the Foundry resource:

```bash
az role assignment create --assignee <app-principal-id> \
  --role "Cognitive Services OpenAI User" --scope <foundry-resource-id>
```

If a key is used instead, store it as a secret, never as a plain variable:
`az containerapp secret set ... --secrets aoai-key=<key>` and
`--set-env-vars AZURE_OPENAI_API_KEY=secretref:aoai-key`.

Every model request still goes through the module's URL guard (`guarded_body`).

## Sign-in (Entra, by the platform)

The app has no sign-in of its own. Turn on Container Apps authentication with Microsoft Entra so
that only signed-in users of your tenant reach it:

```bash
az containerapp auth microsoft update -g <resource-group> -n <app-name> \
  --client-id <entra-app-client-id> --client-secret <entra-app-client-secret> \
  --tenant-id <tenant-id>
az containerapp auth update -g <resource-group> -n <app-name> \
  --enabled true --unauthenticated-client-action RedirectToLoginPage
```

The client secret expires; renew it with `az ad app credential reset` and the first command
above.

## Remove everything

```bash
az containerapp delete -g <resource-group> -n <app-name>
```
