# Secrets & Configuration

The app needs three configuration values. **They are never hardcoded or
committed**: [`app.yaml`](../app.yaml) references them via `valueFrom:`, which
Databricks Apps resolves from app resources at deploy time.

| Environment variable | `app.yaml` resource key | Description |
|----------------------|-------------------------|-------------|
| `GENIE_SPACE_ID`     | `genie-space`           | ID of the Genie space to query |
| `SLACK_BOT_TOKEN`    | `slack-bot-token`       | Slack Bot User OAuth Token (`xoxb-…`) |
| `SLACK_APP_TOKEN`    | `slack-app-token`       | Slack App-Level Token (`xapp-…`) for Socket Mode |

## 1. Create the Slack app

At [api.slack.com/apps](https://api.slack.com/apps), create an app (from scratch), then:

1. **App-Level Token** (`SLACK_APP_TOKEN`): *Settings → Basic Information →
   App-Level Tokens*: generate a token with the `connections:write` scope
   (starts with `xapp-`).
2. **Socket Mode**: *Settings → Socket Mode*: toggle on. The bot connects
   outbound to Slack, so no public webhook URL is needed.
3. **Bot Token** (`SLACK_BOT_TOKEN`): *Features → OAuth & Permissions*: add
   these Bot Token Scopes, then **Install to Workspace** to obtain the
   `xoxb-…` token:

   | Scope | Used for |
   |---|---|
   | `commands` | the `/askgenie` slash command |
   | `chat:write` | posting answers |
   | `files:write` | uploading generated charts |
   | `im:history`, `im:write` | responding to DMs |
   | `app_mentions:read` | responding to @mentions |

4. **Slash command**: *Features → Slash Commands*: create `/askgenie`.
5. **Event subscriptions**: *Features → Event Subscriptions*: subscribe to
   the bot events `app_mention` and `message.im`.

> ⚠️ **If a token is ever exposed** (committed, pasted in a channel), rotate it
> immediately: regenerate the bot token under *OAuth & Permissions* and the
> app-level token under *Basic Information → App-Level Tokens*, then update the
> Databricks secrets below.

## 2. Get the Genie space ID

Open the Genie space in your workspace and copy the ID from the URL:
`https://<workspace-host>/genie/rooms/<space-id>`.

## 3. Store the values as Databricks secrets

```bash
# One-time scope
databricks secrets create-scope mcp-server-accelerator

databricks secrets put-secret mcp-server-accelerator slack-bot-token --string-value "xoxb-..."
databricks secrets put-secret mcp-server-accelerator slack-app-token --string-value "xapp-..."
databricks secrets put-secret mcp-server-accelerator genie-space     --string-value "<genie-space-id>"
```

## 4. Bind the secrets to the app as resources

In the workspace UI (*Compute → Apps → your app → Edit → Configuration → App
resources*):

1. Add a **Secret** resource for each entry (scope/key from step 3),
   permission **Can read**.
2. Set each **resource key** to exactly match the `valueFrom:` name in
   `app.yaml`: `slack-bot-token`, `slack-app-token`, `genie-space`.
   For the Genie space you can instead add a **Genie space** resource with key
   `genie-space`; this also grants the app's service principal access to the
   space.
3. Grant the app's **service principal** access to the Genie space, its SQL
   warehouse, and the Unity Catalog tables it queries.

At deploy time, Databricks Apps injects each resource value as the environment
variable declared in `app.yaml`, so no secret ever lives in the repo.

## Local development

There is no Databricks Apps runtime locally, so export the variables before
starting the server:

```bash
# macOS / Linux
export GENIE_SPACE_ID="<genie-space-id>"
export SLACK_BOT_TOKEN="xoxb-..."
export SLACK_APP_TOKEN="xapp-..."
```

```powershell
# Windows PowerShell
$env:GENIE_SPACE_ID = "<genie-space-id>"
$env:SLACK_BOT_TOKEN = "xoxb-..."
$env:SLACK_APP_TOKEN = "xapp-..."
```

Do not put real values in any committed file (`app.yaml`, an un-gitignored
`.env`, scripts).
