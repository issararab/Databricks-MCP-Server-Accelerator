"""Unit tests for server/app.py: the landing-page route.

Importing server.app is safe without any configuration: tools register
lazily and the Slack bot skips itself when tokens are absent (rule 12).
"""

import asyncio
from pathlib import Path

import pytest
from fastapi.responses import FileResponse

from server import app as app_module


class TestServeIndex:
    def test_serves_landing_page_when_static_exists(self) -> None:
        result = asyncio.run(app_module.serve_index())

        assert isinstance(result, FileResponse)
        assert str(result.path).endswith("index.html")

    def test_falls_back_to_json_when_static_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(app_module, "STATIC_DIR", Path("nonexistent-static-dir"))

        result = asyncio.run(app_module.serve_index())

        assert result == {"message": "Custom MCP Server is running", "status": "healthy"}
