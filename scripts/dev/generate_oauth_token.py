#!/usr/bin/env python3
"""
Generate a workspace-level OAuth token for Databricks.

This script implements the OAuth U2M (User-to-Machine) authorization flow
to generate access tokens for Databricks workspace-level operations.

Based on: https://docs.databricks.com/aws/en/dev-tools/auth/oauth-u2m?language=CLI

Usage:
    python generate_oauth_token.py --host <workspace-url> --scopes <scopes>

Example:
    python generate_oauth_token.py \\
        --host https://dbc-a1b2345c-d6e7.cloud.databricks.com \\
        --scopes "all-apis offline_access"
"""

import argparse
import base64
import hashlib
import json
import secrets
import string
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import requests

# OAuth client ID for Databricks CLI
CLIENT_ID: str = "databricks-cli"

# PKCE code verifier length (the spec allows 43 to 128 characters).
_CODE_VERIFIER_LENGTH: int = 64

# Fallback port for the local OAuth callback server.
_DEFAULT_CALLBACK_PORT: int = 8020

_SEPARATOR_WIDTH: int = 70


def _log_progress(message: str) -> None:
    """Print a progress message to stderr (stdout is reserved for the token JSON)."""
    print(message, file=sys.stderr)


class OAuthCallbackHandler(BaseHTTPRequestHandler):
    """HTTP handler to capture the OAuth callback."""

    authorization_code: str | None = None
    state_value: str | None = None

    def do_GET(self) -> None:
        """Handle the GET request from the OAuth callback."""
        # Parse the query parameters
        query_components = parse_qs(urlparse(self.path).query)

        # Extract code and state
        OAuthCallbackHandler.authorization_code = query_components.get("code", [None])[0]
        OAuthCallbackHandler.state_value = query_components.get("state", [None])[0]

        # Send response to browser
        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()

        if OAuthCallbackHandler.authorization_code:
            message = """
            <html>
            <body>
                <h2>Authorization Successful!</h2>
                <p>You can close this window and return to the terminal.</p>
            </body>
            </html>
            """
        else:
            message = """
            <html>
            <body>
                <h2>Authorization Failed</h2>
                <p>No authorization code received. Please try again.</p>
            </body>
            </html>
            """

        self.wfile.write(message.encode())

    def log_message(self, _message_format: str, *_args: Any) -> None:
        """Suppress the default per-request log lines."""


def generate_pkce_pair() -> tuple[str, str]:
    """
    Generate a PKCE code verifier and challenge.

    Returns:
        (code_verifier, code_challenge)
    """
    # Allowed characters for the code verifier, per PKCE spec
    allowed_characters = string.ascii_letters + string.digits + "-._~"

    code_verifier = "".join(
        secrets.choice(allowed_characters) for _ in range(_CODE_VERIFIER_LENGTH)
    )

    # Create the SHA256 hash of the code verifier
    sha256_hash = hashlib.sha256(code_verifier.encode()).digest()

    # Base64-url-encode the hash and strip any trailing '=' padding
    code_challenge = base64.urlsafe_b64encode(sha256_hash).decode().rstrip("=")

    return code_verifier, code_challenge


def get_authorization_code(
    host: str,
    client_id: str,
    redirect_uri: str,
    scopes: str,
    code_challenge: str,
) -> str:
    """
    Open the browser and capture the resulting authorization code.

    Args:
        host: Databricks workspace URL.
        client_id: OAuth client ID.
        redirect_uri: Redirect URI for the callback.
        scopes: Space-separated OAuth scopes.
        code_challenge: PKCE code challenge.

    Returns:
        The authorization code from the callback.

    Raises:
        ValueError: When the callback state does not match (possible CSRF)
            or no authorization code is received.
    """
    # Generate a random state for CSRF protection
    state = secrets.token_urlsafe(32)

    # Build the authorization URL
    auth_params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "scope": scopes,
    }

    # Remove trailing slash from host if present
    host = host.rstrip("/")

    auth_url = f"{host}/oidc/v1/authorize?{urlencode(auth_params)}"

    _log_progress("\nOpening browser for authorization...")
    _log_progress(f"If the browser doesn't open automatically, visit this URL:\n{auth_url}\n")

    # Start local HTTP server to receive callback
    redirect_port = int(urlparse(redirect_uri).port or _DEFAULT_CALLBACK_PORT)
    server = HTTPServer(("localhost", redirect_port), OAuthCallbackHandler)

    # Open browser
    webbrowser.open(auth_url)

    _log_progress(f"Waiting for authorization callback on {redirect_uri}...")

    # Wait for callback (single request)
    server.handle_request()

    # Validate state
    if OAuthCallbackHandler.state_value != state:
        raise ValueError("State mismatch! Possible CSRF attack. Aborting.")

    if not OAuthCallbackHandler.authorization_code:
        raise ValueError("No authorization code received from callback.")

    return OAuthCallbackHandler.authorization_code


