# Microsoft Teams Integration: Design & Roadmap

Status: **design document**. No Teams code ships in the accelerator yet.
This page explains how Teams integration works, which path we recommend for
client deployments, and what (little) the accelerator needs to be ready.

> **Ready to do it?** The hands-on walkthrough for the recommended path is
> [Teams via Copilot Studio, step by step](teams-copilot-studio.md).

## Why Teams is not "Slack again"

The Slack integration works the way it does because of one Slack feature:
**Socket Mode**: the bot opens an *outbound* WebSocket to Slack, so the
Databricks App never needs a publicly reachable webhook. That matters because
Databricks Apps endpoints sit behind workspace authentication: an arbitrary
external service cannot POST to them anonymously.

**Teams has no Socket Mode equivalent.** A native Teams bot (Bot Framework /
M365 Agents SDK) requires a public HTTPS endpoint (`/api/messages`) that
Microsoft's Bot Connector can call, which a Databricks App cannot expose
directly. Any Teams integration therefore takes one of two shapes:

1. **Teams-side agent calls our MCP endpoint** (outbound from Microsoft's
   infrastructure with proper OAuth), so no inbound webhook is needed. This is
   **Copilot Studio**, and it is the recommended path.
2. **A thin relay hosted outside Databricks** (Azure Bot Service + Function/
   Container App) that receives Teams messages and calls Databricks. This is
   the native-bot path, for when a client needs Slack-parity UX.

## Option 1 (recommended): Copilot Studio agent → our MCP server

