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
        return SimpleNamespace(status=200, data=b'{"kid": "cert"}', headers={})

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


async def test_a_malformed_token_is_a_401_not_google_being_down(client, monkeypatch) -> None:
    """google-auth's MalformedError is a GoogleAuthError and a ValueError;
    it's the token's fault, so it must not read as Google being down. The
    user gets a plain message, not google-auth's (which quotes the token)."""
    from google.auth.exceptions import MalformedError

    token = "eyJhbGciOiJSUzI1NiJ9-not-really-a-jwt-xxxxxxxx"

    def malformed(*a, **k):  # noqa: ANN002, ANN003, ANN202
        raise MalformedError(f"Wrong number of segments in token: {token.encode()!r}")

    monkeypatch.setattr(
        auth_service.settings, "google_client_id", "client.apps.googleusercontent.com"
    )
    monkeypatch.setattr(auth_service.g_id_token, "verify_oauth2_token", malformed)
    resp = await client.post("/api/v1/auth/google", json={"id_token": token})
    assert resp.status_code == 401, resp.text
    assert resp.json()["detail"]["message"] == "Google sign-in couldn't be verified. Try again."
    assert token not in resp.text


async def test_a_wrong_issuer_is_a_401(client, monkeypatch) -> None:
    """A plain GoogleAuthError (not a network failure) is the token's fault."""
    from google.auth.exceptions import GoogleAuthError

    def wrong_issuer(*a, **k):  # noqa: ANN002, ANN003, ANN202
        raise GoogleAuthError("Wrong issuer")

    monkeypatch.setattr(
        auth_service.settings, "google_client_id", "client.apps.googleusercontent.com"
    )
    monkeypatch.setattr(auth_service.g_id_token, "verify_oauth2_token", wrong_issuer)
    resp = await client.post("/api/v1/auth/google", json={"id_token": "x" * 40})
    assert resp.status_code == 401


def test_rotated_keys_refetch_the_certs_once(monkeypatch) -> None:
    """A token signed with a key the cached certs don't have: the certs are
    dropped and verification tried once more before the token is refused."""
    calls: list[int] = []
    forgotten: list[bool] = []

    def verify(token, request, audience, clock_skew_in_seconds=0):  # noqa: ANN001, ANN202
        calls.append(clock_skew_in_seconds)
        if len(calls) == 1:
            raise ValueError("Certificate for key id abc not found.")
        return {"iss": "accounts.google.com", "email": "a@example.com", "email_verified": True}

    monkeypatch.setattr(
        auth_service.settings, "google_client_id", "client.apps.googleusercontent.com"
    )
    monkeypatch.setattr(auth_service.g_id_token, "verify_oauth2_token", verify)
    monkeypatch.setattr(
        auth_service._google_request, "forget_certs", lambda: forgotten.append(True)
    )
    info = auth_service._verify_google_id_token("x" * 40)
    assert info["email"] == "a@example.com"
    assert forgotten == [True]
    assert calls == [auth_service.GOOGLE_CLOCK_SKEW_S] * 2


def test_a_200_that_isnt_json_is_not_kept(monkeypatch) -> None:
    """A proxy's or an incident's 200 page isn't cached as the certs: it
    reads as Google being unreachable, and the next sign-in asks again."""
    from google.auth.exceptions import TransportError

    calls: list[str] = []

    def fake(self, url, method="GET", body=None, headers=None, timeout=None, **kwargs):  # noqa: ANN001, ANN003, ANN202
        calls.append(url)
        return SimpleNamespace(status=200, data=b"<html>maintenance</html>", headers={})

    monkeypatch.setattr(auth_service.g_requests.Request, "__call__", fake)
    request = auth_service._GoogleRequest()
    for _ in range(2):
        with pytest.raises(TransportError):
            request("https://www.googleapis.com/oauth2/v1/certs")
    assert len(calls) == 2
