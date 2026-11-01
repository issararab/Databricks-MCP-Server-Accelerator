"""Unit tests for server/slack_socket.py: upload routing and graceful boot.

The Slack Web API client is replaced with a recording fake; no Slack
connectivity is involved.
"""

import os
import tempfile
from typing import Any

import pytest

from server import slack_socket


class _FakeSlackClient:
    """Records Slack Web API calls made by the upload helper."""

    def __init__(self) -> None:
        self.uploads: list[dict[str, Any]] = []
        self.opened_dm_users: list[str] = []

    def files_upload_v2(self, **kwargs: Any) -> None:
        self.uploads.append(kwargs)

    def conversations_open(self, users: str) -> dict[str, Any]:
        self.opened_dm_users.append(users)
        return {"channel": {"id": f"D-{users}"}}


def _make_temp_chart() -> str:
    """Create a placeholder chart file the way chart_builder does."""
    file_descriptor, path = tempfile.mkstemp(prefix="genie_chart_test_", suffix=".png")
    os.close(file_descriptor)
    return path


class TestUploadChartToSlack:
    def test_uploads_directly_to_channel(self) -> None:
        client = _FakeSlackClient()
        chart_path = _make_temp_chart()

        slack_socket._upload_chart_to_slack(client, chart_path, channel_id="C123")

        assert len(client.uploads) == 1
        assert client.uploads[0]["channel"] == "C123"
        assert not client.opened_dm_users

    def test_falls_back_to_dm_channel(self) -> None:
        client = _FakeSlackClient()
        chart_path = _make_temp_chart()

        slack_socket._upload_chart_to_slack(client, chart_path, user_id="U777")

        assert client.opened_dm_users == ["U777"]
        assert client.uploads[0]["channel"] == "D-U777"

    def test_no_target_means_no_upload(self) -> None:
        client = _FakeSlackClient()
        chart_path = _make_temp_chart()

        slack_socket._upload_chart_to_slack(client, chart_path)

        assert not client.uploads

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"channel_id": "C123"},
            {"user_id": "U777"},
            {},
        ],
    )
    def test_temp_file_removed_on_every_path(self, kwargs: dict[str, Any]) -> None:
        client = _FakeSlackClient()
        chart_path = _make_temp_chart()

        slack_socket._upload_chart_to_slack(client, chart_path, **kwargs)

        assert not os.path.exists(chart_path)


class TestAnswerQuestionWithGenie:
    """The shared slash-command/DM flow: ask, format, post, chart, upload."""

    @pytest.fixture
    def genie_result(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
        """Stub ask_genie with a canned result and return it for assertions."""
        result = {"text": "**Answer**: revenue grew", "query_results": []}
        monkeypatch.setattr(slack_socket, "ask_genie", lambda question: result)
        return result

    def test_posts_mrkdwn_answer_with_blocks(
        self, monkeypatch: pytest.MonkeyPatch, genie_result: dict[str, Any]
    ) -> None:
        monkeypatch.setattr(slack_socket, "build_chart_from_result", lambda result, title: None)
        posted: list[tuple[str, list[dict[str, Any]]]] = []

        slack_socket._answer_question_with_genie(
            _FakeSlackClient(),
            "What was revenue?",
            post_answer=lambda text, blocks: posted.append((text, blocks)),
            make_chart_title=lambda result: "Title",
        )

        assert len(posted) == 1
        answer_text, answer_blocks = posted[0]
        # Markdown bold is converted to Slack mrkdwn before posting.
        assert answer_text == "*Answer*: revenue grew"
        assert answer_blocks[0]["type"] == "header"

    def test_uploads_chart_with_routing_and_title(
        self, monkeypatch: pytest.MonkeyPatch, genie_result: dict[str, Any]
    ) -> None:
        received_titles: list[str] = []

        def _fake_build_chart(result: dict[str, Any], title: str) -> str:
            received_titles.append(title)
            return "chart-path.png"

        uploads: list[dict[str, Any]] = []
        monkeypatch.setattr(slack_socket, "build_chart_from_result", _fake_build_chart)
        monkeypatch.setattr(
            slack_socket,
            "_upload_chart_to_slack",
            lambda client, chart_path, channel_id=None, user_id=None: uploads.append(
                {"chart_path": chart_path, "channel_id": channel_id, "user_id": user_id}
            ),
        )

        slack_socket._answer_question_with_genie(
            _FakeSlackClient(),
            "What was revenue?",
            post_answer=lambda text, blocks: None,
            make_chart_title=lambda result: "Title from result",
            channel_id="C123",
            user_id="U777",
        )

        # The title factory receives the Genie result; the upload gets the
        # chart path and both routing targets.
        assert received_titles == ["Title from result"]
        assert uploads == [
            {"chart_path": "chart-path.png", "channel_id": "C123", "user_id": "U777"}
        ]

    def test_no_chart_means_no_upload(
        self, monkeypatch: pytest.MonkeyPatch, genie_result: dict[str, Any]
    ) -> None:
        monkeypatch.setattr(slack_socket, "build_chart_from_result", lambda result, title: None)

        def _must_not_upload(*args: Any, **kwargs: Any) -> None:
            raise AssertionError("upload must not run when no chart was built")

        monkeypatch.setattr(slack_socket, "_upload_chart_to_slack", _must_not_upload)

        slack_socket._answer_question_with_genie(
            _FakeSlackClient(),
            "What was revenue?",
            post_answer=lambda text, blocks: None,
            make_chart_title=lambda result: "Title",
        )


class TestBootSocketModeOnce:
    def test_missing_tokens_skip_slack_entirely(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)
        monkeypatch.delenv("SLACK_APP_TOKEN", raising=False)

        def _must_not_be_called() -> None:
            raise AssertionError("create_slack_app must not run without tokens")

        monkeypatch.setattr(slack_socket, "create_slack_app", _must_not_be_called)

        slack_socket.boot_socket_mode_once()

        assert "Slack integration disabled" in capsys.readouterr().out

    def test_initialization_failure_never_raises(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
        monkeypatch.setenv("SLACK_APP_TOKEN", "xapp-test")

        def _fail() -> None:
            raise RuntimeError("Slack is down")

        monkeypatch.setattr(slack_socket, "create_slack_app", _fail)

        # The server must survive a Slack failure (CLAUDE.md rule 12).
        slack_socket.boot_socket_mode_once()

        assert "Slack integration disabled" in capsys.readouterr().out
