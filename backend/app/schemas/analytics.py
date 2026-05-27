import uuid

from pydantic import BaseModel


class MonthlySummaryResponse(BaseModel):
    month: str  # "YYYY-MM"
    income: float
    expense: float
    net: float
    transaction_count: int


class CategoryBreakdownItem(BaseModel):
    category_id: uuid.UUID | None
    category_name: str
    amount: float
    percentage: float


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
    category_id: uuid.UUID
    category_name: str
    budgeted: float
    actual: float
    remaining: float
    utilization_pct: float


class BudgetVsActualResponse(BaseModel):
    month: str  # "YYYY-MM"
    items: list[BudgetVsActualItem]
