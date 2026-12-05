import logging
import uuid

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import storage
from app.models.voice_record import VoiceRecord
from app.schemas.voice import VoiceTranscriptionResponse
from app.services import ai_service

logger = logging.getLogger(__name__)

_ALLOWED_MIME = {
    "audio/webm",
    "audio/ogg",
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/flac",
}


def _ext_from_mime(mime: str) -> str:
    return {
        "audio/webm": "webm",
        "audio/ogg": "ogg",
        "audio/mpeg": "mp3",
        "audio/mp3": "mp3",
        "audio/wav": "wav",
        "audio/x-wav": "wav",
        "audio/mp4": "m4a",
        "audio/m4a": "m4a",
        "audio/x-m4a": "m4a",
        "audio/flac": "flac",
    }.get(mime, "bin")


async def transcribe_and_persist(
    session: AsyncSession,
    user_id: uuid.UUID,
    audio_bytes: bytes,
    *,
    content_type: str,
    language: str | None = None,
) -> VoiceTranscriptionResponse:
    if content_type not in _ALLOWED_MIME:
        # Default fallback rather than 400 — Groq Whisper is permissive.
        content_type = "audio/webm"

    record = VoiceRecord(user_id=user_id, status="transcribing")
    session.add(record)
    await session.flush()

    # Best-effort upload. Don't fail the transcription if storage is down.
    audio_url: str | None = None
    if settings.s3_endpoint_url:
        try:
            ext = _ext_from_mime(content_type)
            key = f"voice/{user_id}/{record.id}.{ext}"
            audio_url = await storage.upload_bytes(key, audio_bytes, content_type)
        except Exception as exc:  # noqa: BLE001
            logger.warning("voice audio upload failed: %s", exc)

    try:
        result = await ai_service.transcribe_audio(
            audio_bytes,
            filename=f"audio.{_ext_from_mime(content_type)}",
            content_type=content_type,
            language=language,
            user_id=user_id,
        )
    except ai_service.AIServiceError as exc:
        record.status = "error"
        record.transcript = f"transcription failed: {exc}"
        await session.flush()
        await session.commit()
        raise

    record.transcript = str(result.get("text") or "").strip() or "(empty)"
    record.audio_url = audio_url
    duration = result.get("duration")
    if isinstance(duration, int | float):
        record.duration_seconds = int(duration)
    record.status = "processed"
    await session.flush()
    await session.refresh(record)

    return VoiceTranscriptionResponse(
        id=record.id,
        transcript=record.transcript,
        language=(result.get("language") if isinstance(result.get("language"), str) else None),
        duration_seconds=record.duration_seconds,
        audio_url=record.audio_url,
        status=record.status,
        created_at=record.created_at,
    )


async def persist_file_command(
    session: AsyncSession,
    user_id: uuid.UUID,
    file_bytes: bytes,
    *,
    content_type: str,
    filename: str,
    transcript: str,
) -> VoiceTranscriptionResponse:
    """Persist a file-command's audit-trail VoiceRecord.

    Uploads the original file (receipt image / bill PDF) to object storage
    so the user can later revisit it via the Records list, and saves the
    extracted/synthesized transcript alongside. Treated as a sibling of
    `transcribe_and_persist` — same shape, different input modality.
    """
    record = VoiceRecord(user_id=user_id, status="processed")
    session.add(record)
    await session.flush()

    # Best-effort upload; if storage is down we still create the record
    # with audio_url=None so the AI extraction result isn't lost.
    file_url: str | None = None
    if settings.s3_endpoint_url:
        try:
            ext = _file_ext_from_mime(content_type, filename)
            key = f"receipts/{user_id}/{record.id}.{ext}"
            file_url = await storage.upload_bytes(key, file_bytes, content_type)
        except Exception as exc:  # noqa: BLE001
            logger.warning("receipt upload failed: %s", exc)

    record.transcript = (transcript or "").strip() or "(empty)"
    record.audio_url = file_url  # repurposed: stores receipt URL for file commands
    record.duration_seconds = None
    await session.flush()
    await session.refresh(record)

    return VoiceTranscriptionResponse(
        id=record.id,
        transcript=record.transcript or "",
        language=None,
        duration_seconds=None,
        audio_url=record.audio_url,
        status=record.status,
        created_at=record.created_at,
    )


def _file_ext_from_mime(mime: str, fallback_filename: str) -> str:
    """Pick an extension for the receipt blob in object storage.

    Prefer the MIME hint since most clients (mobile / web) send it
    correctly; fall back to whatever extension the original file had so
    HEIC etc. survive intact when we don't recognize the type.
    """
    ext = {
        "image/jpeg": "jpg",
        "image/jpg": "jpg",
        "image/png": "png",
        "image/heic": "heic",
        "image/heif": "heif",
        "image/webp": "webp",
        "application/pdf": "pdf",
    }.get(mime)
    if ext:
        return ext
    if "." in fallback_filename:
        return fallback_filename.rsplit(".", 1)[-1].lower()
    return "bin"


async def persist_text_command(
    session: AsyncSession,
    user_id: uuid.UUID,
    text: str,
) -> VoiceTranscriptionResponse:
    """Create a VoiceRecord for a typed (non-audio) command.

    Stores the user's typed text as the transcript with `audio_url=None`
    so it shows up in the same Records list as voice transcriptions —
    just flagged as "no audio attached" by the missing URL. Mirrors the
    shape of `transcribe_and_persist` so downstream callers don't need
    to branch on input mode.
    """
    transcript = text.strip() or "(empty)"
    record = VoiceRecord(
        user_id=user_id,
        status="processed",
        transcript=transcript,
        audio_url=None,
        duration_seconds=None,
    )
    session.add(record)
    await session.flush()
    await session.refresh(record)

    return VoiceTranscriptionResponse(
        id=record.id,
        transcript=record.transcript or "",
        language=None,
        duration_seconds=record.duration_seconds,
        audio_url=record.audio_url,
        status=record.status,
        created_at=record.created_at,
    )


async def list_records(
    session: AsyncSession, user_id: uuid.UUID
) -> list[VoiceTranscriptionResponse]:
    result = await session.execute(
        select(VoiceRecord)
        .where(VoiceRecord.user_id == user_id)
        .order_by(desc(VoiceRecord.created_at))
        .limit(100)
    )
    return [
        VoiceTranscriptionResponse(
            id=r.id,
            transcript=r.transcript or "",
            language=None,
            duration_seconds=r.duration_seconds,
            audio_url=r.audio_url,
            status=r.status,
            created_at=r.created_at,
        )
        for r in result.scalars().all()
    ]
