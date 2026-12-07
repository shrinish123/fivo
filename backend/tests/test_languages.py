"""Regional call languages: greeting/openers per language, settings, agent config."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from app.agent import languages
from app.core.database import async_session_factory
from app.models.loan import Loan
from app.models.user import User
from app.services import voice_call_service


def test_every_language_has_every_line() -> None:
    for code in ("en", "hi", "mr", "ta", "bn", "te"):
        assert languages.HANDOFF[code]
        assert "Asha" in languages.greeting(code, "Asha")
        assert languages.daily_opener(code, 0)
        assert "2" in languages.daily_opener(code, 2)
        assert "1,200" in languages.review_opener(code, "1,200", "Food")
        assert "₹900" in languages.reminder_opener(code, "Sahyog", "₹900", 1, card=False)
    assert languages.greeting("mr", "Asha") == "नमस्कार Asha, मी Fivo!"
    assert languages.daily_opener("ta", 0) == "இன்று என்ன செலவு செய்தீர்கள்?"
    assert languages.greeting("te", "Asha") == "నమస్కారం Asha, నేను Fivo!"
    # Unknown codes fall back to English rather than failing a call.
    assert languages.greeting("xx", "Asha") == "Hi Asha, Fivo here!"


@pytest.mark.asyncio
async def test_marathi_call_greets_and_reminds_in_marathi(auth_client) -> None:
    client, user = auth_client
    resp = await client.patch("/api/v1/users/me", json={"call_language": "mr"})
    assert resp.status_code == 200 and resp.json()["call_language"] == "mr"
    assert (
        await client.patch("/api/v1/users/me", json={"call_language": "ur"})
    ).status_code == 422

    uid = uuid.UUID(user["id"])
    async with async_session_factory() as session:
        await session.execute(update(User).where(User.id == uid).values(timezone="Asia/Kolkata"))
        today = (datetime.now(UTC) + timedelta(hours=5, minutes=30)).date()
        session.add(
            Loan(
                user_id=uid,
                kind="loan",
                name="Sahyog",
                amount_due=1200,
                frequency="weekly",
                next_due_date=today + timedelta(days=1),
            )
        )
        await session.commit()
        row = await session.get(User, uid)
        assert row is not None
        call = await voice_call_service.create_call(session, row, trigger="web", kind="reminder")
        data = await voice_call_service._call_user_data(session, call, row)  # noqa: SLF001
        await session.rollback()
    assert data["greeting"].startswith("नमस्कार")
    assert data["opener"] == "एक छोटी आठवण — तुमचा Sahyog चा ₹1,200 चा हप्ता उद्या आहे. भरता येईल का?"


def test_agent_config_has_the_regional_languages() -> None:
    from bolna import sync_agent

    config = sync_agent.build_agent("https://example.test", 300, "t")
    langs = config["agent_config"]["tasks"][0]["tools_config"]["multilingual_config"]["languages"]
    assert set(langs) == {"en", "hi", "mr", "ta", "bn", "te"}
    ml = config["agent_config"]["tasks"][0]["tools_config"]["multilingual_config"]
    # Switching mid-call: on when the caller speaks another language, with a
    # hand-in line in that language.
    assert ml["language_switch_trigger"] == "requested_or_auto_detected"
    assert langs["te"]["handoff_message"] == languages.HANDOFF["te"]
    assert langs["te"]["transcriber"]["language"] == "te"
    assert langs["ta"]["transcriber"]["language"] == "ta"
    assert langs["ta"]["synthesizer"]["provider_config"]["language"] == "ta"
    # Bolna's prompt is only a pointer to the call and the language it is
    # in; the "speak only Tamil" rule is in the prompt Fivo writes itself.
    assert langs["ta"]["system_prompt"].startswith(
        "fivo_call_id={fivo_call_id}\nfivo_language=ta\n"
    )
    llm = config["agent_config"]["tasks"][0]["tools_config"]["llm_agent"]["llm_config"]
    assert llm["provider"] == "custom"
    assert llm["base_url"] == "https://example.test/api/v1/voice-llm/v1"
    assert "api_tools" not in config["agent_config"]["tasks"][0]["tools_config"]
    assert config["agent_config"]["agent_welcome_message"] == "{greeting} {opener}"


def test_regional_call_prompt_carries_the_language_rule() -> None:
    from app.agent import call_briefs

    tamil = call_briefs._base("ta")  # noqa: SLF001
    assert tamil.startswith("## Language — read this first\nSpeak ONLY Tamil")
    assert "You are Fivo" in tamil  # the English prompt, under the rule
    assert call_briefs._base("hi").startswith("## पहचान")  # noqa: SLF001
    assert call_briefs._base("en").startswith("## Identity")  # noqa: SLF001
