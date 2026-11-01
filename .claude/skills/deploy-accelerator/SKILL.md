---
name: deploy-accelerator
description: Deploy this MCP Server Accelerator (FastMCP + Genie + Slack bot) to Databricks Apps. Use when the user wants to deploy, redeploy, configure, or troubleshoot this app in a Databricks workspace, including Databricks secrets, app resource bindings, Slack app setup, post-deploy verification, and exposing the server to Microsoft Teams via Copilot Studio.
---

# Deploy the MCP Server Accelerator to Databricks Apps

Follow these phases **in order**. Do not skip the verification steps: most failed
deployments of this accelerator come from missing secrets, missing app resources,
or an unconfigured Slack app, not from the code.

Ask the user for anything you cannot discover yourself (app name, Genie space,
whether Slack integration is wanted). Show the user each command before running it
the first time.

## Phase 0: Prerequisites check

Run these checks first and fix anything missing before continuing:

1. **Databricks CLI installed and authenticated:**
   ```bash
   databricks --version          # v0.229+ required for apps commands
   databricks auth describe      # confirms the active profile and workspace host
   ```
   If not authenticated: `databricks auth login --host https://<workspace-host>`.
   If the user has multiple profiles, confirm WHICH workspace to deploy to and pass
   `--profile <name>` to every command below.

2. **uv installed** (`uv --version`); the app runs via `uv run custom-mcp-server`.

