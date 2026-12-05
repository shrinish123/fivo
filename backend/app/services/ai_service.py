import base64
import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app import gateway
from app.config import settings
from app.core import llm_usage

SYSTEM_PROMPT = (
    "You are Fivo, a concise voice-first personal-finance assistant. "
    "Answer in 1-3 short sentences unless asked for detail. "
    "When unsure, say so plainly."
)


class AIServiceError(Exception):
    pass


async def stream_chat(
    messages: Sequence[dict[str, str]],
    *,
    system: str = SYSTEM_PROMPT,
    model: str | None = None,
    user_id: object = None,
) -> AsyncIterator[str]:
    """Stream assistant text deltas from Groq (OpenAI-compatible) chat completions.

    `messages` is a list of {"role": "user"|"assistant", "content": "..."}.
    Yields plain text chunks. When `groq_api_key` is unset, yields a deterministic
    stub so local dev and tests work without network access.
    """
    if settings.gateway_enabled:
        last = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        req = gateway.Request(
            route="chat.agent",
            messages=[{"role": "system", "content": system}, *messages],
            stream=True,
            user_id=_uid(user_id),
            surface="chat_legacy",
        )
        try:
            async for kind, value in gateway.stream(
                req, stub_text=f"[dev-stub] You asked: {last}"
            ):
                if kind == "text":
                    yield value
        except gateway.GatewayError as exc:
            raise AIServiceError(f"model gateway: {exc}") from exc
        return

    if not settings.groq_api_key:
        last_user = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"),
            "",
        )
        stub = f"[dev-stub] You asked: {last_user}"
        for chunk in _chunk(stub, size=16):
            yield chunk
        return

    payload = {
        "model": model or settings.groq_chat_model,
        "stream": True,
        "messages": [{"role": "system", "content": system}, *messages],
    }
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }

    timeout = httpx.Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)
    since = llm_usage.started()
    usage: dict[str, Any] | None = None
    async with (
        httpx.AsyncClient(timeout=timeout) as client,
        client.stream(
            "POST",
            f"{settings.groq_base_url}/chat/completions",
            json=payload,
            headers=headers,
        ) as resp,
    ):
        if resp.status_code >= 400:
            body = await resp.aread()
            text_body = body.decode(errors="replace")
            llm_usage.record(
                payload=payload,
                since=since,
                status=resp.status_code,
                headers=resp.headers,
                error=text_body,
            )
            raise AIServiceError(f"groq upstream {resp.status_code}: {text_body[:500]}")
        try:
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[len("data:") :].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                usage = llm_usage.stream_usage(obj) or usage
                for choice in obj.get("choices", []):
                    delta = choice.get("delta", {})
                    text = delta.get("content")
                    if text:
                        yield text
        finally:
            llm_usage.record(
                payload=payload,
                since=since,
                status=resp.status_code,
                usage=usage,
                headers=resp.headers,
            )


def _chunk(s: str, *, size: int) -> list[str]:
    return [s[i : i + size] for i in range(0, len(s), size)] or [""]


def _uid(user_id: object) -> str | None:
    return str(user_id) if user_id else None


async def _gateway_json(req: gateway.Request, stub: object) -> object:
    try:
        result = await gateway.complete(
            req, stub=gateway.Result(text=json.dumps(stub), target="stub")
        )
    except gateway.GatewayError as exc:
        raise AIServiceError(f"model gateway: {exc}") from exc
    try:
        return json.loads(result.text)
    except json.JSONDecodeError as exc:
        raise AIServiceError(f"model returned non-JSON content: {result.text[:200]}") from exc


def _record(payload: dict[str, Any], since: float, resp: httpx.Response) -> None:
    ok = resp.status_code < 400
    llm_usage.record(
        payload=payload,
        since=since,
        status=resp.status_code,
        usage=resp.json().get("usage") if ok else None,
        headers=resp.headers,
        error=None if ok else resp.text,
    )


