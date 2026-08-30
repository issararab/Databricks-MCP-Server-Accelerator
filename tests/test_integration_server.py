import os
import shlex
import signal
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest
import requests
from databricks_mcp import DatabricksMCPClient

_SERVER_STARTUP_TIMEOUT_SECONDS: int = 30
_STARTUP_POLL_INTERVAL_SECONDS: float = 0.1


def _find_free_port() -> int:
    """Return a free localhost port for the test server."""
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as free_socket:
        free_socket.bind(("127.0.0.1", 0))
        return free_socket.getsockname()[1]


def _wait_for_server_startup(
    url: str, timeout: int = _SERVER_STARTUP_TIMEOUT_SECONDS
) -> requests.Response:
    """
    Poll the server until it answers, or raise the last error at timeout.

    Args:
        url: Base URL of the server under test.
        timeout: Seconds to keep polling before giving up.

    Returns:
        The first successful (2xx/3xx) response.
    """
    deadline = time.time() + timeout
    last_exception: Exception | None = None

    while time.time() < deadline:
        try:
            response = requests.get(url, timeout=1)
            if 200 <= response.status_code < 400:
                return response
        except Exception as exception:
            last_exception = exception
        time.sleep(_STARTUP_POLL_INTERVAL_SECONDS)
    if last_exception:
        raise last_exception

    raise TimeoutError(f"Server at {url} did not respond in {timeout} seconds")


def _terminate_process_tree(server_process: subprocess.Popen) -> None:
    """Kill the server process and its children, cross-platform."""
    if os.name == "posix":
        try:
            os.killpg(server_process.pid, signal.SIGTERM)
            server_process.wait(timeout=10)
        except Exception:
            os.killpg(server_process.pid, signal.SIGKILL)
        finally:
            server_process.wait(timeout=5)
    else:
        # Windows: taskkill /T kills the whole tree (uv run spawns a child)
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(server_process.pid)],
            capture_output=True,
        )
        server_process.wait(timeout=10)


@pytest.fixture(scope="session")
def run_mcp_server() -> Iterator[str]:
    """Start the MCP server on a free port and yield its base URL."""
    host = "127.0.0.1"
    port = _find_free_port()
    url = f"http://{host}:{port}"
    server_command = shlex.split(f"uv run custom-mcp-server --port {port}")

    # Hermetic Databricks config: these tests exercise the local MCP server,
    # not a workspace, so they must not depend on the developer's real CLI
    # auth (which the SDK would otherwise resolve, hanging for minutes when
    # it is broken or absent). DATABRICKS_HOST points at the MCP server
    # itself: it answers the SDK's discovery probe and API calls with instant
    # 404s (an unreachable host would be retried for 5 minutes per call), so
    # workspace-dependent tools fail fast into their structured error paths,
    # which the tests accept.
    os.environ["DATABRICKS_HOST"] = url
    os.environ["DATABRICKS_TOKEN"] = "dummy-token-for-integration-tests"

    # Determinism: the developer's own Genie/Slack configuration must not
    # leak into the server under test: tools must take their unconfigured
    # error paths and the Slack bot must stay disabled.
    for variable in ("GENIE_SPACE_ID", "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN"):
        os.environ.pop(variable, None)

    # Start the process in its own group so children can be killed on teardown
    popen_kwargs: dict[str, Any] = {}
    if os.name == "posix":
        popen_kwargs["preexec_fn"] = os.setsid

    server_process = subprocess.Popen(
        server_command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        **popen_kwargs,
    )

    try:
        _wait_for_server_startup(url)
    except Exception:
        _terminate_process_tree(server_process)
        raise

    yield url

    _terminate_process_tree(server_process)


# Test List Tools runs without errors
def test_list_tools(run_mcp_server: str) -> None:
    url = run_mcp_server
    mcp_client = DatabricksMCPClient(server_url=f"{url}/mcp")
    mcp_client.list_tools()


# Test Call Tools runs without errors
def test_call_tools(run_mcp_server: str) -> None:
    url = run_mcp_server
    mcp_client = DatabricksMCPClient(server_url=f"{url}/mcp")
    tools = mcp_client.list_tools()
    for tool in tools:
        result = mcp_client.call_tool(tool.name)
        assert result is not None


def _call_tool_text(url: str, tool_name: str, arguments: dict | None = None) -> str:
    """Call one tool over MCP and return its text content."""
    mcp_client = DatabricksMCPClient(server_url=f"{url}/mcp")
    result = mcp_client.call_tool(tool_name, arguments or {})
    return "".join(block.text for block in result.content if getattr(block, "text", None))


def test_expected_tools_are_registered(run_mcp_server: str) -> None:
    mcp_client = DatabricksMCPClient(server_url=f"{run_mcp_server}/mcp")

    tool_names = {tool.name for tool in mcp_client.list_tools()}

    assert {"health", "get_current_user", "ask_genie"} <= tool_names


def test_health_tool_reports_healthy(run_mcp_server: str) -> None:
    text = _call_tool_text(run_mcp_server, "health")

    assert "healthy" in text


def test_ask_genie_returns_structured_error_when_unconfigured(run_mcp_server: str) -> None:
    # GENIE_SPACE_ID is scrubbed by the fixture: the tool must answer with a
    # structured error naming the missing configuration, never crash.
    text = _call_tool_text(run_mcp_server, "ask_genie", {"question": "What was revenue?"})

    assert "error" in text
    assert "GENIE_SPACE_ID" in text


def test_get_current_user_degrades_to_error_dict(run_mcp_server: str) -> None:
    # The hermetic Databricks host cannot answer SCIM calls; the tool must
    # return its structured error instead of raising.
    text = _call_tool_text(run_mcp_server, "get_current_user")

    assert "error" in text


def test_landing_page_is_served(run_mcp_server: str) -> None:
    response = requests.get(f"{run_mcp_server}/", timeout=10)

    assert response.status_code == 200


def test_slack_events_answers_url_verification(run_mcp_server: str) -> None:
    response = requests.post(
        f"{run_mcp_server}/slack/events",
        json={"type": "url_verification", "challenge": "abc123"},
        timeout=10,
    )

    assert response.status_code == 200
    assert response.json() == {"challenge": "abc123"}
