"""Unit tests for server/genie_client.py: the single Genie integration point.

The Databricks WorkspaceClient is replaced with an in-memory fake, so these
tests exercise conversation handling, style prompting, and extraction logic
without any network access.
"""

from types import SimpleNamespace
from typing import Any

import pytest

from server import genie_client

_SPACE_ID = "test-space-id"


class _FakeMessage:
    """Stands in for the SDK's GenieMessage: only as_dict() is used."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    def as_dict(self) -> dict[str, Any]:
        return self._data


class _FakeGenieApi:
    """Records Genie API calls and returns canned responses."""

    def __init__(self, message_data: dict[str, Any]) -> None:
        self.message_data = message_data
        self.start_calls: list[dict[str, Any]] = []
        self.continue_calls: list[dict[str, Any]] = []

    def start_conversation_and_wait(self, **kwargs: Any) -> _FakeMessage:
        self.start_calls.append(kwargs)
        return _FakeMessage(self.message_data)

    def create_message_and_wait(self, **kwargs: Any) -> _FakeMessage:
        self.continue_calls.append(kwargs)
        return _FakeMessage(self.message_data)

    def get_message_attachment_query_result(self, **kwargs: Any) -> _FakeMessage:
        return _FakeMessage({"statement_response": {"status": "ok"}})


@pytest.fixture
def fake_genie(monkeypatch: pytest.MonkeyPatch) -> _FakeGenieApi:
    """Install a fake Genie API and a valid GENIE_SPACE_ID."""
    message_data = {
        "conversation_id": "conv-123",
        "message_id": "msg-1",
        "attachments": [{"text": {"content": "Revenue grew 12%."}}],
    }
    fake_api = _FakeGenieApi(message_data)
    monkeypatch.setattr(genie_client, "_workspace_client", SimpleNamespace(genie=fake_api))
    monkeypatch.setenv("GENIE_SPACE_ID", _SPACE_ID)
    return fake_api


class TestAskGenie:
    def test_missing_space_id_raises_value_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("GENIE_SPACE_ID", raising=False)

        with pytest.raises(ValueError, match="GENIE_SPACE_ID"):
            genie_client.ask_genie("any question")

    def test_new_conversation_applies_style_prompt(self, fake_genie: _FakeGenieApi) -> None:
        result = genie_client.ask_genie("What was revenue?")

        assert len(fake_genie.start_calls) == 1
        sent_content = fake_genie.start_calls[0]["content"]
        assert "User question:\nWhat was revenue?" in sent_content
        assert "Answer like the Databricks Genie Space UI." in sent_content
        assert result["conversation_id"] == "conv-123"

    def test_style_prompt_can_be_disabled(self, fake_genie: _FakeGenieApi) -> None:
        genie_client.ask_genie("What was revenue?", apply_style_prompt=False)

        assert fake_genie.start_calls[0]["content"] == "What was revenue?"

    def test_continuation_uses_existing_conversation(self, fake_genie: _FakeGenieApi) -> None:
        genie_client.ask_genie("And for EMEA only?", conversation_id="conv-123")

        assert not fake_genie.start_calls
        assert len(fake_genie.continue_calls) == 1
        continuation = fake_genie.continue_calls[0]
        assert continuation["conversation_id"] == "conv-123"
        # Genie keeps conversation context, so the style prompt is not re-sent.
        assert continuation["content"] == "And for EMEA only?"

    def test_answer_text_extracted_from_attachments(self, fake_genie: _FakeGenieApi) -> None:
        result = genie_client.ask_genie("What was revenue?")

        assert result["text"] == "Revenue grew 12%."
        assert result["question"] == "What was revenue?"

    def test_query_results_fetched_for_query_attachments(self, fake_genie: _FakeGenieApi) -> None:
        fake_genie.message_data["attachments"] = [
            {
                "attachment_id": "att-1",
                "query": {"query": "SELECT 1"},
            }
        ]

        result = genie_client.ask_genie("Run the query")

        assert len(result["query_results"]) == 1
        assert result["query_results"][0]["attachment_id"] == "att-1"
        assert result["query_results"][0]["result"] == {"statement_response": {"status": "ok"}}


class TestGetWorkspaceClient:
    def test_client_is_created_once_and_cached(self, monkeypatch: pytest.MonkeyPatch) -> None:
        creation_count = {"value": 0}

        class _CountingClient:
            def __init__(self) -> None:
                creation_count["value"] += 1

        monkeypatch.setattr(genie_client, "_workspace_client", None)
        monkeypatch.setattr(genie_client, "WorkspaceClient", _CountingClient)

        first_client = genie_client._get_workspace_client()
        second_client = genie_client._get_workspace_client()

        assert first_client is second_client
        assert creation_count["value"] == 1


class TestExtractTextFromResponse:
    def test_falls_back_when_nothing_extractable(self) -> None:
        text = genie_client._extract_text_from_response({"attachments": []}, "question")

        assert "could not extract" in text

    def test_ignores_echo_of_the_question(self) -> None:
        data = {"attachments": [], "answer": "the question", "text": "real answer"}

        text = genie_client._extract_text_from_response(data, "the question")

        assert text == "real answer"
