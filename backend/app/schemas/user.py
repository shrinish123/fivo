import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    preferred_currency: str = Field(default="INR", max_length=3)


class UserUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    # preferred_currency is intentionally NOT updatable yet. Changing it
    # without multi-currency support (FX rates, historical conversions) makes
    # existing transactions / account balance inconsistent. Re-introduce when
    # multi-currency ships — see memory/project_multi_currency_deferred.md.
    timezone: str | None = Field(default=None, max_length=50)
    avatar_url: str | None = None


class UserResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    email: str
    first_name: str
    last_name: str
    full_name: str
    tier: str
    preferred_currency: str
    timezone: str
    avatar_url: str | None
    is_active: bool
    onboarded_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse


class RefreshRequest(BaseModel):
    refresh_token: str
