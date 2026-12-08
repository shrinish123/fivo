from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import local_time
from app.core.database import get_session
from app.schemas.user import (
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserCreate,
)
from app.services import auth_service, demo_service


class GoogleSignInRequest(BaseModel):
    id_token: str = Field(min_length=10, max_length=4096)
    # The device's timezone, used when this sign-in creates the account.
    timezone: str | None = Field(default=None, max_length=50)

    @field_validator("timezone")
    @classmethod
    def _unknown_zone_is_no_zone(cls, v: str | None) -> str | None:
        return v if v and local_time.is_known(v) else None


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=TokenResponse, status_code=201)
async def signup(
    data: UserCreate,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    return await auth_service.signup(session, data)


@router.post("/demo", response_model=TokenResponse, status_code=201)
async def start_demo(session: AsyncSession = Depends(get_session)) -> TokenResponse:
    """A seeded sandbox account, no signup: "Try Fivo" on the landing page."""
    return await demo_service.create_demo(session)


@router.post("/demo-lender", response_model=TokenResponse, status_code=201)
async def start_demo_lender(session: AsyncSession = Depends(get_session)) -> TokenResponse:
    """ "Try the lender view": a loan officer on a demo branch, no signup."""
    if not settings.lender_demo_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    return await demo_service.create_demo_lender(session)


@router.post("/login", response_model=TokenResponse)
async def login(
    data: LoginRequest,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    return await auth_service.login(session, data.email, data.password, data.timezone)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    data: RefreshRequest,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    return await auth_service.refresh_tokens(session, data.refresh_token)


@router.post("/google", response_model=TokenResponse)
async def google_signin(
    data: GoogleSignInRequest,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    """Exchange a Google ID token (the `credential` from Google Identity
    Services) for our access + refresh tokens. Matches by email — links to
    an existing account if the email already exists, otherwise creates a
    new user that goes through the standard onboarding modal."""
    return await auth_service.google_signin(session, data.id_token, data.timezone)
