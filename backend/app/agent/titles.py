"""A chat's title, written once after its first reply (D5.6).

Until then the title is the first message cut short. One small model call
turns the first message and reply into a few words. It runs on its own,
after the reply is shown, with its own database session, and a title the
user wrote is never replaced.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid

from sqlalchemy import update

from app import gateway
from app.core.database import async_session_factory
from app.models.chat import ChatSession

logger = logging.getLogger(__name__)

ROUTE = "chat.title"
MAX_CHARS = 60

PROMPT = """\
Write a title for a chat between a user and Fivo, a personal-finance assistant, from \
its first message and reply. 2 to 6 words, in the language the user wrote in, sentence \
case, no quotes, no full stop, no emoji. Name what it's about ("Weekend food budget", \
"Bike service spread over 6 months"). Reply with the title only."""

# Running title tasks, held so they aren't collected before they finish.
_running: set[asyncio.Task[None]] = set()


def start(session_id: uuid.UUID, user_id: uuid.UUID, first_message: str, first_reply: str) -> None:
    """Write the title in the background."""
    task = asyncio.create_task(_write(session_id, user_id, first_message, first_reply))
    _running.add(task)
    task.add_done_callback(_running.discard)


def clean(raw: str) -> str | None:
    """The model's title, tidied, or None when it isn't one."""
    text = " ".join(raw.strip().splitlines()[0].split()) if raw.strip() else ""
    text = re.sub(r"^(title\s*:\s*)", "", text, flags=re.I).strip(" \"'`*.#")
    if not text or len(text) > MAX_CHARS or len(text.split()) > 8:
        return None
    return text


async def _write(
    session_id: uuid.UUID, user_id: uuid.UUID, first_message: str, first_reply: str
) -> None:
    req = gateway.Request(
        route=ROUTE,
        messages=[
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": (
                    f"First message:\n{first_message[:1000]}\n\nReply:\n{first_reply[:1000]}"
                ),
            },
        ],
        max_output_tokens=40,
        temperature=0,
        user_id=str(user_id),
        surface="chat",
    )
    try:
        title = clean((await gateway.complete(req)).text)
    except gateway.GatewayError:
        logger.info("chat title: no answer; the first message stays the title")
        return
    except Exception:  # noqa: BLE001 — a title is never worth an error
        logger.warning("chat title: the model call failed", exc_info=True)
        return
    if title is None:
        return
    try:
        async with async_session_factory() as db:
            await db.execute(
                update(ChatSession)
                .where(
                    ChatSession.id == session_id,
                    ChatSession.user_id == user_id,
                    ChatSession.title_set_by_user.is_(False),
                )
                .values(title=title, updated_at=ChatSession.updated_at)
                # The title is a label: writing it is not using the chat.
                .execution_options(synchronize_session=False)
            )
            await db.commit()
    except Exception:  # noqa: BLE001 — a title is never worth an error
        logger.warning("chat title: could not save", exc_info=True)
