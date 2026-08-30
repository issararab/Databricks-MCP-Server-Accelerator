# Deployment

## With Claude Code (recommended)

The repo ships a project skill at
[`.claude/skills/deploy-accelerator/`](../.claude/skills/deploy-accelerator/SKILL.md)
that walks Claude Code through the full deployment: prerequisites, Slack app
setup, secrets, app creation, resource bindings, deploy, and end-to-end
verification. Open the repo in Claude Code and ask it to *"deploy this app"*
(or run `/deploy-accelerator`).

It composes with the official
[Databricks agent skills](https://docs.databricks.com/aws/en/agent-skills/)
(`databricks aitools install`): use those for general Databricks work, and this
repo's skill for deploying this accelerator specifically.

## Manual deployment

Prerequisites: [secrets configured](setup-secrets.md), Databricks CLI
authenticated (`databricks auth describe`).

```bash
# 1. Create the app (one time; provisions a service principal and compute)
databricks apps create <app-name>

# 2. Sync source to the workspace
databricks sync . /Workspace/Users/<user-email>/<app-name> --full

# 3. Deploy from that path
databricks apps deploy <app-name> \
    --source-code-path /Workspace/Users/<user-email>/<app-name>
```

Notes:

- App names are lowercase alphanumeric with hyphens.
- If the `get_current_user` tool should authenticate as the end user, the app
  needs **user authorization scopes** configured at creation; this cannot
  easily be changed later.
- After creating the app, bind the secret resources:
  [Secrets & Configuration, step 4](setup-secrets.md#4-bind-the-secrets-to-the-app-as-resources).
- Watch status with `databricks apps get <app-name>`; app logs are at
  `https://<app-url>/logz`.

## Verify the deployment

1. **Landing page**: open the app URL; the static index page should load.
2. **MCP end-to-end with user OAuth**:
   ```bash
   ./scripts/dev/query_remote.sh
   ```
   Lists tools and calls each one with a user-level OAuth token
   (see [Testing](testing.md)).
3. **Slack end-to-end**: `/askgenie <simple data question>` should return a
   formatted answer plus a chart when the result has tabular data.

## Try it in AI Playground

1. Open **AI Playground** in your workspace.
2. Select a model with the **Tools enabled** label.
3. **Tools → + Add tool** → add your deployed MCP server (`https://<app-url>/mcp`).
4. Chat; the agent calls your MCP tools as needed.

See [Prototype tool-calling agents in AI Playground](https://docs.databricks.com/aws/en/generative-ai/agent-framework/ai-playground-agent).
