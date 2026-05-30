from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.exceptions import AppException, ValidationError
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.voice import VoiceRecordListResponse, VoiceTranscriptionResponse
from app.services import ai_service, pdf_service, voice_command_service, voice_service

router = APIRouter(prefix="/voice", tags=["voice"])

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # 25 MB — matches Groq Whisper limit
MAX_FILE_BYTES = 15 * 1024 * 1024  # 15 MB — receipt photos and bills shouldn't exceed this

# MIME types the file-command endpoint accepts. Anything else returns 400
# rather than silently routing it through the wrong pipeline.
_IMAGE_MIMES = {"image/jpeg", "image/jpg", "image/png", "image/heic", "image/heif", "image/webp"}
_PDF_MIMES = {"application/pdf"}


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


class TextCommandRequest(BaseModel):
    text: str


@router.post("/command/text", response_model=VoiceCommandResponse, status_code=201)
async def execute_text_command(
    body: TextCommandRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceCommandResponse:
    """Text equivalent of POST /voice/command — same downstream pipeline,
    just skips the audio + STT step. Used by clients (mobile, web) when
    the user types a command instead of dictating it (crowded rooms,
    accessibility, accuracy-sensitive entries)."""
    text = (body.text or "").strip()
    if not text:
        raise ValidationError("Text command must not be empty")
    if len(text) > 4000:
        raise ValidationError("Text command exceeds 4000 character limit")

    # Persist a VoiceRecord with audio_url=None so the records timeline
    # stays unified — voice + typed entries in one list, distinguished
    # by whether audio_url is set.
    transcription = await voice_service.persist_text_command(
        session, user.id, text
    )

    result = await voice_command_service.execute_command(
        session,
        user.id,
        text,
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


@router.post("/command/file", response_model=VoiceCommandResponse, status_code=201)
async def execute_file_command(
    file: UploadFile = File(..., description="Receipt image or single-page PDF bill"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceCommandResponse:
    """File-based equivalent of /voice/command.

    Accepts a receipt image (jpg/png/heic/webp) or a single-page PDF bill,
    extracts a transaction summary via vision (for images and scanned PDFs)
    or text extraction (for text-based PDFs), then funnels through the same
    `execute_command()` pipeline as voice and text commands.
    """
    data = await file.read()
    if not data:
        raise ValidationError("Empty file upload")
    if len(data) > MAX_FILE_BYTES:
        raise ValidationError("File exceeds 15 MB limit")

    mime = (file.content_type or "").lower()
    filename = file.filename or "upload"

    # Build the synthetic transcript that execute_command will parse.
    # Image / scanned PDF paths produce structured JSON from the vision
    # model; text-based PDFs produce free text from pypdf.
    transcript = ""
    vision_payload: dict[str, object] | None = None

    try:
        if mime in _IMAGE_MIMES:
            vision_payload = await ai_service.parse_receipt_image(
                data, content_type=mime
            )
        elif mime in _PDF_MIMES:
            extracted = pdf_service.extract_text(data)
            if extracted:
                transcript = extracted
            else:
                # Scanned PDF — rasterize page 1 and send to vision.
                png_bytes = pdf_service.rasterize_first_page_png(data)
                vision_payload = await ai_service.parse_receipt_image(
                    png_bytes, content_type="image/png"
                )
        else:
            raise ValidationError(
                f"Unsupported file type '{mime}'. Use image/jpeg, image/png, image/heic, "
                f"image/webp, or application/pdf."
            )
    except ai_service.AIServiceError as exc:
        raise AppException(
            status_code=503,
            code="VISION_UNAVAILABLE",
            message=f"Receipt parser is temporarily unavailable. Try again. ({exc})",
        ) from exc

    # If vision returned an error / low-confidence result, bail with a
    # clean user-facing message rather than creating a junk transaction.
    if vision_payload:
        if vision_payload.get("error") or vision_payload.get("confidence") == "low":
            reason = str(vision_payload.get("error") or "low confidence")
            raise AppException(
                status_code=422,
                code="RECEIPT_UNREADABLE",
                message=(
                    f"Couldn't read this receipt clearly ({reason}). "
                    "Try a clearer photo or use voice / text instead."
                ),
            )
        transcript = _vision_to_transcript(vision_payload)

    if not transcript:
        raise AppException(
            status_code=422,
            code="RECEIPT_UNREADABLE",
            message=(
                "Couldn't extract anything from this file. "
                "Try a clearer photo or use voice / text instead."
            ),
        )

    # Persist an audit-trail VoiceRecord (uploads file to R2, saves
    # transcript). audio_url stores the receipt URL for this flow.
    transcription = await voice_service.persist_file_command(
        session,
        user.id,
        data,
        content_type=mime,
        filename=filename,
        transcript=transcript,
    )

    result = await voice_command_service.execute_command(
        session,
        user.id,
        transcript,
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


def _vision_to_transcript(payload: dict[str, object]) -> str:
    """Stitch vision JSON into a sentence execute_command can parse.

    Example output: "Spent $47.32 at Walmart on 2024-05-29 by card —
    groceries". execute_command's intent parser is good at extracting
    structured fields from natural-language phrases, so the rendered
    sentence is preferred over passing the JSON dict directly (which
    would require a new code path in voice_command_service).
    """
    merchant = str(payload.get("merchant_name") or "").strip()
    amount = payload.get("amount")
    txn_type = str(payload.get("transaction_type") or "expense")
    occurred_at = str(payload.get("occurred_at") or "").strip()
    payment_method = str(payload.get("payment_method") or "").strip()
    description = str(payload.get("description") or "").strip()

    verb = "Received" if txn_type == "income" else "Spent"
    parts: list[str] = [verb]
    if amount is not None:
        parts.append(f"${amount}")
    if merchant:
        connector = "from" if txn_type == "income" else "at"
        parts.append(f"{connector} {merchant}")
    if occurred_at:
        parts.append(f"on {occurred_at}")
    if payment_method:
        parts.append(f"by {payment_method}")
    sentence = " ".join(parts)
    if description:
        sentence = f"{sentence} — {description}"
    return sentence


@router.get("/records", response_model=VoiceRecordListResponse)
async def list_records(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceRecordListResponse:
    records = await voice_service.list_records(session, user.id)
    return VoiceRecordListResponse(records=records)