async def complete_json(
    messages: Sequence[dict[str, str]],
    *,
    system: str,
    model: str | None = None,
    temperature: float = 0.4,
    user_id: object = None,
    surface: str | None = None,
) -> dict[str, Any] | list[Any]:
    """Run a non-streaming Groq completion and parse the response as JSON.

    Caller is responsible for crafting prompts that ask the model to return
    valid JSON. When `groq_api_key` is unset, returns an empty dict.
    """
    if settings.gateway_enabled:
        req = gateway.Request(
            route="json.extract",
            messages=[{"role": "system", "content": system}, *messages],
            temperature=temperature,
            json_mode=True,
            user_id=_uid(user_id),
            surface=surface,
        )
        out = await _gateway_json(req, {})
        if not isinstance(out, (dict, list)):
            raise AIServiceError("model returned JSON that is not an object or list")
        return out

    if not settings.groq_api_key:
        return {}

    payload = {
        "model": model or settings.groq_chat_model,
        "stream": False,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, *messages],
    }
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }

    timeout = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)
    since = llm_usage.started()
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            f"{settings.groq_base_url}/chat/completions",
            json=payload,
            headers=headers,
        )
        _record(payload, since, resp)
        if resp.status_code >= 400:
            raise AIServiceError(f"groq json {resp.status_code}: {resp.text[:500]}")
        body = resp.json()
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError):
            raise AIServiceError("Unexpected response shape from groq") from None
        try:
            parsed: dict[str, Any] | list[Any] = json.loads(content)
            return parsed
        except json.JSONDecodeError as exc:
            raise AIServiceError(f"groq returned non-JSON content: {content[:200]}") from exc


RECEIPT_VISION_SYSTEM = (
    "You extract a single financial transaction from a receipt, invoice, or "
    "bill image. Return ONLY a JSON object with these fields:\n"
    "  merchant_name (string, required) — the business name on the receipt\n"
    "  amount (number, required) — the GRAND TOTAL paid, never an item price or subtotal\n"
    "  transaction_type ('expense' | 'income') — almost always 'expense'\n"
    "  occurred_at (ISO8601 datetime string, optional) — only if visible on receipt\n"
    "  payment_method ('card' | 'upi' | 'cash' | 'bank_transfer' | 'wallet', optional)\n"
    "  description (string, optional) — one short line describing what was purchased\n"
    "  confidence ('high' | 'medium' | 'low', required) — how sure you are about the extraction\n"
    "If the image is not a receipt/invoice/bill, or you cannot extract the total amount with "
    'any confidence, return: {"error": "<short reason>", "confidence": "low"}. '
    "Do NOT invent values. Do NOT include any prose outside the JSON."
)


