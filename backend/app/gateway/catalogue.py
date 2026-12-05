"""Fivo's model catalogue: providers, targets and routes.

Adding a provider or model is a new row here, not new code. A target
joins a route only after it passes that route's eval (scripts/tool_eval.py
for chat.agent). Results 2 Dec 2026: Haiku, Groq 120b, Gemini flash-lite
and Cloudflare 120b all 36/36; Groq 20b 34/36 (before the eval fixes).
"""

from __future__ import annotations

from datetime import date

from app.gateway.core.catalogue import (
    AUDIO,
    CHAT,
    CUSTOMER_SAFE,
    JSON,
    TEST_ONLY,
    TO_CONFIRM,
    TOOLS,
    VISION,
    Catalogue,
    Provider,
    Route,
    RouteEntry,
    Target,
)

LOW_REASONING = {"reasoning_effort": "low"}
TEXT = frozenset({TOOLS, CHAT, JSON})

PROVIDERS = {
    p.id: p
    for p in (
        Provider("anthropic", "anthropic", data_use=CUSTOMER_SAFE),
        Provider("groq", "openai_compat", "https://api.groq.com/openai/v1", data_use=TO_CONFIRM),
        Provider(
            "gemini",
            "openai_compat",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            data_use=TEST_ONLY,  # free tier: Google may use inputs to improve products
            extra={"stream_options": {"include_usage": True}},
            thought_signatures=True,
        ),
        Provider(
            "cloudflare",
            "openai_compat",
            "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1",
            data_use=TO_CONFIRM,
            extra={"stream_options": {"include_usage": True}},
        ),
    )
}

TARGETS = {
    t.id: t
    for t in (
        Target(
            "anthropic/haiku-5-5",
            "anthropic",
            "claude-haiku-5-5",
            frozenset({TOOLS, CHAT, JSON, VISION}),
            price_in=0.10,
            price_out=0.50,
            list_in=0.10,
            list_out=0.50,
            # Haiku 5.5 rejects non-default sampling parameters.
            no_temperature=True,
            extra={"thinking": {"type": "disabled"}},
            daily_budget_usd=1.0,
            note="Free credit ($83.86) ends 10 Dec 2026; after that paid, capped at $1 a day",
        ),
        Target(
            "groq/gpt-oss-120b",
            "groq",
            "openai/gpt-oss-120b",
            TEXT,
            extra=LOW_REASONING,
            note="Free tier: 8K tokens a minute",
        ),
        Target("groq/gpt-oss-20b", "groq", "openai/gpt-oss-20b", TEXT, extra=LOW_REASONING),
        Target(
            "gemini/flash-lite",
            "gemini",
            "gemini-flash-lite-latest",
            TEXT,
            extra=LOW_REASONING,
        ),
        Target(
            "cloudflare/gpt-oss-120b",
            "cloudflare",
            "@cf/openai/gpt-oss-120b",
            TEXT,
            extra=LOW_REASONING,
            note="Counts 'three days ago' from its own clock (UTC)",
        ),
        Target(
            "groq/llama-4-scout",
            "groq",
            "meta-llama/llama-4-scout-17b-16e-instruct",
            frozenset({VISION, JSON}),
        ),
        Target(
            "groq/whisper-large-v3-turbo", "groq", "whisper-large-v3-turbo", frozenset({AUDIO})
        ),
    )
}

HAIKU_CREDIT_ENDS = date(2026, 12, 10)

ROUTES = {
    r.id: r
    for r in (
        Route(
            "chat.agent",
            TOOLS,
            (
                RouteEntry("groq/gpt-oss-120b"),
                RouteEntry("gemini/flash-lite"),
                RouteEntry("cloudflare/gpt-oss-120b"),
                # First while its free credit lasts, then the last resort.
                RouteEntry("anthropic/haiku-5-5", first_until=HAIKU_CREDIT_ENDS),
            ),
            time_budget_s=20,
        ),
        Route(
            "chat.light",
            CHAT,
            (RouteEntry("groq/gpt-oss-20b"), RouteEntry("gemini/flash-lite")),
            time_budget_s=15,
        ),
        Route(
            "json.extract",
            JSON,
            (RouteEntry("groq/gpt-oss-120b"),),
            time_budget_s=30,
            max_attempts=2,
        ),
        Route(
            "vision.receipt",
            VISION,
            (RouteEntry("groq/llama-4-scout"),),
            time_budget_s=45,
            max_attempts=2,
        ),
        Route(
            "audio.transcribe",
            AUDIO,
            (RouteEntry("groq/whisper-large-v3-turbo"),),
            time_budget_s=90,
            max_attempts=2,
        ),
    )
}

CATALOGUE = Catalogue(PROVIDERS, TARGETS, ROUTES)
