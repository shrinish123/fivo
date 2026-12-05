import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.exceptions import AppException, ValidationError
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.voice import (
    VoiceCommitRequest,
    VoiceCommitResponse,
    VoiceParseResponse,
    VoiceRecordListResponse,
    VoiceTranscriptionResponse,
)
from app.services import ai_service, pdf_service, voice_command_service, voice_service

router = APIRouter(prefix="/voice", tags=["voice"])

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # 25 MB — matches Groq Whisper limit
MAX_FILE_BYTES = 15 * 1024 * 1024  # 15 MB — receipt photos and bills shouldn't exceed this

# MIME types the file path of /command/parse accepts. Anything else returns
# 400 rather than silently routing it through the wrong pipeline.
_IMAGE_MIMES = {"image/jpeg", "image/jpg", "image/png", "image/heic", "image/heif", "image/webp"}
_PDF_MIMES = {"application/pdf"}


@router.post("/transcribe", response_model=VoiceTranscriptionResponse, status_code=201)
async def transcribe(
    audio: UploadFile = File(..., description="Audio file (webm/ogg/mp3/wav/m4a/flac)"),
    language: str | None = Form(default=None, description="BCP-47 language hint, e.g. 'en'"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceTranscriptionResponse:
    """Audio → text only. Used by the AI chat surface for voice dictation —
    the chat flow doesn't want intent extraction or DB writes, just the
    transcript handed back. The transaction voice flow goes through
    /command/parse instead.
    """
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


@router.post("/command/parse", response_model=VoiceParseResponse, status_code=200)
async def parse_command(
    transcript: str | None = Form(default=None),
    audio: UploadFile | None = File(default=None),
    file: UploadFile | None = File(default=None),
    language: str | None = Form(default=None),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceParseResponse:
    """Parse a transaction intent from text, audio, OR a receipt file.

    Provide EXACTLY ONE of: `transcript` (typed text), `audio` (recorded
    voice — runs Groq STT), `file` (receipt image or PDF — runs Groq vision
    or PDF text extraction). All three paths funnel through the same
    intent parser and return a VoiceCommandDraft.

    NOTHING is written to DB except the audit-trail VoiceRecord. The
    draft is purely a proposal — the client edits it and POSTs to
    /voice/commit to persist.
    """
    provided = sum(x is not None for x in (transcript, audio, file))
    if provided == 0:
        raise ValidationError("Provide one of: transcript, audio, file")
    if provided > 1:
        raise ValidationError("Provide only one of: transcript, audio, file")

    if transcript is not None:
        final_transcript = await _ingest_text(session, user.id, transcript)
    elif audio is not None:
        final_transcript = await _ingest_audio(session, user.id, audio, language=language)
    else:
        assert file is not None
        final_transcript = await _ingest_file(session, user.id, file)

    return await voice_command_service.parse_voice_command(
        session,
        user.id,
        final_transcript,
        user_default_currency=user.preferred_currency,
    )


@router.post("/commit", response_model=VoiceCommitResponse, status_code=201)
async def commit_command(
    body: VoiceCommitRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceCommitResponse:
    """Persist the edited draft from /command/parse. Single DB transaction.

    Returns the created transaction and (if the draft had a recurrence)
    the rule. When the rule's start_date is today or earlier, the
    transaction returned is the rule's inline-materialized first
    occurrence (linked, carries the Recurring badge). When start_date is
    in the future, the transaction is a standalone one-off for today's
    expense + a separate rule that fires later.
    """
    return await voice_command_service.commit_voice_command(session, user.id, body.draft)


@router.get("/records", response_model=VoiceRecordListResponse)
async def list_records(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceRecordListResponse:
    records = await voice_service.list_records(session, user.id)
    return VoiceRecordListResponse(records=records)


# ----- input ingestion helpers --------------------------------------------
#
# Each helper persists a VoiceRecord (for the audit timeline) and returns
# the transcript string that parse_voice_command will consume.


async def _ingest_text(session: AsyncSession, user_id: uuid.UUID, transcript: str) -> str:
    text = (transcript or "").strip()
    if not text:
        raise ValidationError("transcript must not be empty")
    if len(text) > 4000:
        raise ValidationError("transcript exceeds 4000 character limit")
    await voice_service.persist_text_command(session, user_id, text)
    return text


async def _ingest_audio(
    session: AsyncSession,
    user_id: uuid.UUID,
    audio: UploadFile,
    *,
    language: str | None,
) -> str:
    data = await audio.read()
    if not data:
        raise ValidationError("Empty audio upload")
    if len(data) > MAX_AUDIO_BYTES:
        raise ValidationError("Audio file exceeds 25 MB limit")
    try:
        transcription = await voice_service.transcribe_and_persist(
            session,
            user_id,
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
    return transcription.transcript


async def _ingest_file(session: AsyncSession, user_id: uuid.UUID, file: UploadFile) -> str:
    data = await file.read()
    if not data:
        raise ValidationError("Empty file upload")
    if len(data) > MAX_FILE_BYTES:
        raise ValidationError("File exceeds 15 MB limit")

    mime = (file.content_type or "").lower()
    filename = file.filename or "upload"
    transcript = ""
    vision_payload: dict[str, object] | None = None

    try:
        if mime in _IMAGE_MIMES:
            vision_payload = await ai_service.parse_receipt_image(
                data, content_type=mime, user_id=user_id
            )
        elif mime in _PDF_MIMES:
            extracted = pdf_service.extract_text(data)
            if extracted:
                transcript = extracted
            else:
                # Scanned PDF — rasterize page 1 and send to vision.
                png_bytes = pdf_service.rasterize_first_page_png(data)
                vision_payload = await ai_service.parse_receipt_image(
                    png_bytes, content_type="image/png", user_id=user_id
                )
        else:
            raise ValidationError(
                f"Unsupported file type '{mime}'. Use image/jpeg, image/png, "
                f"image/heic, image/webp, or application/pdf."
            )
    except ai_service.AIServiceError as exc:
        raise AppException(
            status_code=503,
            code="VISION_UNAVAILABLE",
            message=f"Receipt parser is temporarily unavailable. Try again. ({exc})",
        ) from exc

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

    await voice_service.persist_file_command(
        session,
        user_id,
        data,
        content_type=mime,
        filename=filename,
        transcript=transcript,
    )
    return transcript


def _vision_to_transcript(payload: dict[str, object]) -> str:
    """Stitch vision JSON into a sentence the intent parser can read.

    Example: "Spent $47.32 at Walmart on 2024-05-29 by card — groceries".
    The intent parser is good at extracting structured fields from natural
    language, so a rendered sentence beats passing the JSON dict directly
    (which would require a separate code path in voice_command_service).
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
