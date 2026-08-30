"""
Databricks authentication helpers for the two auth modes.

Deployed as a Databricks App (detected via DATABRICKS_APP_NAME), tools act
either as the app's service principal or as the end user whose OAuth token
Databricks Apps forwards on each request. Locally, both modes fall back to
the developer's CLI auth.
"""

import contextvars
import os

from databricks.sdk import WorkspaceClient

# Per-request store for incoming HTTP headers, filled by the middleware in
# server/app.py. Do not modify that middleware: user authentication depends
# on the forwarded token captured here.
header_store: contextvars.ContextVar[dict[str, str]] = contextvars.ContextVar("header_store")

# Header injected by Databricks Apps carrying the end user's OAuth token.
_USER_TOKEN_HEADER: str = "x-forwarded-access-token"


def get_workspace_client() -> WorkspaceClient:
    """
    Return a client authenticated as the app service principal.

    Locally (no Databricks Apps runtime) this resolves to the developer's
    default CLI auth.
    """
    return WorkspaceClient()


def get_user_authenticated_workspace_client() -> WorkspaceClient:
    """
    Return a client authenticated as the end user.

    When deployed, the user's OAuth token is read from the request header
    forwarded by Databricks Apps. Locally there is no forwarded user, so the
    developer's default CLI auth is used instead.

    Returns:
        A WorkspaceClient acting as the calling user (deployed) or the
        developer (local).

    Raises:
        ValueError: When deployed and the request carries no forwarded
            user token (user authorization not configured for the app).
    """
    is_databricks_app = "DATABRICKS_APP_NAME" in os.environ

    if not is_databricks_app:
        # Running locally, use default authentication
        return WorkspaceClient()

    # Running in Databricks App, require user authentication token
    headers = header_store.get({})
    token = headers.get(_USER_TOKEN_HEADER)

    if not token:
        raise ValueError(
            f"Authentication token not found in request headers ({_USER_TOKEN_HEADER}). "
        )

    return WorkspaceClient(token=token, auth_type="pat")
