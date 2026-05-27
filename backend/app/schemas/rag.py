import uuid

from pydantic import BaseModel


class RagHit(BaseModel):
    transaction_id: uuid.UUID
    distance: float
    text: str
    merchant: str
    amount: float
    category: str | None
    transaction_type: str
    occurred_at: str


class RagSearchResponse(BaseModel):
    query: str
    hits: list[RagHit]


class RagReindexResponse(BaseModel):
    indexed: int
    mode: str  # "sync" | "queued"
