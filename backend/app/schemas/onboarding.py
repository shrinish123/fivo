from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class OnboardingCompleteRequest(BaseModel):
    """All fields optional — user can skip any step. Currency change is only
    honored if the user has no transactions yet (enforced server-side)."""

    preferred_currency: str | None = Field(default=None, max_length=3)
    opening_balance: Decimal | None = Field(default=None, ge=0, max_digits=15, decimal_places=2)
    monthly_budget_amount: Decimal | None = Field(
        default=None, gt=0, max_digits=15, decimal_places=2
    )
    monthly_budget_start_date: date | None = None


class BudgetOverallProgressResponse(BaseModel):
    has_budget: bool
    amount: float = 0
    spent: float = 0
    remaining: float = 0
    utilization_pct: float = 0
    currency: str
    period: str = "monthly"
