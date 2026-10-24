import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field

from app.schemas.category import CategoryResponse


class BudgetPeriod(StrEnum):
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class BudgetCreate(BaseModel):
    category_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    period: BudgetPeriod = BudgetPeriod.MONTHLY
    start_date: date
    end_date: date | None = None


class BudgetUpdate(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)
    period: BudgetPeriod | None = None
    end_date: date | None = None
    is_active: bool | None = None


class BudgetResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    user_id: uuid.UUID
    # None for the overall budget (category_id NULL).
    category: CategoryResponse | None
    amount: Decimal
    period: str
    start_date: date
    end_date: date | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class BudgetWithActualResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    # None for the user's overall (cross-category) budget, which is created
    # during onboarding with category_id NULL.
    category: CategoryResponse | None
    allocated: Decimal
    actual: Decimal
    percentage_used: Decimal
    status: str  # on_track | warning | exceeded
    period: str
    remaining: Decimal


class BudgetOverviewResponse(BaseModel):
    budgets: list[BudgetWithActualResponse]
    total_allocated: Decimal
    total_spent: Decimal
    overall_percentage: Decimal
