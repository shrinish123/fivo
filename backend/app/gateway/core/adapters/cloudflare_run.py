"""Cloudflare Workers AI's own API (/ai/run/<model>), for models its
OpenAI-compatible API doesn't serve: Whisper speech to text."""

from __future__ import annotations

import base64
import logging

import httpx

from ..catalogue import Provider, Target
from ..errors import Unavailable
from ..types import Request
from . import AdapterEnd
from .openai_compat import _error

logger = logging.getLogger(__name__)

RUN_URL = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"


async def transcribe(
    provider: Provider, target: Target, creds: dict[str, str], req: Request, timeout: float
) -> AdapterEnd:
    assert req.audio is not None
    _, data, _ = req.audio
    body: dict[str, str] = {"audio": base64.b64encode(data).decode("ascii")}
    if req.language:
        body["language"] = req.language
    url = RUN_URL.format(account_id=creds["account_id"], model=target.model)
    t = httpx.Timeout(connect=min(10.0, timeout), read=timeout, write=30.0, pool=10.0)
    try:
        async with httpx.AsyncClient(timeout=t) as client:
            resp = await client.post(
                url, json=body, headers={"Authorization": f"Bearer {creds['api_key']}"}
            )
    except httpx.TimeoutException as exc:
        raise Unavailable(f"timeout: {type(exc).__name__}") from exc
    except httpx.HTTPError as exc:
        raise Unavailable(f"transport: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        logger.warning("%s %d: %s", target.id, resp.status_code, resp.text[:300])
        raise _error(resp, resp.text)
    result = resp.json().get("result") or {}
    info = result.get("transcription_info") or {}
    return AdapterEnd(
        text=(result.get("text") or "").strip(),
        extra={"language": info.get("language"), "duration": info.get("duration")},
    )
