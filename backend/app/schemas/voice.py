import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.recurring import RecurrenceFrequency, RecurringResponse
from app.schemas.transaction import PaymentMethod, TransactionResponse, TransactionType


class VoiceTranscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transcript: str
    language: str | None = None
    duration_seconds: int | None = None
    audio_url: str | None = None
    status: str
    created_at: datetime


class VoiceRecordListResponse(BaseModel):
    records: list[VoiceTranscriptionResponse]


# --- Voice command parse + commit ----------------------------------------
#
# The voice command flow is parse-then-commit. /command/parse runs the
# intent extractor over text/audio/file and returns a Draft — NOTHING is
# written to the DB. The client edits the Draft in the review modal, then
# POSTs to /commit which writes the transaction (and optional recurring
# rule) atomically.
#
# This split exists so a) the user can discard without us cleaning up
# orphan rows, and b) toggling recurring on/off in the modal doesn't
# create duplicate transactions (the historical bug). The modal is
# editing local state, not live DB rows.


class VoiceCommandRecurrence(BaseModel):
    frequency: RecurrenceFrequency
    interval: int = Field(default=1, ge=1, le=365)
    # Required at commit time. Caller decides when the rule first fires.
    # In the parse response, server populates this with today as a
    # sensible default; the modal can override.
    start_date: date


class VoiceCommandDraft(BaseModel):
    """The structured intent extracted from a voice/text/file input,
    fully resolved (account_id, category_id) but NOT persisted. The
    modal mutates this locally and sends it back to /commit."""

    account_id: uuid.UUID
    category_id: uuid.UUID | None = None
    merchant_name: str = Field(min_length=1, max_length=200)
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    transaction_type: TransactionType
    payment_method: PaymentMethod = PaymentMethod.CARD
    description: str | None = None
    occurred_at: datetime
    recurrence: VoiceCommandRecurrence | None = None


class VoiceParseResponse(BaseModel):
    """Response from /voice/command/parse. Nothing was written to the DB
    when this is returned — the draft is purely a proposal.

    Hybrid routing: when intent == 'agent_handoff', the caller should
    navigate to the agent screen, attach to `agent_session_id`, and
    auto-send `transcript` as the next user turn. This branch fires when
    the simple voice parser is too uncertain (intent='unknown' or
    confidence < 0.55) — the agent handles the long tail.
    """

    intent: str  # "add_transaction" | "query" | "unknown" | "agent_handoff"
    confidence: float | None = None
    agent_session_id: uuid.UUID | None = None
    draft: VoiceCommandDraft | None = None
    # The text the parser saw. For text input this echoes the request;
    # for audio it's the STT output; for image/PDF it's the extracted
    # description (used as the txn's description by default).
    transcript: str
    currency: str
    error: str | None = None


class VoiceCommitRequest(BaseModel):
    """Body of POST /voice/commit — the final edited draft. The server
    writes transaction (and optionally rule) in a single DB transaction."""

    draft: VoiceCommandDraft


class VoiceCommitResponse(BaseModel):
    """Response from /voice/commit — the persisted records, ready for
    the client to display + cache."""

    transaction: TransactionResponse
    recurring: RecurringResponse | None = None
