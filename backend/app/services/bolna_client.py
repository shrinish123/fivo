"""Thin client for the Bolna REST API — only what fivo needs to dial,
to mint in-browser call sessions, and to read a finished call back.

Agent configuration (prompt, voices, tools) lives in Bolna and is managed
there; this module only places outbound calls against that agent.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.config import settings


class BolnaError(Exception):
    """Bolna refused or failed the request. Message is safe to store."""


def is_configured() -> bool:
    return bool(settings.bolna_api_key and settings.bolna_agent_id)


async def start_call(
    *,
    recipient_phone_number: str,
    language: str,
    user_data: dict[str, Any],
) -> str:
    """Place an outbound call and return Bolna's execution id.

    No ``from_phone_number`` — Bolna dials from its default number until
    we buy one. ``agent_data.language`` makes the call open in the user's
    chosen language (the agent must have that language configured, or
    Bolna answers 400).
    """
    if not is_configured():
        raise BolnaError("Bolna is not configured (BOLNA_API_KEY / BOLNA_AGENT_ID)")

    body = {
        "agent_id": settings.bolna_agent_id,
        "recipient_phone_number": recipient_phone_number,
        "user_data": user_data,
        "agent_data": {"language": language},
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{settings.bolna_api_base}/call",
                json=body,
                headers={"Authorization": f"Bearer {settings.bolna_api_key}"},
            )
    except httpx.HTTPError as exc:
        raise BolnaError(f"Bolna request failed: {exc}") from exc

    if resp.status_code >= 400:
        raise BolnaError(f"Bolna {resp.status_code}: {resp.text[:500]}")

    execution_id = resp.json().get("execution_id")
    if not execution_id:
        raise BolnaError(f"Bolna response had no execution_id: {resp.text[:500]}")
    return str(execution_id)


async def get_execution(execution_id: str) -> dict[str, Any]:
    """Fetch one call's execution record — the same payload shape the
    webhook posts (status, transcript, telephony_data, cost …). Used to
    backfill calls whose webhooks never reached us."""
    if not settings.bolna_api_key:
        raise BolnaError("Bolna is not configured (BOLNA_API_KEY)")
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{settings.bolna_api_base}/executions/{execution_id}",
                headers={"Authorization": f"Bearer {settings.bolna_api_key}"},
            )
    except httpx.HTTPError as exc:
        raise BolnaError(f"Bolna request failed: {exc}") from exc
    if resp.status_code >= 400:
        raise BolnaError(f"Bolna {resp.status_code}: {resp.text[:500]}")
    data = resp.json()
    if not isinstance(data, dict):
        raise BolnaError("Bolna execution response was not an object")
    return data


async def mint_web_session(*, language: str, user_data: dict[str, Any]) -> dict[str, Any]:
    """Mint a single-use Web Call SDK session (~120s TTL) for the agent.

    The browser hands the returned object to ``BolnaWebCall`` as-is; its
    ``run_id`` is the execution id our webhooks and ``get_execution`` see.
    ``user_data`` fills the same prompt variables a phone call gets.
    """
    if not is_configured():
        raise BolnaError("Bolna is not configured (BOLNA_API_KEY / BOLNA_AGENT_ID)")

    body = {
        "agent_id": settings.bolna_agent_id,
        "user_data": user_data,
        "agent_data": {"language": language},
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{settings.bolna_api_base}/web-call/session",
                json=body,
                headers={"Authorization": f"Bearer {settings.bolna_api_key}"},
            )
    except httpx.HTTPError as exc:
        raise BolnaError(f"Bolna request failed: {exc}") from exc

    if resp.status_code >= 400:
        raise BolnaError(f"Bolna {resp.status_code}: {resp.text[:500]}")
    data = resp.json()
    if not isinstance(data, dict) or not data.get("run_id"):
        raise BolnaError(f"Bolna session response had no run_id: {resp.text[:500]}")
    return data
