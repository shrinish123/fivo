import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

LoanKind = Literal["loan", "credit_card"]
LoanFrequency = Literal["weekly", "fortnightly", "monthly"]
# overdue · due_today · due_soon (within 3 days) · upcoming · closed
LoanStatus = Literal["overdue", "due_today", "due_soon", "upcoming", "closed"]


class LoanCreate(BaseModel):
    kind: LoanKind = "loan"
    name: str = Field(min_length=1, max_length=100)
    lender_name: str | None = Field(default=None, max_length=100)
    amount_due: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    min_due: Decimal | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)
    frequency: LoanFrequency = "monthly"
    next_due_date: date
    outstanding: Decimal | None = Field(default=None, ge=0, max_digits=15, decimal_places=2)
    installments_left: int | None = Field(default=None, ge=1, le=600)
    remind: bool = False


class LoanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    lender_name: str | None = Field(default=None, max_length=100)
    amount_due: Decimal | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)
    min_due: Decimal | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)
    frequency: LoanFrequency | None = None
    next_due_date: date | None = None
    outstanding: Decimal | None = Field(default=None, ge=0, max_digits=15, decimal_places=2)
    installments_left: int | None = Field(default=None, ge=1, le=600)
    remind: bool | None = None
    is_active: bool | None = None


class LoanPay(BaseModel):
    """Pay the next installment. Defaults: the full amount due, today."""

    amount: Decimal | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)
    paid_on: date | None = None


class LoanPaymentResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    loan_id: uuid.UUID
    due_date: date
    amount: Decimal
    paid_on: date
    source: str
    transaction_id: uuid.UUID | None


class LoanPromiseResponse(BaseModel):
    model_config = {"from_attributes": True}

    intent: Literal["will_pay", "partial", "cannot"]
    amount: Decimal | None
    pay_by: date | None
    reason: str | None
    created_at: datetime


class LoanResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    kind: LoanKind
    name: str
    lender_name: str | None
    amount_due: Decimal
    min_due: Decimal | None
    frequency: LoanFrequency
    next_due_date: date
    outstanding: Decimal | None
    installments_left: int | None
    remind: bool
    is_active: bool
    status: LoanStatus
    # Days until next_due_date; negative when overdue.
    days_until_due: int
    last_payment: LoanPaymentResponse | None = None
    # What they said on a call about the current installment, if anything.
    promise: LoanPromiseResponse | None = None
    created_at: datetime
    updated_at: datetime
