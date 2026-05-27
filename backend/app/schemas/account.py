import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field


class AccountType(StrEnum):
    BANK = "bank"
    CREDIT_CARD = "credit_card"
    DEBIT_CARD = "debit_card"
    SAVINGS = "savings"
    WALLET = "wallet"
    INVESTMENT = "investment"


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    account_type: AccountType
    bank_name: str | None = Field(default=None, max_length=100)
    mask_last4: str | None = Field(default=None, max_length=4)
    currency: str = Field(default="USD", max_length=3)
    balance: Decimal = Field(default=Decimal("0.00"), ge=-999_999_999_999)
    is_primary: bool = False


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    bank_name: str | None = None
    mask_last4: str | None = Field(default=None, max_length=4)
    balance: Decimal | None = None
    is_primary: bool | None = None


class AccountResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    account_type: str
    bank_name: str | None
    mask_last4: str | None
    currency: str
    balance: Decimal
    is_primary: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AccountSummaryResponse(BaseModel):
    total_balance: Decimal
    total_accounts: int
    currency: str
    accounts: list[AccountResponse]
    change_percentage: Decimal | None = None
