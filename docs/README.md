# Documentation

The wiki for the MCP Server Accelerator, organized by journey. New to the
repo? Read in order: **Understand → Set up → Deploy → Integrate**.

## Understand

| Page | Contents |
|------|----------|
| [Architecture](architecture.md) | Components, request flows, authentication model, diagrams |

## Set up

| Page | Contents |
|------|----------|
| [Secrets & Configuration](setup-secrets.md) | Slack app creation, Databricks secrets, app resource binding, local env vars |

## Deploy & operate

| Page | Contents |
|------|----------|
| [Deployment](deployment.md) | Claude Code deploy skill, manual CLI deploy, verification, AI Playground |
| [Testing](testing.md) | Hermetic integration tests, remote OAuth testing, token generation |

## Integrate channels

| Page | Contents |
|------|----------|
| [Teams via Copilot Studio, step by step](teams-copilot-studio.md) | The hands-on guide: Databricks credentials, Copilot Studio setup, publish to Teams |
| [Teams integration: design & roadmap](teams-integration.md) | Why Teams ≠ Slack, the three options, phased roadmap, limitations |

*Slack* is built in; its setup lives in [Secrets & Configuration](setup-secrets.md)
(Slack app, scopes, tokens) and its internals in [Architecture](architecture.md).

## Extend

| Page | Contents |
|------|----------|
| [Adding tools](adding-tools.md) | Tool development guide and conventions, including the recipe for wrapping a Databricks-hosted agent (Model Serving endpoint) as an MCP tool |

---

For AI assistants working on this codebase, the authoritative context file is
[Claude.md](../Claude.md) at the repo root. Deployment is guided by the
Claude Code skill in [.claude/skills/deploy-accelerator/](../.claude/skills/deploy-accelerator/SKILL.md).
