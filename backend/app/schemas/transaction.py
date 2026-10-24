import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field

from app.schemas.category import CategoryResponse
from app.schemas.common import PaginatedResponse


class TransactionType(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"


class PaymentMethod(StrEnum):
    UPI = "upi"
    CARD = "card"
    BANK_TRANSFER = "bank_transfer"
    CASH = "cash"
    WALLET = "wallet"


class TransactionStatus(StrEnum):
    COMPLETED = "completed"
    PENDING = "pending"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TransactionCreate(BaseModel):
    account_id: uuid.UUID
    merchant_name: str = Field(min_length=1, max_length=200)
    category_id: uuid.UUID | None = None
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    transaction_type: TransactionType
    payment_method: PaymentMethod = PaymentMethod.CARD
    description: str | None = None
    notes: str | None = None
    tags: list[str] | None = None
    occurred_at: datetime | None = None


class TransactionUpdate(BaseModel):
    merchant_name: str | None = Field(default=None, min_length=1, max_length=200)
    category_id: uuid.UUID | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)
    transaction_type: TransactionType | None = None
    payment_method: PaymentMethod | None = None
    description: str | None = None
    status: TransactionStatus | None = None
    notes: str | None = None
    tags: list[str] | None = None


class TransactionAllocationItem(BaseModel):
    """One monthly slice of a distributed transaction."""

    model_config = {"from_attributes": True}

    id: uuid.UUID
    period_start: date
    period_end: date
    amount: Decimal
    # Set by the service layer, not stored: True if the slice's period is
    # entirely after today's date. Lets the UI dim/badge future projections.
    is_projected: bool = False


class TransactionDistributionResponse(BaseModel):
    """Summary view of how a transaction is distributed."""

    months: int
    start_month: date
    end_month: date
    allocations: list[TransactionAllocationItem]


class TransactionDistributionRequest(BaseModel):
    """Even-split distribution. start_month is normalized to the first of
    the month; months covers start_month and the next (months - 1)
    consecutive months."""

    start_month: date  # any day in the start month; service normalizes
    months: int = Field(ge=1, le=120)


class TransactionResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    user_id: uuid.UUID
    account_id: uuid.UUID
    category: CategoryResponse | None
    merchant_name: str
    amount: Decimal
    transaction_type: str
    payment_method: str
    description: str | None
    status: str
    notes: str | None
    tags: list[str] | None
    receipt_url: str | None
    occurred_at: datetime
    recurring_transaction_id: uuid.UUID | None = None
    # Set when this transaction was saved during a phone call.
    voice_call_id: uuid.UUID | None = None
    distribution: TransactionDistributionResponse | None = None
    created_at: datetime
    updated_at: datetime


class TransactionGroup(BaseModel):
    date: date
    label: str
    transactions: list[TransactionResponse]


class TransactionListResponse(BaseModel):
    groups: list[TransactionGroup]
    pagination: PaginatedResponse
