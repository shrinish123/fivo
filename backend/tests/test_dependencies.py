"""Google sign-in's verification path: the package it needs is declared,
Google being unreachable is a 503 not a 500, and Google's certs are fetched
with a timeout and kept for an hour."""

import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.auth.exceptions import TransportError

from app.services import auth_service

BACKEND = Path(__file__).resolve().parent.parent


def test_google_auth_declares_its_requests_transport() -> None:
    """Declared, not left to arrive through some other package (which is
    how it went missing on 7 Dec 2026)."""
    deps = tomllib.loads((BACKEND / "pyproject.toml").read_text())["project"]["dependencies"]
    assert any(d.replace(" ", "").startswith("google-auth[requests]") for d in deps), deps
    pinned = (BACKEND / "requirements.lock").read_text()
    assert "\nrequests==" in pinned


async def test_google_unreachable_is_a_503(client, monkeypatch) -> None:
    def unreachable(*a, **k):  # noqa: ANN002, ANN003, ANN202
        raise TransportError("certs fetch timed out")

    monkeypatch.setattr(
        auth_service.settings, "google_client_id", "client.apps.googleusercontent.com"
    )
    monkeypatch.setattr(auth_service.g_id_token, "verify_oauth2_token", unreachable)
    resp = await client.post("/api/v1/auth/google", json={"id_token": "x" * 40})
    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "GOOGLE_UNAVAILABLE"


def test_google_certs_fetched_with_a_timeout_and_kept(monkeypatch) -> None:
    calls: list[dict] = []

    def fake(self, url, method="GET", body=None, headers=None, timeout=None, **kwargs):  # noqa: ANN001, ANN003, ANN202
        calls.append({"url": url, "timeout": timeout})
        return SimpleNamespace(status=200, data=b"{}", headers={})

    monkeypatch.setattr(auth_service.g_requests.Request, "__call__", fake)
    request = auth_service._GoogleRequest()
    url = "https://www.googleapis.com/oauth2/v1/certs"
    request(url)
    request(url)
    assert len(calls) == 1 and calls[0]["timeout"] == auth_service._GoogleRequest.TIMEOUT_S


@pytest.mark.parametrize("status", [500, 404])
def test_google_error_pages_are_not_kept(monkeypatch, status) -> None:
    calls: list[str] = []

    def fake(self, url, method="GET", body=None, headers=None, timeout=None, **kwargs):  # noqa: ANN001, ANN003, ANN202
        calls.append(url)
        return SimpleNamespace(status=status, data=b"", headers={})

    monkeypatch.setattr(auth_service.g_requests.Request, "__call__", fake)
    request = auth_service._GoogleRequest()
    request("https://www.googleapis.com/oauth2/v1/certs")
    request("https://www.googleapis.com/oauth2/v1/certs")
    assert len(calls) == 2
