import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

INSIGHT_TYPES = (
    "spending_pattern",
    "savings_opportunity",
    "yield_opportunity",
    "subscription_optimization",
    "budget_alert",
    "trend_analysis",
)

INSIGHT_STATUSES = ("active", "dismissed", "executed")


class InsightResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    insight_type: str
    title: str
    description: str
    impact_value: float | None = None
    impact_percentage: float | None = None
    category: str | None = None
    action_type: str | None = None
    status: str
    data: dict[str, Any] | None = None
    created_at: datetime


class InsightListResponse(BaseModel):
    items: list[InsightResponse]


class InsightStatusUpdate(BaseModel):
    status: Literal["active", "dismissed", "executed"]


class InsightGenerationResponse(BaseModel):
    generated: int
    items: list[InsightResponse]


class InsightFeedResponse(BaseModel):
    items: list[InsightResponse]
    # Latest insight's age in seconds (None if no insights yet).
    age_seconds: int | None = None
    # True if a background regeneration was kicked off because the current
    # batch is stale.
    refreshing: bool = False


class GenerateInsightsRequest(BaseModel):
    month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
