import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field

from app.schemas.category import CategoryResponse
from app.schemas.transaction import PaymentMethod, TransactionType


class RecurrenceFrequency(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class RecurringCreate(BaseModel):
    account_id: uuid.UUID | None = None  # defaults to primary if omitted
    merchant_name: str = Field(min_length=1, max_length=200)
    category_id: uuid.UUID | None = None
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    transaction_type: TransactionType = TransactionType.EXPENSE
    payment_method: PaymentMethod = PaymentMethod.CARD
    description: str | None = None
    frequency: RecurrenceFrequency
    interval: int = Field(default=1, ge=1, le=365)
    # Required. Caller decides when the rule first fires. <= today inline-
    # materializes the first occurrence in the same request; > today defers
    # until materialize_due picks it up on or after that date.
    start_date: date
    end_date: date | None = None


class RecurringUpdate(BaseModel):
    merchant_name: str | None = Field(default=None, min_length=1, max_length=200)
    category_id: uuid.UUID | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)
    transaction_type: TransactionType | None = None
    payment_method: PaymentMethod | None = None
    description: str | None = None
    frequency: RecurrenceFrequency | None = None
    interval: int | None = Field(default=None, ge=1, le=365)
    end_date: date | None = None
    is_active: bool | None = None


class RecurringResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    user_id: uuid.UUID
    account_id: uuid.UUID
    category: CategoryResponse | None = None
    merchant_name: str
    amount: Decimal
    transaction_type: str
    payment_method: str
    description: str | None
    frequency: str
    interval: int
    start_date: date
    end_date: date | None
    next_run_date: date
    last_run_date: date | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
