import logging
import secrets
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import AppException, ConflictError, UnauthorizedError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.account import Account
from app.models.user import User
from app.schemas.user import TokenResponse, UserCreate, UserResponse

logger = logging.getLogger(__name__)

# What a user's timezone is until a device says otherwise (the column's default).
DEFAULT_TIMEZONE = "UTC"


async def signup(session: AsyncSession, data: UserCreate) -> TokenResponse:
    existing = await session.execute(select(User).where(User.email == data.email))
    if existing.scalar_one_or_none():
        raise ConflictError(f"User with email '{data.email}' already exists")

    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        first_name=data.first_name,
        last_name=data.last_name,
        preferred_currency=data.preferred_currency,
        timezone=data.timezone or DEFAULT_TIMEZONE,
    )
    session.add(user)
    await session.flush()

    # Auto-create a primary account so the user can log transactions (voice or
    # otherwise) without an explicit setup step. Currency follows the user's
    # preferred_currency at signup time — onboarding can still switch this
    # before the user has any transactions.
    session.add(
        Account(
            user_id=user.id,
            name="Cash",
            account_type="wallet",
            currency=user.preferred_currency,
            balance=Decimal("0.00"),
            is_primary=True,
            is_active=True,
        )
    )
    await session.flush()

    return _build_token_response(user)


async def _take_device_timezone(session: AsyncSession, user: User, timezone: str | None) -> None:
    """An account still on the default counts its days in UTC. Accounts
    made before sign-up recorded a timezone are all like that, so the
    first sign-in that says where the device is settles it. A timezone
    chosen in Settings is left alone (unless it was UTC itself, which
    can't be told from the default)."""
    if timezone and user.timezone == DEFAULT_TIMEZONE and timezone != DEFAULT_TIMEZONE:
        user.timezone = timezone
        await session.flush()
        await session.refresh(user)  # updated_at is set by the database


async def login(
    session: AsyncSession, email: str, password: str, timezone: str | None = None
) -> TokenResponse:
    result = await session.execute(
        select(User).where(User.email == email, User.is_active.is_(True))
    )
    user = result.scalar_one_or_none()

    if not user or not verify_password(password, user.password_hash):
        raise UnauthorizedError("Invalid email or password")

    await _take_device_timezone(session, user, timezone)
    return _build_token_response(user)


async def refresh_tokens(session: AsyncSession, refresh_token: str) -> TokenResponse:
    try:
        payload = decode_token(refresh_token)
    except Exception:
        raise UnauthorizedError("Invalid refresh token") from None

    if payload.get("type") != "refresh":
        raise UnauthorizedError("Invalid token type")

    user_id = payload.get("sub")
    result = await session.execute(
        select(User).where(User.id == uuid.UUID(user_id), User.is_active.is_(True))
    )
    user = result.scalar_one_or_none()

    if not user:
        raise UnauthorizedError("User not found or inactive")

    return _build_token_response(user)


def _build_token_response(user: User) -> TokenResponse:
    access_token = create_access_token(subject=str(user.id))
    refresh_token = create_refresh_token(subject=str(user.id))

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserResponse.model_validate(user),
    )


def _verify_google_id_token(id_token_str: str) -> dict[str, Any]:
    """Verify a Google ID token and return its claims dict.

    Validates the signature against Google's JWKS, checks audience matches
    our configured client ID, and ensures the issuer is google. Returns the
    decoded claims on success; raises AppException on any failure."""
    if not settings.google_client_id:
        raise AppException(
            status_code=503,
            code="GOOGLE_AUTH_DISABLED",
            message="Google sign-in is not configured on this server.",
        )
    try:
        # Import here so the dep is only required when this code path runs.
        from google.auth.transport import requests as g_requests
        from google.oauth2 import id_token as g_id_token

        # google-auth ships no annotations for this call, so pin the shape
        # here rather than letting Any leak into the return type.
        info: dict[str, Any] = g_id_token.verify_oauth2_token(  # type: ignore[no-untyped-call]
            id_token_str,
            g_requests.Request(),
            settings.google_client_id,
        )
    except ValueError as exc:
        # Surface the actual reason in logs — the response body is JSON-only
        # and doesn't reach Render's stdout where we'd see it.
        logger.warning("google id_token verify failed: %s", exc)
        raise UnauthorizedError(f"Invalid Google token: {exc}") from None

    # google.oauth2 already checks aud, exp, iat, and signature; just sanity
    # check the issuer to be safe.
    if info.get("iss") not in (
        "accounts.google.com",
        "https://accounts.google.com",
    ):
        raise UnauthorizedError("Unexpected Google token issuer.")
    if not info.get("email") or not info.get("email_verified", False):
        raise UnauthorizedError("Google account email is not verified.")
    return info


async def google_signin(
    session: AsyncSession, id_token_str: str, timezone: str | None = None
) -> TokenResponse:
    """Exchange a Google ID token for our access + refresh tokens.

    Matches by email — if a user with this email exists, we link silently
    and return tokens. Otherwise we create the user (+ default account)
    using the Google profile. New users get `onboarded_at=null` so they go
    through the same onboarding modal as email-signup users."""
    info = _verify_google_id_token(id_token_str)
    email = info["email"]
    given = info.get("given_name") or ""
    family = info.get("family_name") or ""
    if not given and not family:
        # Derive a sensible split from the full name if Google didn't send
        # the structured names.
        full = (info.get("name") or email.split("@")[0]).strip()
        parts = full.split(" ", 1)
        given = parts[0]
        family = parts[1] if len(parts) > 1 else "—"

    existing = (
        await session.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()
    if existing:
        if not existing.is_active:
            raise UnauthorizedError("Account is deactivated.")
        await _take_device_timezone(session, existing, timezone)
        return _build_token_response(existing)

    # First-time Google user: create a fresh user with a random password
    # (Google sign-in stays the auth path; the password field is never used
    # but the column is NOT NULL).
    user = User(
        email=email,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        first_name=given,
        last_name=family or "—",
        preferred_currency="INR",
        timezone=timezone or DEFAULT_TIMEZONE,
    )
    session.add(user)
    await session.flush()
    session.add(
        Account(
            user_id=user.id,
            name="Cash",
            account_type="wallet",
            currency=user.preferred_currency,
            balance=Decimal("0.00"),
            is_primary=True,
            is_active=True,
        )
    )
    await session.flush()
    return _build_token_response(user)
