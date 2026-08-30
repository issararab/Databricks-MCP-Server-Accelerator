# Architecture

## System overview

```mermaid
flowchart LR
    subgraph clients [Clients]
        AI["AI assistants<br/>(MCP clients, AI Playground)"]
        SU["Slack users"]
    end

    subgraph app ["Databricks App (this repo)"]
        MCP["FastMCP server<br/><code>/mcp</code> endpoint"]
        TOOLS["MCP tools<br/>health · get_current_user · ask_genie"]
        BOT["Slack bot<br/>(Bolt, Socket Mode)"]
        FMT["Slack formatter<br/>(Block Kit)"]
        CHART["Chart builder<br/>(matplotlib)"]
    end

    subgraph dbx [Databricks Workspace]
        GENIE["Genie Space"]
        WH["SQL Warehouse<br/>Unity Catalog tables"]
    end

    AI -- "MCP over HTTP" --> MCP --> TOOLS
    SU -- "/askgenie · DM · @mention" --> BOT
    TOOLS -- "Genie Conversations API" --> GENIE
    BOT --> GENIE
    GENIE --> WH
    BOT --> FMT -- "blocks + text" --> SU
    BOT --> CHART -- "chart image upload" --> SU
```

Two independent surfaces share one deployment:

1. **MCP surface**: AI assistants connect to `/mcp` and call tools over the
   Model Context Protocol (streamable HTTP, stateless).
2. **Slack surface**: a Bolt app connects *outbound* to Slack via Socket Mode
   (no public webhook needed) and answers data questions through Genie.

## Components

| Module | Responsibility |
|---|---|
| [`server/app.py`](../server/app.py) | FastAPI + FastMCP wiring, header-capture middleware, static landing page. Importing it boots the Slack bot. |
| [`server/main.py`](../server/main.py) | Entry point (`custom-mcp-server` command); runs uvicorn on `0.0.0.0`, port `--port` (default 8000). |
| [`server/tools.py`](../server/tools.py) | MCP tool definitions. All tools are registered inside `load_tools()`. |
| [`server/utils.py`](../server/utils.py) | Workspace-client factories for the two auth modes (see below). |
| [`server/slack_socket.py`](../server/slack_socket.py) | Slack Bolt app: `/askgenie` command, DM and mention handlers, chart upload. Started on a daemon thread at import time. |
| [`server/genie_client.py`](../server/genie_client.py) | The single Genie integration point, shared by the `ask_genie` MCP tool and the Slack surface: conversation start/continue, optional style prompt, answer extraction, query-result fetching. |
| [`server/slack_formatter.py`](../server/slack_formatter.py) | Markdown → Slack mrkdwn conversion, Block Kit chunking within Slack limits. |
| [`server/chart_builder.py`](../server/chart_builder.py) | Chart-type heuristics (line / pie / bar) and matplotlib rendering from Genie query results. |

## Authentication model

The app detects its environment via the `DATABRICKS_APP_NAME` env var
(set automatically by Databricks Apps).

| Context | `get_workspace_client()` | `get_user_authenticated_workspace_client()` |
|---|---|---|
| **Local development** | Developer's CLI auth (`~/.databrickscfg`) | Developer's CLI auth |
| **Deployed as Databricks App** | App **service principal** | **End user**, via the `x-forwarded-access-token` header injected by Databricks Apps |

- The MCP middleware in `app.py` stores request headers in a `contextvars`
  context so tools can read the forwarded user token. **Do not modify this
  middleware**; user authentication depends on it.
- User authorization requires the app to be created with user API scopes
  (see [Deployment](deployment.md)).
- The Slack surface always acts as the **service principal**, which therefore
  needs access to the Genie space, its SQL warehouse, and the underlying tables.

## Request flows

**MCP tool call**: client → `POST /mcp` → FastMCP dispatch → tool function →
Databricks SDK (service principal or forwarded user token) → structured dict
response. `ask_genie` returns a `conversation_id`; the caller passes it back
to ask follow-up questions in the same Genie conversation (state lives with
the caller, not the server, which is safe for concurrent users).

**Slack question**: user invokes `/askgenie` (or DMs the bot) → Bolt handler →
`genie_client.ask_genie()` starts a Genie conversation and waits (≤ 5 min) →
answer text extracted and posted as Block Kit → query-result rows fetched →
`chart_builder` picks a chart type and renders a PNG → uploaded to the channel.

## MCP protocol notes

- **Tools** are the only MCP primitive this template uses (no resources or prompts).
- The `/mcp` path is fixed; the MCP protocol requires it.
- Tool docstrings are the contract: AI assistants read them to decide when to
  call a tool. See [Adding tools](adding-tools.md).