Copilot Studio (Microsoft's agent-building platform) has **generally
available MCP support** (streamable HTTP only; SSE was dropped in August
2025). A Copilot Studio agent connects to an MCP server, discovers its tools
via `list_tools()`, calls them during conversations, and **publishes to Teams
and Microsoft 365 Copilot** as a channel.

This is the same pattern we already champion: *the external agent lives with
the user; Databricks capabilities are tools.* The Teams user chats with a
Copilot Studio agent; the agent calls `ask_genie` on our deployed app;
Genie does the data work.

**Why this fits the accelerator:**

- **Zero code changes.** Our FastMCP app already speaks streamable HTTP at
  `/mcp`, which is exactly what Copilot Studio requires.
- **No new infrastructure.** No Azure bot registration, no relay, no webhook.
- **Conversation continuity works out of the box**: `ask_genie` returns a
  `conversation_id`; the Copilot Studio agent can pass it back for follow-ups
  (state lives with the caller, as designed).
- **Low-code for client teams.** After the accelerator is deployed, a client's
  Power Platform team builds the Teams experience without touching Python.

### Setup steps (per client deployment)

1. **Deploy the accelerator** as usual ([deployment](deployment.md)).
2. **Create a Databricks service principal** for Copilot Studio and generate
   OAuth M2M credentials (client ID + secret). Grant it the same access the
   app's own SP has: the Genie space, its SQL warehouse, and the underlying
   tables. (Quick-start alternative: a PAT passed as a bearer token, fine
   for a pilot but not for production.)
3. **Register the MCP server in Copilot Studio.** Two equivalent routes:
   - *Tools page wizard:* Agent → **Tools → Add a tool → Model Context
     Protocol** → server URL `https://<app-url>/mcp` → configure
     authentication (OAuth 2.0 / bearer). The wizard generates a Power
     Platform **custom connector** behind the scenes.
   - *Custom connector directly:* import an OpenAPI spec whose single action
     is tagged `x-ms-agentic-protocol: mcp-streamable-1.0` pointing at
     `/mcp`. Use this route when the connector must be certified, shared
     across agents, or configured with a non-wizard auth flow.
4. **Author the agent**: instructions ("answer data questions using the
   ask_genie tool; pass conversation_id back for follow-ups"), knowledge,
   guardrails; normal Copilot Studio work.
5. **Publish to Teams** via the agent's Channels page; distribute through the
   client's Teams admin center (org catalog) as with any Teams app.

### Known limitations of Option 1

| Limitation | Impact | Mitigation |
|---|---|---|
| **Shared principal**: the connector authenticates as one service principal, so every Teams user acts as it | `get_current_user` returns the SP, not the human; row-level security per user doesn't apply | Acceptable for most Genie Q&A scenarios; for per-user auth, revisit when Copilot Studio↔Databricks user-delegated OAuth is configured (Entra ID federation); track as Phase 3 |
| **No matplotlib charts**: Copilot Studio renders text/Adaptive Cards, not our PNG pipeline | Teams users get answers + data, not the auto-chart Slack users get | `ask_genie` already returns `query_results` rows, so the agent can present tables natively; Adaptive Card charts are a Phase 3 enhancement |
| **Session management**: Copilot Studio tracks `mcp-session-id` per session | None: our server runs `stateless_http=True`, which handles this correctly | Nothing needed |
| Power Platform licensing applies to the Copilot Studio side | Client cost consideration, not a technical constraint | Flag in client scoping |

## Option 2: Native Teams bot (Slack-parity UX)

For clients that want the full Slack-equivalent experience (bot in channels,
DMs, @mentions, uploaded chart images), the shape is:

```
Teams ⇄ Azure Bot Service ⇄ thin relay (Azure Function / Container App)
                                   │  OAuth M2M (service principal)
                                   ▼
                     Databricks App /mcp  →  ask_genie  →  Genie
```

- The relay implements `/api/messages` (Bot Framework activities), calls our
  MCP endpoint with SP credentials, renders answers as **Adaptive Cards**, and
  uploads chart images.
- The relay is deliberately thin: all Genie logic stays in the accelerator.
  It is the Teams analogue of what `slack_socket.py` + `slack_formatter.py`
  do in-process for Slack.
- Cost: an Azure footprint (Bot registration = Entra app + bot channel,
  one Function/Container App), plus roughly 2 to 3 weeks of build/test.

**Repo prep this option would trigger** (deliberately deferred until a client
needs it):

1. Extract a channel-neutral answer payload from the Slack path, e.g.
   `{title, text, table, chart_png_path, follow_ups}` produced once from a
   `genie_client` result, with `slack_formatter` (Block Kit) and a future
   `teams_formatter` (Adaptive Cards) as sibling renderers.
   `chart_builder` is already channel-neutral (returns a PNG path).
2. New secret resource keys following the existing pattern:
   `teams-app-id`, `teams-app-password` (bound via `valueFrom:` like the
   Slack tokens), used by the relay rather than the app itself.
3. A `relay/` or separate-repo template for the Azure Function.

## Option 3: Push-only (Teams incoming webhooks / Workflows)

Not conversational, but a cheap way to push scheduled Genie digests
("yesterday's revenue summary") into a Teams channel via an incoming-webhook
Workflow. Could be a small scheduled job calling `genie_client` and POSTing
an Adaptive Card. Only relevant if a client asks for notifications rather
than Q&A.

## Recommended roadmap

| Phase | Scope | Code changes | Effort |
|---|---|---|---|
| **1. Pilot (now possible)** | Copilot Studio agent → deployed MCP server, published to Teams; bearer/PAT auth | none | ~1 day incl. agent authoring |
| **2. Production Option 1** | Same, with OAuth M2M service principal, agent instructions hardened, org-catalog rollout | none | 2 to 3 days + client admin coordination |
| **3. Enhancements** | Per-user auth (Entra federation), Adaptive Card charts/tables in agent responses | none in this repo | scoped per client |
| **4. Native bot (on demand)** | Azure relay + Adaptive Cards + chart upload (Option 2), channel-neutral formatter refactor | moderate | 2 to 3 weeks |

## Why the accelerator is already "Teams-ready"

The work done in issues #3 to #5 is precisely what makes Phase 1 a no-code
exercise:

- **Single Genie integration point** (`genie_client`): any new channel is a
  renderer, not a re-implementation.
- **Caller-owned conversation state** (`conversation_id` in/out): works for
  Copilot Studio sessions exactly as for any MCP client.
- **Streamable HTTP, stateless**: the only MCP transport Copilot Studio
  accepts.
- **Optional integrations degrade gracefully**: a future Teams component
  follows the same rule (Claude.md rule 12).

## References

- [Connect your agent to an existing MCP server (Microsoft Copilot Studio)](https://learn.microsoft.com/en-us/microsoft-copilot-studio/mcp-add-existing-server-to-agent)
- [Streamable HTTP support in Copilot Studio](https://www.developerscantina.com/p/mcp-copilot-studio-streamable-http/)
- [Connect MCPs to AI assistants (Databricks)](https://docs.databricks.com/aws/en/agents/mcp-tools/connect-clients)
- [Connecting Copilot Studio to Databricks managed MCP servers (walkthrough)](https://medium.com/@AI-on-Databricks/connecting-microsoft-copilot-studio-to-databricks-managed-mcp-servers-e745642ee9a7)
- [MCP connector in five minutes (Copilot Studio CAT blog)](https://microsoft.github.io/mcscatblog/posts/hello-world-mcp-copilot-studio/)
