from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.exceptions import AppException, ValidationError
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.voice import VoiceRecordListResponse, VoiceTranscriptionResponse
from app.services import ai_service, voice_command_service, voice_service

router = APIRouter(prefix="/voice", tags=["voice"])

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # 25 MB — matches Groq Whisper limit


class VoiceCommandResponse(BaseModel):
    transcription: VoiceTranscriptionResponse
    intent: str
    slots: dict[str, Any]
    transaction: dict[str, Any] | None = None
    # Set when the voice command spelled out a cadence ("monthly 200 Netflix").
    # Carries the newly-created recurring rule; the first occurrence is also
    # logged as a normal Transaction (linked via recurring_transaction_id).
    recurring: dict[str, Any] | None = None
    # Currency the transaction is stored in (the account's currency). Always
    # equals the account currency — multi-currency support is deferred.
    currency: str | None = None
    error: str | None = None


@router.post("/transcribe", response_model=VoiceTranscriptionResponse, status_code=201)
async def transcribe(
    audio: UploadFile = File(..., description="Audio file (webm/ogg/mp3/wav/m4a/flac)"),
    language: str | None = Form(default=None, description="BCP-47 language hint, e.g. 'en'"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceTranscriptionResponse:
    data = await audio.read()
    if not data:
        raise ValidationError("Empty audio upload")
    if len(data) > MAX_AUDIO_BYTES:
        raise ValidationError("Audio file exceeds 25 MB limit")

    try:
        return await voice_service.transcribe_and_persist(
            session,
            user.id,
            data,
            content_type=audio.content_type or "audio/webm",
            language=language,
        )
    except ai_service.AIServiceError as exc:
        raise AppException(
            status_code=503,
            code="TRANSCRIPTION_UNAVAILABLE",
            message=f"Speech-to-text service is temporarily unavailable. Try again. ({exc})",
        ) from exc


@router.post("/command", response_model=VoiceCommandResponse, status_code=201)
async def transcribe_and_act(
    audio: UploadFile = File(..., description="Audio file"),
    language: str | None = Form(default=None),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceCommandResponse:
    """Single-shot voice command: transcribe → parse intent → execute.

    On `add_transaction` intent with a parseable amount, this creates a real
    transaction (auto-embedded via the service layer) so the dashboard
    refreshes pick it up immediately."""
    data = await audio.read()
    if not data:
        raise ValidationError("Empty audio upload")
    if len(data) > MAX_AUDIO_BYTES:
        raise ValidationError("Audio file exceeds 25 MB limit")

    try:
        transcription = await voice_service.transcribe_and_persist(
            session,
            user.id,
            data,
            content_type=audio.content_type or "audio/webm",
            language=language,
        )
    except ai_service.AIServiceError as exc:
        raise AppException(
            status_code=503,
            code="TRANSCRIPTION_UNAVAILABLE",
            message=f"Speech-to-text service is temporarily unavailable. Try again. ({exc})",
        ) from exc

    result = await voice_command_service.execute_command(
        session,
        user.id,
        transcription.transcript,
        user_default_currency=user.preferred_currency,
    )

    return VoiceCommandResponse(
        transcription=transcription,
        intent=result.get("intent", "unknown"),
        slots=result.get("slots", {}),
        transaction=result.get("transaction"),
        recurring=result.get("recurring"),
        currency=result.get("currency"),
        error=result.get("error"),
    )


@router.get("/records", response_model=VoiceRecordListResponse)
async def list_records(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceRecordListResponse:
    records = await voice_service.list_records(session, user.id)
    return VoiceRecordListResponse(records=records)
