"""Unit tests for server/utils.py: environment detection and user auth."""

from typing import Any

import pytest

from server import utils


class _FakeWorkspaceClient:
    """Records the kwargs WorkspaceClient was constructed with."""

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs


@pytest.fixture
def fake_workspace_client(monkeypatch: pytest.MonkeyPatch) -> type[_FakeWorkspaceClient]:
    """Replace the SDK client so no credential resolution happens."""
    monkeypatch.setattr(utils, "WorkspaceClient", _FakeWorkspaceClient)
    return _FakeWorkspaceClient


class TestGetUserAuthenticatedWorkspaceClient:
    def test_local_mode_uses_default_auth(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_workspace_client: type[_FakeWorkspaceClient],
    ) -> None:
        monkeypatch.delenv("DATABRICKS_APP_NAME", raising=False)

        client = utils.get_user_authenticated_workspace_client()

        assert isinstance(client, _FakeWorkspaceClient)
        assert client.kwargs == {}

    def test_deployed_mode_requires_forwarded_token(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_workspace_client: type[_FakeWorkspaceClient],
    ) -> None:
        monkeypatch.setenv("DATABRICKS_APP_NAME", "test-app")
        utils.header_store.set({})

        with pytest.raises(ValueError, match="x-forwarded-access-token"):
            utils.get_user_authenticated_workspace_client()

    def test_deployed_mode_uses_forwarded_token(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_workspace_client: type[_FakeWorkspaceClient],
    ) -> None:
        monkeypatch.setenv("DATABRICKS_APP_NAME", "test-app")
        utils.header_store.set({"x-forwarded-access-token": "user-token-123"})

        client = utils.get_user_authenticated_workspace_client()

        assert isinstance(client, _FakeWorkspaceClient)
        assert client.kwargs == {"token": "user-token-123", "auth_type": "pat"}


class TestGetWorkspaceClient:
    def test_returns_default_client(
        self, fake_workspace_client: type[_FakeWorkspaceClient]
    ) -> None:
        client = utils.get_workspace_client()

        assert isinstance(client, _FakeWorkspaceClient)
        assert client.kwargs == {}
