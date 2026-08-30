# Testing

## The test suite (automated)

```bash
uv run pytest tests/        # full suite: unit + integration, ~12s, no external setup
```

The suite is **hermetic**: it needs no Slack tokens, no Databricks auth, and
no network, so it is safe to run anywhere, including CI.

### Unit tests (mocked boundaries)

| File | Covers |
|---|---|
| [`test_genie_client.py`](../tests/test_genie_client.py) | Conversation start vs. continue, style-prompt rules, answer extraction, query-result fetching, missing-config error (fake Genie API) |
| [`test_tools.py`](../tests/test_tools.py) | All three MCP tools as plain functions: registration, docstring contract, happy paths, structured error paths (fake MCP registry) |
| [`test_utils.py`](../tests/test_utils.py) | Local vs. deployed auth detection, forwarded-token handling, missing-token error (stubbed WorkspaceClient) |
| [`test_chart_builder.py`](../tests/test_chart_builder.py) | Chart-type heuristics (line/pie/bar), numeric/date detection, table extraction, real PNG rendering with unique paths, title extraction |
| [`test_slack_socket.py`](../tests/test_slack_socket.py) | The shared answer flow (post, chart title, upload routing), chart upload routing (channel vs. DM), temp-file cleanup on every path, graceful boot without tokens, Slack failure never crashing the server (fake Slack client) |
| [`test_slack_formatter.py`](../tests/test_slack_formatter.py) | mrkdwn conversion, chunking within Slack limits, Block Kit structure, block-count cap |
| [`test_app.py`](../tests/test_app.py) | Landing-page route: static page served, JSON fallback when the static dir is absent |
| [`test_generate_oauth_token.py`](../tests/test_generate_oauth_token.py) | PKCE pair generation: spec-compliant verifier, correct unpadded base64url SHA-256 challenge, uniqueness |

### Integration tests (real server process)

[`tests/test_integration_server.py`](../tests/test_integration_server.py)
starts the actual server on a free port (with a sandboxed Databricks config
pointing at the server itself, and Genie/Slack env scrubbed for determinism),
then exercises it over real HTTP/MCP:

- tool discovery, and **calling every registered tool** (new tools are
  covered automatically)
- the three expected tools are present; `health` reports healthy
- `ask_genie` returns its structured missing-config error (never crashes)
- `get_current_user` degrades to a structured error without real auth
- the landing page is served; `/slack/events` answers Slack's
  URL-verification challenge

The server process is torn down after the session (cross-platform). Run the
suite after any code change; it is part of the definition of done in the
`python-standards` skill.

## Local manual testing

```bash
./scripts/dev/start_server.sh        # or: uv run custom-mcp-server [--port 8080]
```

```python
from databricks_mcp import DatabricksMCPClient

mcp_client = DatabricksMCPClient(server_url="http://localhost:8000/mcp")
print(mcp_client.list_tools())
```

## Remote testing (deployed app, user-level OAuth)

```bash
./scripts/dev/query_remote.sh
```

The interactive script simulates the real end-user experience:

1. Prompts for your Databricks CLI profile and app name
2. Reads the app config (`databricks apps get`), extracting the app URL and
   `effective_user_api_scopes`
3. Generates a user OAuth token with those scopes (browser flow)
4. Connects an MCP client with user authentication, lists tools, and calls
   each one, verifying both the `health` check and the user-authenticated
   `get_current_user` path

Non-interactive alternative:

```bash
python scripts/dev/query_remote.py \
    --host "https://<workspace-host>" \
    --token "<oauth-access-token>" \
    --app-url "https://<app-url>"
```

## Generating OAuth tokens manually

[`scripts/dev/generate_oauth_token.py`](../scripts/dev/generate_oauth_token.py)
implements the
[OAuth U2M flow](https://docs.databricks.com/aws/en/dev-tools/auth/oauth-u2m?language=CLI)
with PKCE, using the `databricks-cli` OAuth client ID:

```bash
python scripts/dev/generate_oauth_token.py \
    --host https://<workspace-host> \
    --scopes "all-apis offline_access"        # default; custom scopes supported
```

It opens a browser for authorization, captures the callback on a local HTTP
server (`--redirect-uri`, default `http://localhost:8020`), exchanges the code,
and prints the token response as JSON on stdout (progress goes to stderr, so
you can pipe: `... | jq -r '.access_token'`). Tokens are valid for 1 hour.

Use it for testing OAuth flows, custom-scope tokens, or CI. For normal
development, `databricks auth login` is all you need; the test scripts handle
authentication themselves.