async def parse_receipt_image(
    image_bytes: bytes,
    *,
    content_type: str = "image/jpeg",
    model: str | None = None,
    user_id: object = None,
) -> dict[str, object]:
    """Send a receipt/bill image to a vision model and return structured fields.

    Always returns a dict; on parse failure or low confidence the dict will
    have an `error` key the caller can surface to the user. When `groq_api_key`
    is unset, returns a deterministic stub so local dev / tests work offline.
    """
    stub_receipt: dict[str, object] = {
        "merchant_name": "[dev-stub] Sample Cafe",
        "amount": 12.50,
        "transaction_type": "expense",
        "confidence": "high",
        "description": "Stub receipt because groq_api_key is unset",
    }
    if settings.gateway_enabled:
        data_uri = f"data:{content_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
        req = gateway.Request(
            route="vision.receipt",
            messages=[
                {"role": "system", "content": RECEIPT_VISION_SYSTEM},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Extract the transaction from this receipt."},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                },
            ],
            temperature=0.1,
            json_mode=True,
            user_id=_uid(user_id),
            surface="receipt",
        )
        receipt = await _gateway_json(req, stub_receipt)
        if not isinstance(receipt, dict):
            raise AIServiceError("receipt model returned JSON that is not an object")
        return receipt

    if not settings.groq_api_key:
        return {
            "merchant_name": "[dev-stub] Sample Cafe",
            "amount": 12.50,
            "transaction_type": "expense",
            "confidence": "high",
            "description": "Stub receipt because groq_api_key is unset",
        }

    # Groq's vision endpoint follows OpenAI's chat completions schema:
    # messages[].content can be a list of typed blocks, one of which is
    # `image_url` with a data: URI. The model fits in the 128k context;
    # a typical receipt photo serializes to ~50KB base64.
    b64 = base64.b64encode(image_bytes).decode("ascii")
    data_uri = f"data:{content_type};base64,{b64}"

    payload = {
        "model": model or settings.groq_vision_model,
        "stream": False,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": RECEIPT_VISION_SYSTEM},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Extract the transaction from this receipt.",
                    },
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ],
    }
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }

    timeout = httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=10.0)
    since = llm_usage.started()
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            f"{settings.groq_base_url}/chat/completions",
            json=payload,
            headers=headers,
        )
        _record(payload, since, resp)
        if resp.status_code >= 400:
            raise AIServiceError(f"groq vision {resp.status_code}: {resp.text[:500]}")
        body = resp.json()
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError):
            raise AIServiceError("Unexpected response shape from groq vision") from None
        try:
            parsed: dict[str, object] = json.loads(content)
            return parsed
        except json.JSONDecodeError as exc:
            raise AIServiceError(f"groq vision returned non-JSON: {content[:200]}") from exc


async def transcribe_audio(
    audio_bytes: bytes,
    *,
    filename: str = "audio.webm",
    content_type: str = "audio/webm",
    language: str | None = None,
    model: str | None = None,
    user_id: object = None,
) -> dict[str, object]:
    """Transcribe audio via Groq Whisper (OpenAI-compatible).

    Returns a dict with at least `text`. When `groq_api_key` is empty, returns a
    deterministic stub so local dev and tests work offline.
    """
    if settings.gateway_enabled:
        req = gateway.Request(
            route="audio.transcribe",
            messages=[],
            audio=(filename, audio_bytes, content_type),
            language=language,
            user_id=_uid(user_id),
            surface="voice_note",
        )
        stub = gateway.Result(
            text=f"[dev-stub] transcribed {len(audio_bytes)} bytes",
            extra={"language": language or "en", "duration": None},
            target="stub",
        )
        try:
            result = await gateway.complete(req, stub=stub)
        except gateway.GatewayError as exc:
            raise AIServiceError(f"model gateway: {exc}") from exc
        return {
            "text": result.text,
            "language": result.extra.get("language"),
            "duration": result.extra.get("duration"),
        }

    if not settings.groq_api_key:
        return {
            "text": f"[dev-stub] transcribed {len(audio_bytes)} bytes",
            "language": language or "en",
            "duration": None,
        }

    headers = {"Authorization": f"Bearer {settings.groq_api_key}"}
    data = {"model": model or settings.groq_whisper_model, "response_format": "json"}
    if language:
        data["language"] = language

    files = {"file": (filename, audio_bytes, content_type)}

    timeout = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0)
    url = f"{settings.groq_base_url}/audio/transcriptions"

    # One inline retry on transient connect/read failures — Groq's CDN
    # occasionally hiccups with DNS or sub-second resets and a single
    # immediate retry recovers without involving the user.
    last_exc: Exception | None = None
    for _ in range(2):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, headers=headers, data=data, files=files)
                if resp.status_code >= 400:
                    raise AIServiceError(f"groq whisper {resp.status_code}: {resp.text[:500]}")
                body = resp.json()
                return {
                    "text": body.get("text", ""),
                    "language": body.get("language"),
                    "duration": body.get("duration"),
                }
        except (httpx.ConnectError, httpx.ReadError, httpx.WriteError) as exc:
            last_exc = exc
            continue
    raise AIServiceError(
        f"groq whisper unreachable after retries: {type(last_exc).__name__}: {last_exc}"
    ) from last_exc
