"""
Slack surface for the accelerator: a Bolt app running in Socket Mode.

Handles the /askgenie slash command, direct messages, and @mentions by
forwarding questions to Genie (server/genie_client.py), formatting the answer
as Block Kit (server/slack_formatter.py), and uploading an auto-generated
chart (server/chart_builder.py).

The integration is optional: without SLACK_BOT_TOKEN and SLACK_APP_TOKEN the
module logs a notice and does nothing (Claude.md rule 12).
"""

import os
import threading
import traceback
from collections.abc import Callable
from typing import Any

from slack_bolt import Ack, App, Respond, Say
from slack_bolt.adapter.socket_mode import SocketModeHandler
from slack_sdk.errors import SlackApiError
from slack_sdk.web import WebClient

from server.chart_builder import (
    build_chart_from_result,
    extract_chart_title,
)
from server.genie_client import ask_genie
from server.slack_formatter import (
    format_genie_for_slack,
    to_slack_mrkdwn,
)

# Chart titles derived from raw user questions are truncated for readability.
_MAX_QUESTION_TITLE_LENGTH: int = 80

_FALLBACK_ANSWER_TEXT: str = "Genie returned a response."
_FALLBACK_CHART_TITLE: str = "Genie Chart"


def _get_real_dm_channel(client: WebClient, user_id: str) -> str:
    """Open (or fetch) the direct-message channel with a user and return its id."""
    response = client.conversations_open(users=user_id)
    return response["channel"]["id"]


def _upload_chart_to_slack(
    client: WebClient,
    chart_path: str,
    channel_id: str | None = None,
    user_id: str | None = None,
) -> None:
    """
    Upload a chart image to a channel or DM, then remove the temp file.

    Args:
        client: Slack Web API client of the running Bolt app.
        chart_path: Path of the PNG produced by build_chart_from_result.
        channel_id: Target channel; used when it is a public/private channel.
        user_id: Fallback target, the user's DM channel.
    """
    if not chart_path:
        return

    try:
        # Slack channel ids starting with C (public) or G (private/group) can
        # be uploaded to directly; anything else needs the user's DM channel.
        if channel_id and channel_id.startswith(("C", "G")):
            upload_channel = channel_id
        elif user_id:
            upload_channel = _get_real_dm_channel(client, user_id)
        else:
            return

        print(">>> Uploading chart to:", upload_channel)

        client.files_upload_v2(
            channel=upload_channel,
            file=chart_path,
            title="Genie chart",
            initial_comment="Chart generated from the Genie query result.",
        )

    except SlackApiError as error:
        print(">>> Failed to upload chart")
        print("Slack error:", error.response.get("error"))
        traceback.print_exc()

    finally:
        # The chart is a one-shot temp file; remove it after the upload attempt.
        try:
            os.remove(chart_path)
        except OSError:
            pass


def _answer_question_with_genie(
    slack_client: WebClient,
    question: str,
    post_answer: Callable[[str, list[dict[str, Any]]], None],
    make_chart_title: Callable[[dict[str, Any]], str],
    channel_id: str | None = None,
    user_id: str | None = None,
) -> None:
    """
    Run the shared answer flow: ask Genie, post the answer, upload a chart.

    The slash-command and DM handlers share this flow; only the genuinely
    channel-specific pieces are parameterized: how the answer is posted,
    how the chart is titled, and where the upload is routed.

    Args:
        slack_client: Slack Web API client of the running Bolt app.
        question: The user's natural-language question.
        post_answer: Posts (plain_text, blocks) back to the user.
        make_chart_title: Derives the chart title from the Genie result.
        channel_id: Upload target channel, when the surface has one.
        user_id: Upload fallback target (the user's DM channel).
    """
    result = ask_genie(question)

    blocks = format_genie_for_slack(result)
    plain_text = to_slack_mrkdwn(result.get("text", _FALLBACK_ANSWER_TEXT))

    post_answer(plain_text, blocks)

    chart_path = build_chart_from_result(result, title=make_chart_title(result))

    print(">>> Generated chart path:", chart_path)

    if chart_path:
        _upload_chart_to_slack(
            slack_client,
            chart_path=chart_path,
            channel_id=channel_id,
            user_id=user_id,
        )


