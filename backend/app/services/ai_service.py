"""Model calls outside the chat agent: plain chat (old /chat), JSON
extraction (voice-note intent, insights), receipt scan and speech to text.
All go through the model gateway (app/gateway); with no provider key set
(local dev, tests) each returns a fixed stub so the app works offline."""

import base64
import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

from app import gateway

SYSTEM_PROMPT = (
    "You are Fivo, a concise voice-first personal-finance assistant. "
    "Answer in 1-3 short sentences unless asked for detail. "
    "When unsure, say so plainly."
)

RECEIPT_SYSTEM = (
    "You extract a single financial transaction from a receipt, invoice, or "
    "bill: a photo, or the text of a PDF. Return ONLY a JSON object with these fields:\n"
    "  merchant_name (string, required) — the business name on the receipt, in Title Case\n"
    "  amount (number, required) — the GRAND TOTAL paid, never an item price or subtotal\n"
    "  transaction_type ('expense' | 'income') — almost always 'expense'\n"
    "  occurred_at (ISO8601 datetime string without a timezone, optional) — only if "
    "visible on the receipt. Indian receipts write dates day first: 06/12/2026 is "
    "6 December 2026\n"
    "  payment_method ('card' | 'upi' | 'cash' | 'bank_transfer' | 'wallet', optional)\n"
    "  description (string, optional) — one short line describing what was purchased\n"
    "  category_hint (string or null) — one of the available categories listed below, "
    "copied verbatim, or null if none fits\n"
    "  confidence ('high' | 'medium' | 'low', required) — how sure you are about the extraction\n"
    "If it is not a receipt/invoice/bill, or you cannot extract the total amount with "
    'any confidence, return: {"error": "<short reason>", "confidence": "low"}. '
    "Do NOT invent values. Do NOT include any prose outside the JSON."
)

STUB_RECEIPT: dict[str, object] = {
    "merchant_name": "[dev-stub] Sample Cafe",
    "amount": 12.50,
    "transaction_type": "expense",
    "confidence": "high",
    "description": "Stub receipt: no model provider key is set",
}


class AIServiceError(Exception):
    pass


def _uid(user_id: object) -> str | None:
    return str(user_id) if user_id else None


async def _json(req: gateway.Request, stub: object) -> object:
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


async def stream_chat(
    messages: Sequence[dict[str, str]],
    *,
    system: str = SYSTEM_PROMPT,
    user_id: object = None,
) -> AsyncIterator[str]:
    """Stream reply text for ``messages`` ({"role", "content"} dicts)."""
    last = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
    req = gateway.Request(
        route="chat.agent",
        messages=[{"role": "system", "content": system}, *messages],
        stream=True,
        user_id=_uid(user_id),
        surface="chat_legacy",
    )
    try:
        async for kind, value in gateway.stream(req, stub_text=f"[dev-stub] You asked: {last}"):
            if kind == "text":
                yield value
    except gateway.GatewayError as exc:
        raise AIServiceError(f"model gateway: {exc}") from exc


async def complete_json(
    messages: Sequence[dict[str, str]],
    *,
    system: str,
    temperature: float = 0.4,
    user_id: object = None,
    surface: str | None = None,
) -> dict[str, Any] | list[Any]:
    """One completion parsed as JSON. The prompt must ask for JSON. The
    offline stub is an empty object."""
    req = gateway.Request(
        route="json.extract",
        messages=[{"role": "system", "content": system}, *messages],
        temperature=temperature,
        json_mode=True,
        # Explicit: some hosts default to a short reply and cut JSON off.
        max_output_tokens=2000,
        user_id=_uid(user_id),
        surface=surface,
    )
    out = await _json(req, {})
    if not isinstance(out, (dict, list)):
        raise AIServiceError("model returned JSON that is not an object or list")
    return out


def _receipt_system(categories: Sequence[str]) -> str:
    if not categories:
        return RECEIPT_SYSTEM
    names = ", ".join(f'"{n}"' for n in categories)
    return f"{RECEIPT_SYSTEM}\n\nAvailable categories: {names}"


async def _receipt(req: gateway.Request) -> dict[str, object]:
    receipt = await _json(req, STUB_RECEIPT)
    if not isinstance(receipt, dict):
        raise AIServiceError("receipt model returned JSON that is not an object")
    return receipt


async def parse_receipt_image(
    image_bytes: bytes,
    *,
    content_type: str = "image/jpeg",
    categories: Sequence[str] = (),
    user_id: object = None,
) -> dict[str, object]:
    """Structured fields from a receipt or bill photo. On a failed or
    unsure extraction the dict has an ``error`` key to show the user."""
    data_uri = f"data:{content_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
    return await _receipt(
        gateway.Request(
            route="vision.receipt",
            messages=[
                {"role": "system", "content": _receipt_system(categories)},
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
            max_output_tokens=1000,
            user_id=_uid(user_id),
            surface="receipt",
        )
    )


async def parse_receipt_text(
    text: str,
    *,
    categories: Sequence[str] = (),
    user_id: object = None,
) -> dict[str, object]:
    """The same fields as ``parse_receipt_image``, from a PDF's text."""
    return await _receipt(
        gateway.Request(
            route="json.extract",
            messages=[
                {"role": "system", "content": _receipt_system(categories)},
                {"role": "user", "content": f"Receipt text:\n{text[:12000]}"},
            ],
            temperature=0.1,
            json_mode=True,
            max_output_tokens=1000,
            user_id=_uid(user_id),
            surface="receipt",
        )
    )


async def transcribe_audio(
    audio_bytes: bytes,
    *,
    filename: str = "audio.webm",
    content_type: str = "audio/webm",
    language: str | None = None,
    user_id: object = None,
) -> dict[str, object]:
    """Speech to text: ``{"text", "language", "duration"}``."""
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
