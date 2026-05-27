"""Smoke tests for auth + scaffolding sanity."""

from __future__ import annotations

import uuid


async def test_health(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


async def test_signup_login_me_round_trip(client):
    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    signup = await client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "Sup3rSecret!",
            "first_name": "Smoke",
            "last_name": "Tester",
        },
    )
    assert signup.status_code == 201, signup.text
    body = signup.json()
    assert body["user"]["email"] == email
    assert body["access_token"]

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Sup3rSecret!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me.status_code == 200
    assert me.json()["email"] == email


async def test_me_requires_auth(client):
    resp = await client.get("/api/v1/users/me")
    assert resp.status_code in (401, 422)


async def test_google_signin_disabled_without_client_id(client, monkeypatch):
    """When GOOGLE_CLIENT_ID is unset, /auth/google returns a clean 503
    instead of crashing the import path."""
    from app.services import auth_service

    monkeypatch.setattr(auth_service.settings, "google_client_id", "")
    resp = await client.post(
        "/api/v1/auth/google", json={"id_token": "fake-token-too-short"}
    )
    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "GOOGLE_AUTH_DISABLED"


async def test_google_signin_creates_new_user_from_verified_token(
    client, monkeypatch
):
    """First Google sign-in: no existing user with this email → creates the
    user + default account and returns tokens."""
    from app.services import auth_service

    monkeypatch.setattr(
        auth_service.settings, "google_client_id", "test-client-id"
    )

    def fake_verify(token: str) -> dict:
        # Pretend Google verified this token and gave us back claims
        return {
            "iss": "https://accounts.google.com",
            "email": "new-google-user@example.com",
            "email_verified": True,
            "given_name": "Asha",
            "family_name": "Rao",
        }

    monkeypatch.setattr(auth_service, "_verify_google_id_token", fake_verify)

    resp = await client.post(
        "/api/v1/auth/google", json={"id_token": "any-token-since-mocked"}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["user"]["email"] == "new-google-user@example.com"
    assert body["user"]["first_name"] == "Asha"
    assert body["user"]["onboarded_at"] is None  # onboarding modal still runs


async def test_google_signin_links_to_existing_email(client, monkeypatch):
    """Existing email-signup user → Google sign-in just returns their tokens
    (no duplicate account, no password reset)."""
    from app.services import auth_service

    # Create a regular email-signup user first
    signup = await client.post(
        "/api/v1/auth/signup",
        json={
            "email": "linked@example.com",
            "password": "Sup3rSecret!",
            "first_name": "Old",
            "last_name": "User",
        },
    )
    assert signup.status_code == 201
    user_id_before = signup.json()["user"]["id"]

    monkeypatch.setattr(
        auth_service.settings, "google_client_id", "test-client-id"
    )

    def fake_verify(token: str) -> dict:
        return {
            "iss": "https://accounts.google.com",
            "email": "linked@example.com",
            "email_verified": True,
            "given_name": "Old",
            "family_name": "User",
        }

    monkeypatch.setattr(auth_service, "_verify_google_id_token", fake_verify)

    resp = await client.post(
        "/api/v1/auth/google", json={"id_token": "any-token-since-mocked"}
    )
    assert resp.status_code == 200
    # Same user, no duplicate created
    assert resp.json()["user"]["id"] == user_id_before


async def test_google_signin_rejects_unverified_email(client, monkeypatch):
    """Google can return tokens for unverified email accounts; refuse those
    since email is our matching key."""
    from app.services import auth_service

    monkeypatch.setattr(
        auth_service.settings, "google_client_id", "test-client-id"
    )

    def fake_verify(token: str) -> dict:
        # google.oauth2 won't ever raise on email_verified=False, but our
        # wrapper does. Simulate that path: the function raises before
        # returning when email_verified is false.
        from app.core.exceptions import UnauthorizedError

        raise UnauthorizedError("Google account email is not verified.")

    monkeypatch.setattr(auth_service, "_verify_google_id_token", fake_verify)

    resp = await client.post(
        "/api/v1/auth/google", json={"id_token": "any-token-since-mocked"}
    )
    assert resp.status_code == 401