def create_slack_app() -> App:
    """
    Build the Slack Bolt app and register all handlers.

    Requires SLACK_BOT_TOKEN in the environment; only called from
    boot_socket_mode_once() after the tokens have been checked.

    Returns:
        The configured Bolt App with the /askgenie command, app-mention, and
        direct-message handlers registered.
    """

    slack_app = App(token=os.environ["SLACK_BOT_TOKEN"])

    @slack_app.command("/askgenie")
    def handle_askgenie(ack: Ack, respond: Respond, command: dict[str, Any]) -> None:
        ack()

        print(">>> /askgenie command received")
        print(">>> Command payload:", command)

        question = command.get("text", "").strip()
        channel_id = command.get("channel_id")
        user_id = command.get("user_id")

        if not question:
            respond(
                response_type="ephemeral",
                text="Please provide a question after `/askgenie`.",
            )
            return

        respond(response_type="ephemeral", text="Asking Genie...")

        try:
            _answer_question_with_genie(
                slack_app.client,
                question,
                post_answer=lambda text, blocks: respond(
                    response_type="in_channel", text=text, blocks=blocks
                ),
                make_chart_title=lambda result: (
                    extract_chart_title(result) or _FALLBACK_CHART_TITLE
                ),
                channel_id=channel_id,
                user_id=user_id,
            )

        except Exception as error:
            print(">>> Error while handling /askgenie")
            traceback.print_exc()

            respond(
                response_type="ephemeral",
                text=f"Error while querying Genie: {str(error)}",
            )

    @slack_app.event("app_mention")
    def handle_app_mention(event: dict[str, Any], say: Say) -> None:
        text = event.get("text", "").strip()

        say(text=(f"Use `/askgenie` to query Genie.\nExample:\n`/askgenie {text}`"))

    @slack_app.event("message")
    def handle_dm(event: dict[str, Any], say: Say) -> None:
        if event.get("channel_type") != "im":
            return

        question = event.get("text", "").strip()
        user_id = event.get("user")

        if not question:
            say(text="Send a message and I will ask Genie.")
            return

        try:
            _answer_question_with_genie(
                slack_app.client,
                question,
                post_answer=lambda text, blocks: say(text=text, blocks=blocks),
                make_chart_title=lambda _result: question[:_MAX_QUESTION_TITLE_LENGTH],
                user_id=user_id,
            )

        except Exception as error:
            print(">>> Error while handling DM")
            traceback.print_exc()
            say(text=f"Error while querying Genie: {str(error)}")

    return slack_app


def _start_socket_mode(slack_app: App) -> None:
    """Connect the Bolt app to Slack over Socket Mode (blocks the thread)."""
    print(">>> Starting Slack Socket Mode")

    handler = SocketModeHandler(
        slack_app,
        os.environ["SLACK_APP_TOKEN"],
    )

    handler.start()


def boot_socket_mode_once() -> None:
    """
    Start the Slack bot on a daemon thread if it is configured.

    The Slack integration is optional: when SLACK_BOT_TOKEN or
    SLACK_APP_TOKEN is missing, the bot is skipped with a notice and the
    MCP server runs normally. A Slack initialization failure is logged
    but never takes the server down.
    """

    if not os.environ.get("SLACK_BOT_TOKEN") or not os.environ.get("SLACK_APP_TOKEN"):
        print(
            ">>> Slack integration disabled: set SLACK_BOT_TOKEN and "
            "SLACK_APP_TOKEN to enable the Slack bot."
        )
        return

    try:
        slack_app = create_slack_app()
    except Exception:
        print(">>> Slack app initialization failed; Slack integration disabled.")
        traceback.print_exc()
        return

    def run() -> None:
        try:
            _start_socket_mode(slack_app)
        except Exception:
            print(">>> Socket Mode crashed")
            traceback.print_exc()

    thread = threading.Thread(target=run, daemon=True, name="slack-socket-mode")
    thread.start()


boot_socket_mode_once()
