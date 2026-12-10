import uuid
from datetime import date, datetime

from pydantic import BaseModel


class MonthlySummaryResponse(BaseModel):
    month: str  # "YYYY-MM"
    income: float
    expense: float
    net: float
    transaction_count: int


class DailySpendResponse(BaseModel):
    """A month's spending day by day beside the month before it: the
    dashboard's pace chart and month strip."""

    month: str  # "YYYY-MM"
    # The user's today when it falls in this month, else None.
    today: date | None
    # Completed expenses per day, index 0 is the 1st. Counted like the
    # other analytics: a spread-out purchase by its share, on the 1st of
    # each month it covers.
    spend: list[float]
    previous_month: str
    previous_spend: list[float]
    # Days with something logged: a transaction or a finished daily call
    # (the streak's rule).
    logged: list[bool]
    # The overall monthly budget for this month, if there is one.
    budget: float | None
    # When there's none this month but one is set to start later, its first day.
    budget_starts_on: date | None
    # The currency to show these amounts in: the primary account's.
    currency: str


class CategoryBreakdownItem(BaseModel):
    category_id: uuid.UUID | None
    category_name: str
    amount: float
    percentage: float
    # True for the one row that sums every category past the limit. It is
    # not a category and is not ranked with them: it can be bigger than
    # the rows above it.
    is_rest: bool = False
    # How many categories this row holds (1 for a real category).
    categories: int = 1


class CategoryBreakdownResponse(BaseModel):
    date_from: str  # "YYYY-MM-DD"
    date_to: str
    transaction_type: str
    total: float
    items: list[CategoryBreakdownItem]


class TrendPoint(BaseModel):
    month: str  # "YYYY-MM"
    income: float
    expense: float
    net: float


class TrendResponse(BaseModel):
    months: list[TrendPoint]


class BudgetVsActualItem(BaseModel):
    budget_id: uuid.UUID
    # Null = the user's overall (cross-category) budget, rendered as "Overall".
    category_id: uuid.UUID | None = None
    category_name: str
    budgeted: float
    actual: float
    remaining: float
    utilization_pct: float


class BudgetVsActualResponse(BaseModel):
    month: str  # "YYYY-MM"
    items: list[BudgetVsActualItem]


class BudgetContributionItem(BaseModel):
    """One slice that contributes to a budget bar.

    For a non-distributed txn this represents the full amount in its
    occurred-at month. For a distributed txn it's the allocation amount
    for the requested month; `source_amount` shows the underlying truth
    so the UI can render "X of Y · distributed across N months".
    """

    transaction_id: uuid.UUID
    merchant_name: str
    occurred_at: datetime
    # Slice contributing to the queried month (== source_amount for
    # non-distributed txns).
    contribution: float
    # Full transaction amount (only useful when is_distributed).
    source_amount: float
    is_distributed: bool
    distribution_months: int | None = None
    distribution_start_month: date | None = None
    distribution_end_month: date | None = None


class BudgetContributionsResponse(BaseModel):
    month: str  # "YYYY-MM"
    category_id: uuid.UUID | None
    category_name: str
    total: float
    items: list[BudgetContributionItem]
