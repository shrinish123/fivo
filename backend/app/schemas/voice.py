import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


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
