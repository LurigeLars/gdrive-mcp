from __future__ import annotations

import json
import stat
from types import SimpleNamespace

import pytest

from gdrive_mcp import token_store
from gdrive_mcp.api import GoogleApi


def _token() -> dict:
    return {
        "token": "test-access-value",
        "refresh_token": "test-refresh-value",
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_id": "test-client-id",
        "client_secret": "test-client-value",
        "scopes": ["https://www.googleapis.com/auth/drive"],
    }


def test_token_store_round_trip(tmp_path):
    path = tmp_path / ("token.dpapi" if token_store.is_windows() else "token.json")
    value = _token()

    token_store.save_token_info(path, value)

    assert token_store.load_token_info(path) == value
    if token_store.is_windows():
        raw = path.read_bytes()
        assert b"test-access-value" not in raw
        assert b"test-refresh-value" not in raw
        assert b"test-client-value" not in raw


def test_expired_oauth_token_is_refreshed_and_reused_after_cold_start(monkeypatch, tmp_path):
    from google.auth.transport.requests import Request

    path = tmp_path / "private-token-store" / (
        "token.dpapi" if token_store.is_windows() else "token.json"
    )
    initial = _token() | {"expiry": "2000-01-01T00:00:00Z"}
    token_store.save_token_info(path, initial)
    refresh_urls = []

    def refresh_request(_self, url, method, **_kwargs):
        assert method == "POST"
        assert url == initial["token_uri"]
        refresh_urls.append(url)
        return SimpleNamespace(
            status=200,
            data=b'{"access_token":"test-refreshed-access","expires_in":3600}',
        )

    monkeypatch.setattr(Request, "__call__", refresh_request)

    with GoogleApi.from_token(path).s as session:
        assert session.credentials.token == "test-refreshed-access"

    stored = token_store.load_token_info(path)
    assert stored["token"] == "test-refreshed-access"
    assert stored["refresh_token"] == initial["refresh_token"]
    assert list(path.parent.iterdir()) == [path]
    if not token_store.is_windows():
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(path.stat().st_mode) == 0o600

    with GoogleApi.from_token(path).s as restarted_session:
        assert restarted_session.credentials.token == stored["token"]
    assert refresh_urls == [initial["token_uri"]]


def test_windows_storage_path_uses_protection_before_disk(monkeypatch, tmp_path):
    path = tmp_path / "token.dpapi"
    value = _token()

    monkeypatch.setattr(token_store, "is_windows", lambda: True)
    monkeypatch.setattr(token_store, "_protect_windows", lambda raw: b"dpapi-test:" + raw[::-1])
    monkeypatch.setattr(
        token_store,
        "_unprotect_windows",
        lambda raw: raw.removeprefix(b"dpapi-test:")[::-1],
    )

    token_store.save_token_info(path, value)

    raw = path.read_bytes()
    assert raw.startswith(b"dpapi-test:")
    assert b"test-refresh-value" not in raw
    assert token_store.load_token_info(path) == value


def test_invalid_token_is_rejected(monkeypatch, tmp_path):
    # This test targets the JSON decoder. Windows DPAPI behavior is exercised by
    # test_token_store_round_trip, so force the plaintext decoder path here.
    monkeypatch.setattr(token_store, "is_windows", lambda: False)
    path = tmp_path / "token.json"
    path.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")

    with pytest.raises(token_store.TokenStoreError, match="invalid"):
        token_store.load_token_info(path)
