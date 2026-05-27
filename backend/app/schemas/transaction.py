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
    balance_after: Decimal | None
    status: str
    notes: str | None
    tags: list[str] | None
    receipt_url: str | None
    occurred_at: datetime
    recurring_transaction_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class TransactionGroup(BaseModel):
    date: date
    label: str
    transactions: list[TransactionResponse]


class TransactionListResponse(BaseModel):
    groups: list[TransactionGroup]
    pagination: PaginatedResponse
