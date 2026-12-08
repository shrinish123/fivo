"""The model endpoint a voice call's turns come to (design D2.8).

Bolna is given this as a custom, OpenAI-compatible model: it calls
``POST {base}/chat/completions`` for every turn of a call, with the shared
Bolna token as its bearer key, and speaks what streams back. The work is
in app/services/voice_llm_service.py.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.api.voice_agent import require_bolna_token
from app.services import voice_llm_service

router = APIRouter(
    prefix="/voice-llm/v1", tags=["voice-llm"], dependencies=[Depends(require_bolna_token)]
)


@router.get("/models")
async def list_models(request: Request) -> dict[str, Any]:
    """Bolna checks the key and the model's name against this when the
    model is registered. Both names carry this host: the one a deployed
    server registers and the one a dev tunnel does (bolna/sync_agent.py)."""
    host = request.url.hostname or ""
    ids = [voice_llm_service.server_model_id(host), voice_llm_service.dev_model_id(host)]
    return {
        "object": "list",
        "data": [{"id": model_id, "object": "model", "owned_by": "fivo"} for model_id in ids],
    }


@router.post("/chat/completions", response_model=None)
async def chat_completions(request: Request) -> StreamingResponse | dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
        raise HTTPException(status_code=422, detail="Expected a chat completions request")
    if not body.get("stream"):
        return await voice_llm_service.complete(body)
    return StreamingResponse(
        voice_llm_service.stream(body),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
