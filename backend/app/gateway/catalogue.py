"""Fivo's model catalogue: providers, targets and routes.

Adding a provider or model is a new row here, not new code. A target
joins a route only after it passes that route's eval (scripts/tool_eval.py
for chat.agent). Results 2 Dec 2026: Haiku, Groq 120b, Gemini flash-lite
and Cloudflare 120b all 36/36; Groq 20b 34/36 (before the eval fixes).
"""

from __future__ import annotations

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
            note="Paid from the plan's monthly API credit; no daily cap of our own",
        ),
        # The same model, thinking before it answers: chat only. On set 8 it
        # cut wrong dates by about a quarter at the same cost (more output
        # tokens, but input is most of the bill), and added about 0.3s a
        # call, too slow for a phone call's first words.
        Target(
            "anthropic/haiku-5-5-thinking",
            "anthropic",
            "claude-haiku-5-5",
            frozenset({TOOLS, CHAT, JSON, VISION}),
            price_in=0.10,
            price_out=0.50,
            list_in=0.10,
            list_out=0.50,
            no_temperature=True,
            # Thinking at Haiku 5.5's default effort (medium), with room for it.
            extra={"thinking": {"type": "adaptive"}, "max_tokens": 8192},
            note="Paid from the plan's monthly API credit; no daily cap of our own",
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
            frozenset({TOOLS, CHAT, JSON, VISION}),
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
            "groq/whisper-large-v3-turbo", "groq", "whisper-large-v3-turbo", frozenset({AUDIO})
        ),
        # Its own daily quota (2,000 requests), separate from turbo's.
        Target("groq/whisper-large-v3", "groq", "whisper-large-v3", frozenset({AUDIO})),
        Target(
            "cloudflare/whisper-large-v3-turbo",
            "cloudflare",
            "@cf/openai/whisper-large-v3-turbo",
            frozenset({AUDIO}),
            adapter="cloudflare_run",
        ),
    )
}

ROUTES = {
    r.id: r
    for r in (
        Route(
            "chat.agent",
            TOOLS,
            (
                # First: the plan's monthly API credit pays for it.
                RouteEntry("anthropic/haiku-5-5-thinking"),
                RouteEntry("groq/gpt-oss-120b"),
                # Its own Groq quota, separate from 120b's.
                RouteEntry("groq/gpt-oss-20b"),
                RouteEntry("gemini/flash-lite"),
                RouteEntry("cloudflare/gpt-oss-120b"),
            ),
            time_budget_s=20,
            max_attempts=5,
        ),
        # A phone call's turns. The caller hears silence until the first
        # word, so the budget is short. Groq's free 8K tokens a minute
        # can't carry a call (design D2.10).
        Route(
            "voice.agent",
            TOOLS,
            (RouteEntry("anthropic/haiku-5-5"), RouteEntry("gemini/flash-lite")),
            time_budget_s=8,
            max_attempts=2,
        ),
        # The guards' classifier (app/guardrails/classifier.py): one short
        # JSON label per message. One attempt per target and a short
        # budget: the agent core stops waiting after about a second.
        Route(
            "guard.classify",
            JSON,
            (RouteEntry("groq/gpt-oss-20b"), RouteEntry("gemini/flash-lite")),
            time_budget_s=4,
            max_attempts=2,
        ),
        # The chat's fact check (app/agent/fact_check.py): one short JSON
        # answer per message, run beside the turn. Haiku first: a missed or
        # made-up note shows in every later turn.
        Route(
            "chat.facts",
            JSON,
            (RouteEntry("anthropic/haiku-5-5"), RouteEntry("gemini/flash-lite")),
            time_budget_s=10,
            max_attempts=2,
        ),
        # Does a reply claim more than the notes kept that turn
        # (app/guardrails/note_claims.py)? Held replies wait on it, so a
        # short budget; with no answer the reply stands.
        Route(
            "chat.claims",
            JSON,
            (RouteEntry("anthropic/haiku-5-5"), RouteEntry("gemini/flash-lite")),
            time_budget_s=4,
            max_attempts=2,
        ),
        # Where a note holds (app/guardrails/note_scope.py), when remember
        # asks for every chat or changes a note for every chat. No answer
        # counts as unclear: a new note stays in the chat, a change asks.
        Route(
            "chat.scope",
            JSON,
            (RouteEntry("anthropic/haiku-5-5"), RouteEntry("gemini/flash-lite")),
            time_budget_s=4,
            max_attempts=2,
        ),
        # A chat's title after its first reply (app/agent/titles.py): a few
        # words, off the reply's path.
        Route(
            "chat.title",
            CHAT,
            (RouteEntry("anthropic/haiku-5-5"), RouteEntry("gemini/flash-lite")),
            time_budget_s=15,
            max_attempts=2,
        ),
        # Voice-note intent and insights. Eval 7 Dec (5 intents + insights,
        # the app's own prompts): all five pass.
        Route(
            "json.extract",
            JSON,
            (
                RouteEntry("groq/gpt-oss-120b"),
                RouteEntry("groq/gpt-oss-20b"),
                RouteEntry("gemini/flash-lite"),
                RouteEntry("cloudflare/gpt-oss-120b"),
                RouteEntry("anthropic/haiku-5-5"),
            ),
            time_budget_s=30,
            max_attempts=5,
        ),
        # Receipt eval 7 Dec: Gemini and Haiku read a ₹693 bill right.
        # (Groq retired Llama 4 Scout, the old receipt model.)
        Route(
            "vision.receipt",
            VISION,
            (RouteEntry("gemini/flash-lite"), RouteEntry("anthropic/haiku-5-5")),
            time_budget_s=45,
            max_attempts=3,
        ),
        Route(
            "audio.transcribe",
            AUDIO,
            (
                RouteEntry("groq/whisper-large-v3-turbo"),
                RouteEntry("groq/whisper-large-v3"),
                RouteEntry("cloudflare/whisper-large-v3-turbo"),
            ),
            time_budget_s=90,
            max_attempts=4,
        ),
    )
}

CATALOGUE = Catalogue(PROVIDERS, TARGETS, ROUTES)
