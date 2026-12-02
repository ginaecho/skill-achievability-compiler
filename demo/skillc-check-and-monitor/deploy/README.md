# Hosted demo (Azure Container Apps)

https://skillc-check-and-monitor.lemonbay-f30b1bef.swedencentral.azurecontainerapps.io/
(Entra sign-in, this tenant only). Deployed 2026-12-02, image tag `20261202a`. Names in angle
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

Typed questions are on (`SKILLC_ALLOW_MODEL_CALLS=1` on the container), with the default limits.

The image runs `app.py` with `SKILLC_DEMO_HOSTED=1`: it binds `0.0.0.0:$PORT` (8000), never
opens a browser, answers only the host names in `SKILLC_DEMO_ALLOWED_HOSTS`, and turns off what
reads or starts programs on the server (real agent runs, the "this machine" task and its probe,
`--record-questions`, the Copilot provider). Act 1 answers the example questions from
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
the demo's `app.py`, `real_runs.py`, `static/`, `tasks/`, `questions/examples.json` and
`questions/recorded/`, and the environment file the tasks load
(`examples/environment/contoso-contributor.env.json`). It never copies the benchmark question
sets (in particular `benchmark/questions/heldout.json`), `runs/` or docs, and it fails if such a
file is staged. The Dockerfile pins `z3-solver` and `pyyaml`; the build installs them from the
package index the build is configured with.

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