3. **Local smoke test passes** (optional but recommended):
   ```bash
   uv sync && uv run pytest tests/
   ```
   The server starts without any external configuration: the Slack integration
   is optional (without `SLACK_BOT_TOKEN`/`SLACK_APP_TOKEN` it logs "Slack
   integration disabled" and runs the MCP surface normally), and Databricks
   clients are created lazily at tool-call time, so broken or missing CLI auth
   surfaces as tool-level errors, not startup failures.

4. **Dependency consistency**: `pyproject.toml` `[project.dependencies]` is the
   authoritative list: `app.yaml` starts the app with `uv run`, which installs
   from it. `requirements.txt` is a mirror (plus `uv` itself, which Databricks
   Apps pip-installs first). If the code gained a new dependency, add it to
   **both** files before deploying.

## Phase 1: Slack app (skip if the user does not want the Slack bot)

The full walkthrough is in `docs/setup-secrets.md`. Summary
of what must exist in the user's Slack workspace (they do this at api.slack.com/apps):

- Socket Mode **enabled**, with an app-level token (`xapp-…`, scope `connections:write`)
- Bot token (`xoxb-…`) with scopes: `commands`, `chat:write`, `files:write`,
  `im:history`, `im:write`, `app_mentions:read`
- Slash command `/askgenie` created
- Event subscriptions: `app_mention`, `message.im`

Ask the user to confirm they have both tokens before continuing. **Never write
the token values into any file in this repo.**

## Phase 2: Databricks secrets

Create the secret scope and the three secrets. The key names are load-bearing:
they must match the `valueFrom:` keys in `app.yaml` when bound in Phase 4:

```bash
databricks secrets create-scope mcp-server-accelerator
databricks secrets put-secret mcp-server-accelerator slack-bot-token   --string-value "<xoxb-…>"
databricks secrets put-secret mcp-server-accelerator slack-app-token   --string-value "<xapp-…>"
databricks secrets put-secret mcp-server-accelerator genie-space       --string-value "<genie-space-id>"
```

The Genie space ID comes from the space URL:
`https://<workspace-host>/genie/rooms/<space-id>`.

Have the user paste token values directly into their own terminal if they prefer
not to share them in chat; offer that option.

## Phase 3: Create the app

```bash
databricks apps create <app-name>
```

- App names must be lowercase alphanumeric with hyphens.
- If the `get_current_user` tool should authenticate as the end user, the app
  needs **user authorization scopes** configured at creation (`--user-api-scopes`
  or via the UI); at minimum the SQL/serving scopes the tools need. This cannot
  easily be changed later, so decide now.
- Creation takes a few minutes (a service principal and compute are provisioned).
  Poll with `databricks apps get <app-name>` until `compute_status` is `ACTIVE`.

## Phase 4: Bind app resources (the most-missed step)

The app will crash on startup without these. In the workspace UI
(**Compute → Apps → \<app-name\> → Edit → Configuration → App resources**), add:

| Resource type | Points to | Resource key (must match `app.yaml`) | Permission |
|---|---|---|---|
| Secret | `mcp-server-accelerator/slack-bot-token` | `slack-bot-token` | Can read |
| Secret | `mcp-server-accelerator/slack-app-token` | `slack-app-token` | Can read |
| Genie space (preferred) or Secret | the Genie space / `mcp-server-accelerator/genie-space` | `genie-space` | Can run / Can read |

Then grant the app's **service principal** (shown on the app page) access to:
- the Genie space itself,
- the SQL warehouse the Genie space uses,
- the Unity Catalog tables Genie queries (SELECT).

Without these grants, `/askgenie` returns permission errors even though the app runs.

## Phase 5: Deploy

From the repo root:

```bash
# 1. Sync source to the workspace (choose a workspace path)
databricks sync . /Workspace/Users/<user-email>/<app-name> --full

# 2. Deploy from that path
databricks apps deploy <app-name> --source-code-path /Workspace/Users/<user-email>/<app-name>
```

Watch the deployment: `databricks apps get <app-name>` until
`app_status.state` is `RUNNING`. If it crashes, read the logs at
`https://<app-url>/logz`; the two most common failures are missing resource
bindings (Phase 4) and a dependency missing from `pyproject.toml` (Phase 0.4).

## Phase 6: Verify (do not skip)

1. **Landing page**: open the app URL; the static index page should load.
2. **MCP endpoint end-to-end with user OAuth**:
   ```bash
   ./scripts/dev/query_remote.sh
   ```
   This interactive script fetches the app config, generates a user OAuth token,
   lists tools, and calls every tool (`health`, `get_current_user`, `ask_genie`).
3. **Slack end-to-end** (if Slack is configured): in Slack, run
   `/askgenie <simple data question>` and expect a formatted answer and, when the
   result has tabular data, an uploaded chart image.
4. **AI Playground** (optional): add the app's `/mcp` URL as a tool on a
   tools-enabled model and confirm tool calls work.

Report the results of each check to the user explicitly, including failures.

## Phase 7 (optional): expose to Microsoft Teams via Copilot Studio

Run this phase only when the user wants Teams integration. The full guide is
`docs/teams-copilot-studio.md`; follow it. Summary of the flow:

1. **Databricks side** (you can run these):
   - Create a service principal + OAuth M2M secret:
     ```bash
     databricks service-principals create --display-name "copilot-studio-mcp"
     databricks service-principal-secrets create <sp-numeric-id>
     ```
   - Grant it, in this order of most-often-forgotten: **"Can use" on the app
     itself** (Compute → Apps → Permissions; without this Copilot Studio
     gets 401), "Can run" on the Genie space, "Can use" on the SQL warehouse,
     `SELECT` on the Unity Catalog tables.
   - Verify externally before involving the Microsoft side, using the same mechanics
     Copilot Studio will use:
     ```bash
     curl -s -u "<client-id>:<secret>" "https://<workspace-host>/oidc/v1/token" \
          -d "grant_type=client_credentials&scope=all-apis" | jq -r .access_token
     python scripts/dev/query_remote.py --host "https://<workspace-host>" \
          --token "<token>" --app-url "https://<app-url>"
     ```
2. **Microsoft side** (walk the user through it; you cannot do this for
   them): in Copilot Studio, create an agent; *Tools → Add a tool → Model
   Context Protocol* with server URL `https://<app-url>/mcp` and the OAuth
   credentials (token URL `https://<workspace-host>/oidc/v1/token`); instruct
   the agent to call `ask_genie` and pass `conversation_id` back on
   follow-ups; test in the Test pane; publish via *Channels → Microsoft
   Teams*.
3. Note the shared-principal model to the user: all Teams users act as this
   service principal (`get_current_user` reflects the SP, not the human).

Troubleshooting for this phase lives in `docs/teams-copilot-studio.md`.

## Relationship to the official Databricks AI Tools

If the user has the official Databricks agent skills installed
(`databricks aitools install`, from the Databricks AI Dev Kit lineage), the
general `databricks-apps-python` skill covers building/scaffolding Databricks
Apps generically. **For deploying THIS repo, this skill is authoritative**: the
resource keys, secret names, Slack scopes, and verification scripts here are
specific to this accelerator. Use the official skills for adjacent tasks
(bundles, pipelines, general SDK usage).

## Troubleshooting quick table

| Symptom | Likely cause | Fix |
|---|---|---|
| "Slack integration disabled" in app logs / bot not responding | Slack token resources missing or keys misspelled | Phase 4; keys must match `valueFrom:` in `app.yaml` |
| `ModuleNotFoundError` in app logs | Dependency missing from `pyproject.toml` | Add to `[project.dependencies]` and mirror in `requirements.txt` (Phase 0.4) |
| `/askgenie` returns permission error | Service principal lacks Genie/warehouse/table access | Phase 4 grants |
| `get_current_user` fails when deployed | Missing `x-forwarded-access-token` → user scopes not configured | Recreate app with user authorization scopes (Phase 3) |
| `GENIE_SPACE_ID not set` from `ask_genie` tool | `genie-space` resource not bound | Phase 4 |
