"""
Slack presentation layer: convert Genie answers into Slack-native output.

Markdown is translated to Slack mrkdwn and long answers are chunked into
Block Kit sections within Slack's per-block and per-message limits.
"""

import re
from typing import Any

# Slack limits: section blocks cap text length; messages cap block count.
MAX_SECTION_TEXT_LENGTH: int = 2900
MAX_BLOCKS_PER_MESSAGE: int = 50

# Keep suggested follow-ups short so the message stays scannable.
MAX_FOLLOW_UP_QUESTIONS: int = 3


def to_slack_mrkdwn(text: str) -> str:
    """
    Convert common Markdown syntax into Slack-compatible mrkdwn.

    Slack uses *bold* instead of **bold** and has no heading syntax, so
    headings become bold lines.

    Args:
        text: Markdown text (typically a Genie answer).

    Returns:
        The mrkdwn-formatted text, stripped of surrounding whitespace.
    """

    if not text:
        return ""

    # Convert Markdown bold **text** to Slack bold *text*
    text = re.sub(r"\*\*(.*?)\*\*", r"*\1*", text)

    # Convert Markdown headings to bold Slack lines
    text = re.sub(r"^###\s+(.*)$", r"*\1*", text, flags=re.MULTILINE)
    text = re.sub(r"^##\s+(.*)$", r"*\1*", text, flags=re.MULTILINE)
    text = re.sub(r"^#\s+(.*)$", r"*\1*", text, flags=re.MULTILINE)

    return text.strip()


def _chunk_text(text: str, max_length: int = MAX_SECTION_TEXT_LENGTH) -> list[str]:
    """
    Split long text into Slack-safe chunks.

    Prefers splitting on newlines, then sentence ends, and only then
    mid-text, so chunks stay readable.

    Args:
        text: The text to split.
        max_length: Maximum characters per chunk.

    Returns:
        Ordered list of chunks; empty when the input is empty.
    """

    if not text:
        return []

    chunks: list[str] = []

    while len(text) > max_length:
        split_at = text.rfind("\n", 0, max_length)

        if split_at == -1:
            split_at = text.rfind(". ", 0, max_length)

        if split_at == -1:
            split_at = max_length

        chunks.append(text[:split_at].strip())
        text = text[split_at:].strip()

    if text:
        chunks.append(text.strip())

    return chunks


def extract_suggested_questions(result: dict[str, Any]) -> list[str]:
    """
    Extract suggested follow-up questions from Genie attachments.

    Args:
        result: Structured Genie result (from genie_client.ask_genie).

    Returns:
        The suggested questions, in attachment order (possibly empty).
    """

    questions: list[str] = []

    for attachment in result.get("attachments", []):
        suggestions = attachment.get("suggested_questions")

        if isinstance(suggestions, dict):
            questions.extend(suggestions.get("questions", []))

    return questions


def format_follow_up_questions(questions: list[str]) -> str:
    """
    Format follow-up questions as a Slack mrkdwn bullet list.

    Args:
        questions: Candidate follow-up questions.

    Returns:
        A mrkdwn block with up to MAX_FOLLOW_UP_QUESTIONS bullets, or an
        empty string when there are none.
    """

    if not questions:
        return ""

    formatted_questions = "\n".join(
        [f"• {question}" for question in questions[:MAX_FOLLOW_UP_QUESTIONS]]
    )

    return f"*Suggested follow-up questions:*\n{formatted_questions}"


def format_genie_for_slack(result: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Format a Genie response for Slack in a business-facing style.

    This intentionally does not expose SQL queries, internal reasoning,
    data sourcing, or implementation details. The goal is to make the Slack
    response feel closer to the Databricks Genie Space UI.

    Args:
        result: Structured Genie result (from genie_client.ask_genie).

    Returns:
        Block Kit blocks: a header followed by one section per text chunk,
        capped at Slack's per-message block limit.
    """

    text = to_slack_mrkdwn(result.get("text", ""))

    blocks: list[dict[str, Any]] = []

    blocks.append(
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": "Genie Answer",
            },
        }
    )

    for chunk in _chunk_text(text):
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": chunk,
                },
            }
        )

    return blocks[:MAX_BLOCKS_PER_MESSAGE]
