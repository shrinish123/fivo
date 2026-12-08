import re
import uuid
from datetime import datetime, time
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

# Languages the Bolna call agent is configured for (bolna/sync_agent.py).
# Adding one without adding it to the agent's language config makes Bolna
# 400 the call.
from app.agent.languages import CallLanguage
from app.core import local_time


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    preferred_currency: str = Field(default="INR", max_length=3)
    # The device's timezone, sent by the app at sign-up. Days and months
    # are counted in it, so without it everything is filed by UTC's day.
    timezone: str | None = Field(default=None, max_length=50)

    @field_validator("timezone")
    @classmethod
    def _unknown_zone_is_no_zone(cls, v: str | None) -> str | None:
        # A device can report a name this server doesn't know. That must
        # not block sign-up; the user can pick one in Settings.
        return v if v and local_time.is_known(v) else None


class UserUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    # preferred_currency is intentionally NOT updatable yet. Changing it
    # without multi-currency support (FX rates, historical conversions) makes
    # existing transactions / account balance inconsistent. Re-introduce when
    # multi-currency ships — see memory/project_multi_currency_deferred.md.
    timezone: str | None = Field(default=None, max_length=50)
    avatar_url: str | None = None
    phone_number: str | None = Field(
        default=None,
        description="E.164, e.g. +919876543210. The number the daily call rings.",
    )
    call_language: CallLanguage | None = None
    daily_call_enabled: bool | None = None
    daily_call_time: time | None = Field(
        default=None, description="Local time (user's timezone) for the daily call."
    )
    daily_call_days: int | None = Field(
        default=None, ge=1, le=127, description="Weekday bitmask, bit 0 = Monday; 127 = every day"
    )
    call_goal_updates: bool | None = None
    call_budget_alerts: bool | None = None
    call_budget_edits: bool | None = None
    call_stats_enabled: bool | None = None
    streaks_enabled: bool | None = None
    call_retry_enabled: bool | None = None
    call_retry_minutes: Literal[15, 30, 60] | None = Field(
        default=None, description="Minutes after an unanswered call to ring again"
    )
    weekly_review_enabled: bool | None = None
    weekly_review_day: int | None = Field(default=None, ge=0, le=6, description="0 = Monday")
    weekly_review_time: time | None = Field(
        default=None, description="Local time for the weekly review call (default 19:00)."
    )

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str | None) -> str | None:
        # Days are counted in this zone, in Python and in SQL; a name the
        # database doesn't know would fail every total.
        if value is not None and not local_time.is_known(value):
            raise ValueError("Unknown timezone. Use a name like Asia/Kolkata.")
        return value

    @field_validator("phone_number")
    @classmethod
    def _e164(cls, value: str | None) -> str | None:
        # People type "+91 98765-43210"; Bolna needs "+919876543210".
        if value is None:
            return None
        cleaned = re.sub(r"[\s\-().]", "", value)
        if not _E164.match(cleaned):
            raise ValueError("Use international format with country code, e.g. +919876543210")
        return cleaned


_E164 = re.compile(r"^\+[1-9]\d{6,14}$")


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
    phone_number: str | None = None
    call_language: str = "en"
    daily_call_enabled: bool = False
    daily_call_time: time | None = None
    daily_call_days: int = 127
    call_goal_updates: bool = True
    call_budget_alerts: bool = True
    call_budget_edits: bool = False
    call_stats_enabled: bool = False
    streaks_enabled: bool = True
    call_retry_enabled: bool = False
    call_retry_minutes: int = 30
    weekly_review_enabled: bool = False
    weekly_review_day: int = 6
    weekly_review_time: time | None = None
    is_demo: bool = False
    # Set on a lender's staff accounts (the lender board).
    lender_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    # The device's timezone. An account still on the default (UTC) takes it.
    timezone: str | None = Field(default=None, max_length=50)

    @field_validator("timezone")
    @classmethod
    def _unknown_zone_is_no_zone(cls, v: str | None) -> str | None:
        return v if v and local_time.is_known(v) else None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse


class RefreshRequest(BaseModel):
    refresh_token: str
