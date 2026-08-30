#!/usr/bin/env python3
"""
Test a remote MCP server deployed as a Databricks App.

Connects with user-level OAuth authentication, lists the available tools,
and calls each one to verify the deployment end to end.

Usage:
    python query_remote.py --host <host> --token <token> --app-url <app-url>

Example:
    python query_remote.py \\
        --host https://dbc-a1b2345c-d6e7.cloud.databricks.com \\
        --token eyJr...Dkag \\
        --app-url https://dbc-a1b2345c-d6e7.cloud.databricks.com/serving-endpoints/my-app
"""

import argparse
import sys

from databricks.sdk import WorkspaceClient
from databricks_mcp import DatabricksMCPClient

_SEPARATOR_WIDTH: int = 70


def main() -> None:
    """Connect to the deployed MCP server, list its tools, and call each one."""
    parser = argparse.ArgumentParser(
        description="Test remote MCP server deployed as Databricks App"
    )

    parser.add_argument("--host", required=True, help="Databricks workspace URL")

    parser.add_argument("--token", required=True, help="OAuth access token")

    parser.add_argument("--app-url", required=True, help="Databricks App URL (without /mcp suffix)")

    args = parser.parse_args()

    print("=" * _SEPARATOR_WIDTH)
    print("Testing Remote MCP Server - Databricks App")
    print("=" * _SEPARATOR_WIDTH)
    print(f"\nWorkspace: {args.host}")
    print(f"App URL: {args.app_url}")
    print()

    try:
        # Create WorkspaceClient with OAuth token
        print("Step 1: Creating WorkspaceClient with OAuth token...")
        workspace_client = WorkspaceClient(host=args.host, token=args.token)
        print("✓ WorkspaceClient created successfully")
        print()

        # Create MCP client
        mcp_url = f"{args.app_url}/mcp"
        print(mcp_url)
        print(f"Step 2: Connecting to MCP server at {mcp_url}...")
        mcp_client = DatabricksMCPClient(server_url=mcp_url, workspace_client=workspace_client)
        print("✓ MCP client connected successfully")
        print()

        # List available tools
        print("Step 3: Listing available MCP tools...")
        print("-" * _SEPARATOR_WIDTH)
        tools = mcp_client.list_tools()
        print(tools)
        print("-" * _SEPARATOR_WIDTH)
        print(f"✓ Found {len(tools) if isinstance(tools, list) else 'N/A'} tools")
        print()

        for tool in tools:
            print(f"Testing tool: {tool.name}")
            print("-" * _SEPARATOR_WIDTH)
            tool_result = mcp_client.call_tool(tool.name)
            print(tool_result)
            print("-" * _SEPARATOR_WIDTH)

        print("=" * _SEPARATOR_WIDTH)
        print("✓ All Tests Passed!")
        print("=" * _SEPARATOR_WIDTH)

    except Exception as error:
        print()
        print("=" * _SEPARATOR_WIDTH)
        print(f"✗ Error: {error}")
        print("=" * _SEPARATOR_WIDTH)
        sys.exit(1)


if __name__ == "__main__":
    main()
