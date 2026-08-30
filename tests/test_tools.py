"""Unit tests for server/tools.py: the MCP tool functions.

Tools are registered against a fake MCP server that just captures the
decorated functions, so each tool is tested as a plain function with the
Genie client and auth helpers mocked at the module boundary.
"""

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

from server import genie_client, tools, utils


class _FakeMCPServer:
    """Captures functions registered via the @mcp_server.tool decorator."""

    def __init__(self) -> None:
        self.registered: dict[str, Callable[..., Any]] = {}

    def tool(self, function: Callable[..., Any]) -> Callable[..., Any]:
        self.registered[function.__name__] = function
        return function


@pytest.fixture
def registered_tools() -> dict[str, Callable[..., Any]]:
    """Load the real tools against the fake registry."""
    fake_server = _FakeMCPServer()
    tools.load_tools(fake_server)
    return fake_server.registered


class TestRegistration:
    def test_all_expected_tools_register(
        self, registered_tools: dict[str, Callable[..., Any]]
    ) -> None:
        assert set(registered_tools) == {"health", "get_current_user", "ask_genie"}

    def test_every_tool_has_a_docstring(
        self, registered_tools: dict[str, Callable[..., Any]]
    ) -> None:
        # Docstrings are the contract AI assistants use to route tool calls.
        for name, tool_function in registered_tools.items():
            assert tool_function.__doc__ and tool_function.__doc__.strip(), name


class TestHealth:
    def test_reports_healthy(self, registered_tools: dict[str, Callable[..., Any]]) -> None:
        result = registered_tools["health"]()

        assert result["status"] == "healthy"


class TestGetCurrentUser:
    def test_returns_user_information(
        self,
        registered_tools: dict[str, Callable[..., Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake_user = SimpleNamespace(
            display_name="Issar Arab", user_name="issar@example.com", active=True
        )
        fake_client = SimpleNamespace(current_user=SimpleNamespace(me=lambda: fake_user))
        monkeypatch.setattr(utils, "get_user_authenticated_workspace_client", lambda: fake_client)

        result = registered_tools["get_current_user"]()

        assert result == {
            "display_name": "Issar Arab",
            "user_name": "issar@example.com",
            "active": True,
        }

    def test_auth_failure_returns_error_dict(
        self,
        registered_tools: dict[str, Callable[..., Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def _raise() -> None:
            raise ValueError("no forwarded token")

        monkeypatch.setattr(utils, "get_user_authenticated_workspace_client", _raise)

        result = registered_tools["get_current_user"]()

        assert "error" in result
        assert "no forwarded token" in result["error"]


class TestAskGenie:
    def test_delegates_to_genie_client_without_style_prompt(
        self,
        registered_tools: dict[str, Callable[..., Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        captured_kwargs: dict[str, Any] = {}

        def _fake_ask_genie(question: str, **kwargs: Any) -> dict[str, Any]:
            captured_kwargs.update(kwargs, question=question)
            return {
                "question": question,
                "text": "Revenue grew 12%.",
                "conversation_id": "conv-42",
                "attachments": [],
                "query_results": [{"attachment_id": "att-1"}],
                "raw": {},
            }

        monkeypatch.setattr(genie_client, "ask_genie", _fake_ask_genie)

        result = registered_tools["ask_genie"]("What was revenue?", conversation_id="conv-42")

        assert captured_kwargs["question"] == "What was revenue?"
        assert captured_kwargs["conversation_id"] == "conv-42"
        # The MCP surface wants raw answers; presentation is the caller's job.
        assert captured_kwargs["apply_style_prompt"] is False
        assert result["status"] == "ok"
        assert result["conversation_id"] == "conv-42"
        assert result["answer"] == "Revenue grew 12%."
        assert result["query_results"] == [{"attachment_id": "att-1"}]

    def test_failure_returns_structured_error(
        self,
        registered_tools: dict[str, Callable[..., Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def _fake_ask_genie(question: str, **kwargs: Any) -> dict[str, Any]:
            raise ValueError("GENIE_SPACE_ID is not set")

        monkeypatch.setattr(genie_client, "ask_genie", _fake_ask_genie)

        result = registered_tools["ask_genie"]("What was revenue?")

        assert result["status"] == "error"
        assert "GENIE_SPACE_ID" in result["error"]
        assert result["question"] == "What was revenue?"
