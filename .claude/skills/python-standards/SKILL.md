---
name: python-standards
description: Python coding standards for this repo. Use whenever writing, modifying, or reviewing Python code: new features, refactors, bug fixes, or code review. Covers naming, function design, type annotations, constants, docstrings, structure, and the ruff toolchain that enforces the mechanical parts.
---

# Python Coding Standards

Apply these standards to ALL Python code you write or modify in this repo.
Two layers enforce them:

- **Mechanical rules** are enforced by ruff (configured in `pyproject.toml`):
  import order (stdlib → third-party → internal; `import ...` before
  `from ... import ...` within each group), line length 100, unused
  imports/variables, bugbear checks. After any Python change, run:
  ```bash
  uv run ruff format . && uv run ruff check --fix .
  ```
  Never hand-format against the formatter; it wins.
- **Judgment rules** are below. Ruff cannot check these; you must.

## Naming

- `snake_case` for variables and functions, everywhere.
- **Explicit, descriptive names, no abbreviations**: `primary_key_columns`,
  not `cols`; `workspace_client`, not `w`. Full, unambiguous terms.
- Prefix internal/helper functions AND internal/intermediate variables
  with `_`.
- Function names start with an action verb (`build_`, `register_`,
  `extract_`, `apply_`, `fetch_`) and describe **behavior, not usage
  context** (`build_chart_from_result`, not `slack_chart_helper`).
- Setup/factory functions: `register_<domain>_<object>()` pattern
  (existing example: `load_tools`, `create_slack_app`).
- Never define unused variables (use `_name` for required-but-unused, e.g.
  loop indices).

## Function design

- **Single responsibility**: one function does one thing.
- Separate **transformation logic** from **orchestration/registration**
  (e.g. `genie_client.ask_genie` transforms; `tools.load_tools` registers).
- Keep top-level/factory functions lightweight; they wire, helpers work.
- Isolate special-case logic into dedicated `_helpers` instead of branching
  inline.
- Avoid unnecessary parameters; don't thread values a helper can derive.

## Type annotations

- Annotate **all** parameters and return types, including `-> None`.
- Annotate constants and module-level variables.
- Use explicit modern generics: `list[str]`, `dict[str, Any]`,
  `tuple[int, int]`, `str | None`; never bare `list`/`dict` or
  `Optional`/`Union` from typing.

## Constants & configuration

- Define constants at the top of the file, `UPPER_SNAKE_CASE`, annotated.
- Never hardcode environment-specific values: environment/config access
  goes through env vars declared in `app.yaml` (see `GENIE_SPACE_ID`
  pattern) or `server/utils.py`; read config once, treat as read-only.
- No inline configuration inside logic (no magic numbers/strings mid-function;
  lift them to named constants).

## Docstrings (Google convention, configured in ruff)

- Every non-trivial function gets a docstring: purpose, ordered steps when
  order matters, `Args:`, `Returns:` (and `Raises:` when it raises
  deliberately).
- MCP tool docstrings are **routing logic** read by AI agents: they must
  say *when to call this tool* (see `docs/adding-tools.md`).

## Comments & structure

- Comments explain **why**, not what. No comments that restate the code.
- Use section dividers (`# ====== ... ======`) for logical stages in longer
  modules (existing example: `server/app.py`).
- Document non-obvious decisions where they live (e.g. the `noqa: F401`
  side-effect import in `app.py`).

## Repo-specific rules (interact with these standards)

- **No network or auth work at import time** (Claude.md rule 12): lazy
  clients, structured error dicts from tools.
- **DRY**: shared logic goes in a common module, e.g. `genie_client` is the
  single Genie integration point; never duplicate it.
- Always check for current, non-deprecated APIs before adding a dependency
  or SDK call.
- Prefer sensible defaults over required parameters; let callers override.

## Definition of done for any Python change

1. `uv run ruff format .`: clean.
2. `uv run ruff check .`: zero findings.
3. `uv run pytest tests/`: green.
4. Self-review against the judgment rules above (names, single
   responsibility, annotations, docstrings, no magic values).
