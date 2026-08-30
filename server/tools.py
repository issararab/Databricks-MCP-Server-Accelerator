"""
Tools module for the MCP server.

This module defines all the tools (functions) that the MCP server exposes to clients.
Tools are the core functionality of an MCP server: they are callable functions that
AI assistants and other clients can invoke to perform specific actions.
"""

from typing import Any

from fastmcp import FastMCP

from server import genie_client, utils


def load_tools(mcp_server: FastMCP) -> None:
    """
    Register all MCP tools with the server.

    Args:
        mcp_server: The FastMCP instance the tools attach to.
    """

    @mcp_server.tool
    def health() -> dict[str, Any]:
        """
        Check the health of the MCP server and Databricks connection.
        """
        return {
            "status": "healthy",
            "message": "Custom MCP Server is healthy and connected to Databricks Apps.",
        }

    @mcp_server.tool
    def get_current_user() -> dict[str, Any]:
        """
        Get information about the current authenticated user.
        """
        try:
            user_client = utils.get_user_authenticated_workspace_client()
            user = user_client.current_user.me()
            return {
                "display_name": user.display_name,
                "user_name": user.user_name,
                "active": user.active,
            }
        except Exception as e:
            return {"error": str(e), "message": "Failed to retrieve user information"}

    @mcp_server.tool
    def ask_genie(question: str, conversation_id: str | None = None) -> dict[str, Any]:
        """
        Ask Databricks Genie a natural-language question about your data.

        Args:
            question: The user's natural-language question for Genie.
            conversation_id: Optional id returned by a previous ask_genie call.
                Pass it to ask a follow-up question in the same conversation
                (Genie keeps its context). Omit to start a new conversation.

        Returns:
            A dictionary with status, conversation_id (pass it back for
            follow-up questions), question, answer text, and query_results
            (the data rows behind the answer, when Genie ran a query), or an
            error.
        """
        try:
            result = genie_client.ask_genie(
                question,
                conversation_id=conversation_id,
                apply_style_prompt=False,
            )
            return {
                "status": "ok",
                "conversation_id": result["conversation_id"],
                "question": question,
                "answer": result["text"],
                "query_results": result["query_results"],
            }
        except Exception as e:
            return {
                "status": "error",
                "question": question,
                "error": str(e),
            }
