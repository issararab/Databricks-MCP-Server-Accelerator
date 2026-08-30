# Connect Teams via Copilot Studio, Step by Step

This is the hands-on guide for **Option 1** of the [Teams integration design](teams-integration.md):
a Microsoft Copilot Studio agent that calls this accelerator's MCP server and
is published to Microsoft Teams. **No accelerator code changes are involved**;
this is configuration on the Databricks side (Part A) and the Microsoft side
(Part B).

Claude Code users: the deploy skill (`/deploy-accelerator`) includes this as
its optional final phase and will walk you through it.

## Prerequisites

- The accelerator is **deployed and verified** ([Deployment](deployment.md)):
  `./scripts/dev/query_remote.sh` passes against the app URL.
- A working **Genie space** the app can already query.
- On the Microsoft side: a **Power Platform environment with Copilot Studio**
  (licensing applies), and rights to publish Teams apps (or a Teams admin who
  has them).

## Part A. Databricks side: credentials for Copilot Studio

Copilot Studio authenticates to the MCP endpoint as **one service principal**
(a shared identity for all Teams users; see
[limitations](teams-integration.md#known-limitations-of-option-1)).

### A1. Create a service principal with OAuth M2M credentials

```bash
# Create the service principal
databricks service-principals create --display-name "copilot-studio-mcp"
# Note the returned application_id: this is the OAuth client ID

# Generate an OAuth secret for it (by numeric id from the previous output)
databricks service-principal-secrets create <service-principal-numeric-id>
# Note the returned secret (shown only once)
```

(UI alternative: *Settings → Identity & access → Service principals → Add*,
then the principal's *Secrets* tab → *Generate secret*.)

### A2. Grant the service principal access

All four grants are required; the most commonly forgotten is the **app itself**:

| Grant | Where |
|---|---|
| **The app**: "Can use" | *Compute → Apps → \<app\> → Permissions* (the app URL is behind workspace auth; without this, Copilot Studio gets 401/403) |
| Genie space: "Can run" | Genie space sharing settings |
| SQL warehouse: "Can use" | Warehouse permissions |
| Unity Catalog tables: `SELECT` | Catalog Explorer or `GRANT SELECT ON ... TO ...` |

### A3. Verify from outside Databricks

Prove the exact mechanics Copilot Studio will use (an M2M token against the
MCP endpoint) before touching the Microsoft side:

```bash
# 1. Get an OAuth M2M token (client-credentials flow)
curl -s -u "<client-id>:<client-secret>" \
     "https://<workspace-host>/oidc/v1/token" \
     -d "grant_type=client_credentials&scope=all-apis" | jq -r .access_token

# 2. Call the deployed MCP server with it: lists tools and calls each one
python scripts/dev/query_remote.py \
    --host "https://<workspace-host>" \
    --token "<access-token-from-step-1>" \
    --app-url "https://<app-url>"
```

If step 2 lists `health`, `get_current_user`, and `ask_genie` and calls them
successfully, the Databricks side is done. (`get_current_user` will report the
service principal, as expected under a shared identity.)

## Part B. Microsoft side: agent, tool, Teams

Exact UI labels evolve; authoritative walkthrough:
[Connect your agent to an existing MCP server (Microsoft Learn)](https://learn.microsoft.com/en-us/microsoft-copilot-studio/mcp-add-existing-server-to-agent).

### B1. Create the agent

At [copilotstudio.microsoft.com](https://copilotstudio.microsoft.com), select
the target Power Platform environment and create a new agent.

### B2. Add the MCP server as a tool

*Agent → Tools → Add a tool → New tool → Model Context Protocol*:

| Field | Value |
|---|---|
| Server URL | `https://<app-url>/mcp` |
| Name / description | e.g. "Databricks Genie" / "Answers natural-language questions about company data" |
| Authentication | **Pilot:** API key / bearer with header `Authorization`, value `Bearer <PAT of the service principal>`. **Production:** OAuth 2.0 with token URL `https://<workspace-host>/oidc/v1/token`, the client ID/secret from A1, scope `all-apis` |

The wizard generates a Power Platform **custom connector** (single
`InvokeServer` action tagged `x-ms-agentic-protocol: mcp-streamable-1.0`).
Author that connector directly instead when it must be shared across agents
or certified.

Then add the tool to the agent and confirm the three tools appear.

### B3. Instruct the agent

Add to the agent's instructions (adapt to the client's domain):

> When the user asks a question about company data, call the `ask_genie` tool.
> Each answer includes a `conversation_id`; pass it back on follow-up
> questions in the same topic so Genie keeps context. Present `query_results`
> rows as a table when they add value. If the tool returns an error, tell the
> user what failed; do not invent data.

### B4. Test in the Test pane

Ask a real data question. Verify: the agent calls `ask_genie`, the answer
matches what the Genie space UI returns, and a follow-up question reuses the
`conversation_id` (visible in the activity map).

### B5. Publish to Teams

*Agent → Channels → Microsoft Teams and Microsoft 365 Copilot* → publish,
then distribute via the Teams admin center (org app catalog) per the client's
process.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| 401/403 adding or invoking the tool | SP lacks **Can use** on the app, or wrong/expired credentials | A2 app grant; regenerate secret |
| Tools list is empty | URL missing the `/mcp` path, or app not `RUNNING` | Check URL; `databricks apps get <app>` |
| `ask_genie` returns a permission error | SP lacks Genie space / warehouse / table access | A2 grants |
| Agent answers without calling the tool | Instructions or tool description too vague | B3; sharpen the tool description |
| Long waits or timeouts on hard questions | Genie query time (server waits up to 5 min) | Expected for heavy queries; scope the Genie space |
| Follow-ups lose context | Agent not passing `conversation_id` back | B3 instruction |