def exchange_code_for_token(
    host: str,
    client_id: str,
    redirect_uri: str,
    code_verifier: str,
    authorization_code: str,
    scopes: str,
) -> dict[str, Any]:
    """
    Exchange the authorization code for an access token.

    Args:
        host: Databricks workspace URL.
        client_id: OAuth client ID.
        redirect_uri: Redirect URI used in authorization.
        code_verifier: PKCE code verifier.
        authorization_code: Authorization code from the browser callback.
        scopes: Space-separated OAuth scopes.

    Returns:
        Token response containing access_token, refresh_token, etc.

    Raises:
        ValueError: When the token endpoint rejects the exchange.
    """
    # Remove trailing slash from host if present
    host = host.rstrip("/")

    token_url = f"{host}/oidc/v1/token"

    token_data = {
        "client_id": client_id,
        "grant_type": "authorization_code",
        "scope": scopes,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
        "code": authorization_code,
    }

    _log_progress("\nExchanging authorization code for access token...")

    response = requests.post(token_url, data=token_data)

    if response.status_code != 200:
        raise ValueError(
            f"Failed to exchange code for token: {response.status_code} - {response.text}"
        )

    return response.json()


def main() -> None:
    """Run the OAuth U2M flow and print the token response as JSON on stdout."""
    parser = argparse.ArgumentParser(
        description="Generate a workspace-level OAuth token for Databricks",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Generate token with default scopes
  python generate_oauth_token.py \\
      --host https://dbc-a1b2345c-d6e7.cloud.databricks.com

  # Generate token with custom scopes
  python generate_oauth_token.py \\
      --host https://dbc-a1b2345c-d6e7.cloud.databricks.com \\
      --scopes "clusters:read jobs:write"
        """,
    )

    parser.add_argument(
        "--host",
        required=True,
        help="Databricks workspace URL (e.g., https://dbc-a1b2345c-d6e7.cloud.databricks.com)",
    )

    parser.add_argument(
        "--scopes",
        default="all-apis offline_access",
        help='Space-separated OAuth scopes (default: "all-apis offline_access")',
    )

    parser.add_argument(
        "--redirect-uri",
        default=f"http://localhost:{_DEFAULT_CALLBACK_PORT}",
        help=f"Redirect URI for OAuth callback (default: http://localhost:{_DEFAULT_CALLBACK_PORT})",
    )

    args = parser.parse_args()

    try:
        # Step 1: Generate PKCE pair
        _log_progress("=" * _SEPARATOR_WIDTH)
        _log_progress("Databricks OAuth Token Generator")
        _log_progress("=" * _SEPARATOR_WIDTH)
        _log_progress(f"\nWorkspace: {args.host}")
        _log_progress(f"Client ID: {CLIENT_ID}")
        _log_progress(f"Scopes: {args.scopes}")
        _log_progress("")

        code_verifier, code_challenge = generate_pkce_pair()
        _log_progress("✓ Generated PKCE code verifier and challenge")

        # Step 2: Get authorization code
        authorization_code = get_authorization_code(
            args.host, CLIENT_ID, args.redirect_uri, args.scopes, code_challenge
        )
        _log_progress("✓ Received authorization code")

        # Step 3: Exchange for token
        token_response = exchange_code_for_token(
            args.host,
            CLIENT_ID,
            args.redirect_uri,
            code_verifier,
            authorization_code,
            args.scopes,
        )
        _log_progress("✓ Successfully obtained access token!")
        _log_progress("")

        # Output results as JSON to stdout
        print(json.dumps(token_response, indent=2))

    except KeyboardInterrupt:
        _log_progress("\n\n✗ Operation cancelled by user")
        sys.exit(1)
    except Exception as error:
        _log_progress(f"\n\n✗ Error: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
