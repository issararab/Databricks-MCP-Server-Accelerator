"""
The single Genie integration point for the accelerator.

Used by both the ask_genie MCP tool (server/tools.py) and the Slack bot
(server/slack_socket.py). Handles conversation start/continue, optional
style prompting, answer extraction, and query-result fetching.
"""

import datetime
import json
import os
from typing import Any

from databricks.sdk import WorkspaceClient

# Genie can run long analytical queries; cap how long a single question waits.
_GENIE_RESPONSE_TIMEOUT: datetime.timedelta = datetime.timedelta(minutes=5)

# Top-level response keys that may carry answer text alongside attachments.
_FALLBACK_ANSWER_KEYS: tuple[str, ...] = ("answer", "text")

# Created lazily on first use: WorkspaceClient() resolves credentials (and may
# hit the network), which must not happen at import time; the server has to
# start even when Databricks auth is unavailable.
_workspace_client: WorkspaceClient | None = None


def _get_workspace_client() -> WorkspaceClient:
    """Return the shared WorkspaceClient, creating it on first use."""
    global _workspace_client
    if _workspace_client is None:
        _workspace_client = WorkspaceClient()
    return _workspace_client


GENIE_STYLE_PROMPT: str = """
Answer like the Databricks Genie Space UI.

Do not expose SQL queries, internal reasoning, table names, or implementation details
unless the user explicitly asks for them.

Return a business-facing answer with:
1. A clear title
2. A concise executive summary
3. Key metrics or ranked results when applicable
4. Business interpretation
5. Suggested follow-up questions

If the question requires data analysis, prefer using business names and readable labels
instead of technical IDs.

If the result contains numeric comparisons, include a compact table-style summary in text.
"""


def _extract_text_from_response(data: dict[str, Any], original_question: str) -> str:
    """
    Extract user-facing answer text from Genie response attachments.

    Args:
        data: Genie message as a dict.
        original_question: The content that was sent to Genie; echoed values
            matching it are not treated as answer text.

    Returns:
        The combined answer text, or a fallback notice when none is found.
    """

    text_parts = []

    for attachment in data.get("attachments", []):
        text_block = attachment.get("text")

        if isinstance(text_block, dict):
            content = text_block.get("content")

            if content:
                text_parts.append(content)

    for key in _FALLBACK_ANSWER_KEYS:
        value = data.get(key)

        if value and value.strip() != original_question.strip():
            text_parts.append(value)

    if not text_parts:
        return "Genie returned a response, but I could not extract detailed text yet."

    return "\n\n".join(text_parts)


def _fetch_query_results(space_id: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Fetch query result data for Genie query attachments.

    The initial Genie response usually contains query metadata such as:
    - attachment_id
    - statement_id
    - row_count

    The actual rows must be fetched separately using the attachment query result API.

    Args:
        space_id: The Genie space the conversation belongs to.
        data: Genie message as a dict (must carry conversation and message ids).

    Returns:
        One entry per query attachment with its id, query metadata, and
        fetched result; empty when the message has no fetchable queries.
    """

    query_results = []

    conversation_id = data.get("conversation_id")
    message_id = data.get("message_id") or data.get("id")

    if not conversation_id or not message_id:
        return query_results

    for attachment in data.get("attachments", []):
        query_block = attachment.get("query")

        if not isinstance(query_block, dict):
            continue

        attachment_id = attachment.get("attachment_id")

        if not attachment_id:
            continue

        try:
            result = _get_workspace_client().genie.get_message_attachment_query_result(
                space_id=space_id,
                conversation_id=conversation_id,
                message_id=message_id,
                attachment_id=attachment_id,
            )

            result_dict = result.as_dict()

            print(">>> ATTACHMENT QUERY RESULT <<<")
            print(json.dumps(result_dict, indent=2, default=str))

            query_results.append(
                {
                    "attachment_id": attachment_id,
                    "query": query_block,
                    "result": result_dict,
                }
            )

        except Exception as error:
            print(">>> Failed to fetch attachment query result")
            print(str(error))

    return query_results


def ask_genie(
    question: str,
    conversation_id: str | None = None,
    apply_style_prompt: bool = True,
) -> dict[str, Any]:
    """
    Send a question to Databricks Genie and return a structured response.

    This is the single Genie integration point, shared by the `ask_genie`
    MCP tool and the Slack bot.

    Args:
        question: The user's natural-language question.
        conversation_id: Pass the id from a previous result to continue that
            conversation (follow-up questions keep Genie's context). Omit to
            start a new conversation.
        apply_style_prompt: Wrap the first message of a new conversation in
            the Genie-UI style prompt (business-facing answers). Set False
            for raw Genie output, e.g. when an AI assistant does its own
            presentation.

    Returned structure:
    {
        "question": original user question,
        "text": user-facing answer text,
        "conversation_id": id to pass back for follow-up questions,
        "attachments": raw Genie attachments,
        "query_results": fetched query result rows if available,
        "raw": full Genie response
    }
    """

    space_id = os.getenv("GENIE_SPACE_ID")
    if not space_id:
        raise ValueError(
            "GENIE_SPACE_ID is not set. Set it in app.yaml using "
            "valueFrom: genie-space, or export it locally."
        )

    content = question
    if apply_style_prompt and conversation_id is None:
        content = f"{GENIE_STYLE_PROMPT}\n\nUser question:\n{question}".strip()

    genie = _get_workspace_client().genie

    if conversation_id:
        message = genie.create_message_and_wait(
            space_id=space_id,
            conversation_id=conversation_id,
            content=content,
            timeout=_GENIE_RESPONSE_TIMEOUT,
        )
    else:
        message = genie.start_conversation_and_wait(
            space_id=space_id,
            content=content,
            timeout=_GENIE_RESPONSE_TIMEOUT,
        )

    data = message.as_dict()

    print(">>> FULL GENIE RESPONSE <<<")
    print(json.dumps(data, indent=2, default=str))

    query_results = _fetch_query_results(
        space_id=space_id,
        data=data,
    )

    answer_text = _extract_text_from_response(
        data=data,
        original_question=content,
    )

    return {
        "question": question,
        "text": answer_text,
        "conversation_id": data.get("conversation_id") or conversation_id,
        "attachments": data.get("attachments", []),
        "query_results": query_results,
        "raw": data,
    }
