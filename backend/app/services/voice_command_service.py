"""Parse-then-commit voice/text/file command pipeline.

The flow is:
  /voice/command/parse  → parse_voice_command()  → VoiceParseResponse (NO writes)
                          (receipts: draft_from_receipt(), from the scanned fields)
  modal mutates draft locally
  /voice/commit          → commit_voice_command() → VoiceCommitResponse (writes)

Splitting this lets the modal show, edit, and discard a draft without
ever creating orphan DB rows. The previous write-on-parse architecture
caused duplicates whenever the modal grew new write surfaces (e.g.
toggling Recurring on after voice didn't detect cadence) — the modal
was editing live DB state, not local state.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import local_time
from app.core.exceptions import NotFoundError
from app.models.account import Account
from app.models.category import Category
from app.models.user import User
from app.schemas.recurring import (
    RecurrenceFrequency,
    RecurringCreate,
)
from app.schemas.transaction import (
    PaymentMethod,
    TransactionCreate,
    TransactionType,
)
from app.schemas.voice import (
    VoiceCommandDraft,
    VoiceCommandRecurrence,
    VoiceCommitResponse,
    VoiceParseResponse,
)
from app.services import agent_service, ai_service, recurring_service, transaction_service

# Confidence below this hands the transcript off to the agent. Anything
# the simple voice parser can't ground (no merchant, no amount) is more
# productive for the agent to negotiate than for the modal to surface as
# an error.
AGENT_HANDOFF_THRESHOLD = 0.55

logger = logging.getLogger(__name__)


INTENT_SYSTEM_PROMPT = """You parse voice notes into a structured command for a
personal-finance app. The user says things like "add 432 for Dominos",
"I spent 12 on coffee at Starbucks", "salary credit 50000".

Return JSON exactly of this shape — no markdown, no commentary:
{
  "intent": "add_transaction" | "query" | "unknown",
  "amount": number or null,
  "merchant": string or null,
  "transaction_type": "expense" | "income" | null,
  "category_hint": string or null,
  "note": string or null,
  "recurrence": { "frequency": "daily" | "weekly" | "monthly" | "yearly", "interval": number } or null
}

Rules:
- "intent" must be set. Use "add_transaction" when the user describes a real
  spend / income event (even when it's a subscription/recurring payment).
  Use "query" if they're asking a question. Use "unknown" if neither.
- IGNORE any currency words the user says ("rupees", "dollars", "rs", "$").
  This app is single-currency for now — amounts are always interpreted in
  the user's account currency regardless of what they said. Do NOT include
  a currency field in the output.
- Infer transaction_type from verbs:
  * expense (money LEAVES the wallet): "spent/paid/bought/order/for/
    invested/SIP/put into/transferred to"
  * income (money ENTERS the wallet): "received/earned/credited/salary/
    refund/dividend received/interest credited/matured"
  Default expense when ambiguous.
- IMPORTANT — investments. Putting money INTO an investment vehicle
  ("investment of 87000", "invested 50k", "SIP", "bought MF",
  "bought stocks", "put into NPS") is an EXPENSE — the cash leaves
  the wallet. Only RETURNS from investments ("dividend received",
  "interest credited", "FD matured") are income. When the txn is an
  investment-out, set category_hint to "Investments".
- "amount" is the numeric value only (e.g. 432, not "432 rupees").
- "merchant" is the place/person (e.g. "Dominos", "Starbucks"). Title-case it.
  When the user describes an activity without naming a vendor (e.g.
  "1500 of dinner", "200 for groceries"), set merchant to the activity
  itself, title-cased ("Dinner", "Groceries"). NEVER leave merchant null
  if `intent` is "add_transaction" — pick the best human-readable label.
- "category_hint": MUST be one of the category names listed in the
  "Available categories" block appended to this prompt — match it
  VERBATIM (same casing, same spacing, same ampersands). If none of
  the available categories fits, return null. Do NOT invent new names.
- "recurrence" is set ONLY when the user explicitly mentions a cadence
  ("monthly Netflix 200", "weekly grocery 1500", "every two weeks salary",
  "quarterly insurance 5000", "biweekly", "annually"). Map vocab:
    daily / every day                  -> {frequency:"daily",   interval:1}
    weekly / every week                 -> {frequency:"weekly",  interval:1}
    biweekly / fortnightly /
      every two weeks / every other week -> {frequency:"weekly",  interval:2}
    monthly / every month               -> {frequency:"monthly", interval:1}
    quarterly / every quarter           -> {frequency:"monthly", interval:3}
    yearly / annually / every year      -> {frequency:"yearly",  interval:1}
    "every N {days|weeks|months|years}" -> matching frequency with interval N
  Leave null if no cadence is mentioned.
- Return null for anything you can't infer (except merchant — see above).
"""

# Words that are filler / connectives — not useful as a merchant label.
_MERCHANT_STOPWORDS = {
    "a",
    "an",
    "the",
    "for",
    "at",
    "to",
    "from",
    "of",
    "on",
    "in",
    "and",
    "or",
    "with",
    "my",
    "i",
    "spent",
    "paid",
    "bought",
    "got",
    "ordered",
    "order",
    "expense",
    "income",
    "salary",
    "credit",
    "credited",
    "refund",
    "received",
    "earned",
    "today",
    "yesterday",
    "tomorrow",
}


_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
}


def _detect_recurrence(text: str) -> dict[str, Any] | None:
    """Spot cadence keywords in `text` (already lowercased) and return
    `{frequency, interval}` or None. Catches the same vocabulary the LLM
    prompt lists — heuristic fallback when the LLM is unavailable."""
    # Named cadences first
    if re.search(r"\b(biweekly|fortnightly)\b", text):
        return {"frequency": "weekly", "interval": 2}
    if re.search(r"\bevery\s+other\s+(week|fortnight)\b", text):
        return {"frequency": "weekly", "interval": 2}
    if re.search(r"\bquarterly\b", text):
        return {"frequency": "monthly", "interval": 3}
    if re.search(r"\b(annually|yearly)\b", text):
        return {"frequency": "yearly", "interval": 1}
    if re.search(r"\bmonthly\b", text) or re.search(r"\bevery\s+month\b", text):
        return {"frequency": "monthly", "interval": 1}
    if re.search(r"\bweekly\b", text) or re.search(r"\bevery\s+week\b", text):
        return {"frequency": "weekly", "interval": 1}
    if re.search(r"\bdaily\b", text) or re.search(r"\bevery\s+day\b", text):
        return {"frequency": "daily", "interval": 1}
    if re.search(r"\bevery\s+year\b", text):
        return {"frequency": "yearly", "interval": 1}

    # "every N units" — numeric or English-spelled
    m = re.search(
        r"\bevery\s+(\d+|[a-z]+)\s+(day|days|week|weeks|month|months|year|years)\b",
        text,
    )
    if m:
        n_raw, unit = m.group(1), m.group(2)
        n = int(n_raw) if n_raw.isdigit() else _NUMBER_WORDS.get(n_raw, 0)
        if n >= 1:
            freq = (
                "daily"
                if unit.startswith("day")
                else "weekly"
                if unit.startswith("week")
                else "monthly"
                if unit.startswith("month")
                else "yearly"
            )
            return {"frequency": freq, "interval": n}
    return None


def _heuristic_parse(transcript: str) -> dict[str, Any]:
    """Cheap regex parser used when the LLM key is empty or the LLM response
    is malformed. Currency words are deliberately ignored — the app is
    single-currency for now and the amount is always in the account's currency."""
    text = transcript.lower().strip()
    if not text:
        return {"intent": "unknown"}

    amount: float | None = None
    m = re.search(r"(\d+(?:\.\d+)?)", text)
    if m:
        amount = float(m.group(1))

    txn_type = "expense"
    if re.search(r"\b(received|earned|credit|credited|salary|refund|income)\b", text):
        txn_type = "income"

    merchant: str | None = None
    m = re.search(
        # Common transaction prepositions: "for/at/to/from/of/on X"
        r"(?:for|at|to|from|of|on)\s+([A-Za-z][A-Za-z0-9 &'\-]{1,40})",
        text,
    )
    if m:
        merchant = m.group(1).strip().title()
    if not merchant:
        # Last-resort: take the first content word (non-stopword, non-numeric)
        # from the transcript. Handles plain phrases like "dinner 1500".
        for tok in re.findall(r"[A-Za-z][A-Za-z'\-]+", text):
            if tok.lower() not in _MERCHANT_STOPWORDS:
                merchant = tok.title()
                break
    if not merchant and txn_type == "income":
        merchant = "Salary"

    intent = "add_transaction" if amount is not None else "unknown"
    return {
        "intent": intent,
        "amount": amount,
        "merchant": merchant,
        "transaction_type": txn_type if intent == "add_transaction" else None,
        "category_hint": None,
        "note": transcript.strip(),
        "recurrence": _detect_recurrence(text) if intent == "add_transaction" else None,
    }


async def parse_intent(
    transcript: str,
    *,
    allowed_categories: list[str] | None = None,
    user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Try the LLM first, fall back to a regex heuristic.

    If `allowed_categories` is provided, the LLM is told it MUST pick
    `category_hint` verbatim from that list (or return null). This makes
    `_pick_category`'s exact-match path succeed reliably and avoids the
    "hint='Coffee' but no category called 'Coffee'" miss class.
    """
    if not transcript or not transcript.strip():
        return {"intent": "unknown"}

    system_prompt = INTENT_SYSTEM_PROMPT
    if allowed_categories:
        names = ", ".join(f'"{n}"' for n in allowed_categories)
        system_prompt = (
            f"{INTENT_SYSTEM_PROMPT}\n\n"
            f"Available categories (pick ONE verbatim for category_hint, "
            f"or null if nothing fits): {names}"
        )

    try:
        result = await ai_service.complete_json(
            [{"role": "user", "content": transcript.strip()}],
            system=system_prompt,
            temperature=0.0,
            user_id=user_id,
            surface="voice_note",
        )
        if isinstance(result, dict) and result.get("intent"):
            # Coerce numeric amount
            amt = result.get("amount")
            if amt is not None:
                try:
                    result["amount"] = float(amt)
                except (TypeError, ValueError):
                    result["amount"] = None
            # Backstop: heuristically detect cadence if the LLM missed it.
            # Helps with cheap models that sometimes drop the recurrence field.
            if result.get("intent") == "add_transaction" and not result.get("recurrence"):
                hit = _detect_recurrence(transcript.lower())
                if hit is not None:
                    result["recurrence"] = hit
            return result
    except ai_service.AIServiceError as exc:
        logger.warning("intent LLM failed: %s; using heuristic", exc)

    return _heuristic_parse(transcript)


async def _pick_account(session: AsyncSession, user_id: uuid.UUID) -> Account | None:
    stmt = (
        select(Account)
        .where(Account.user_id == user_id, Account.is_active.is_(True))
        .order_by(Account.is_primary.desc(), Account.created_at)
    )
    return (await session.execute(stmt)).scalars().first()


async def _pick_category(
    session: AsyncSession, user_id: uuid.UUID, hint: str | None
) -> Category | None:
    if not hint:
        return None
    needle = hint.strip().lower()
    if not needle:
        return None
    stmt = select(Category).where(
        ((Category.user_id == user_id) | (Category.user_id.is_(None))),
    )
    candidates = (await session.execute(stmt)).scalars().all()
    # Prefer exact-name match, then substring
    for c in candidates:
        if c.name.lower() == needle:
            return c
    for c in candidates:
        if needle in c.name.lower() or c.name.lower() in needle:
            return c
    return None


async def category_names(session: AsyncSession, user_id: uuid.UUID) -> list[str]:
    """The user's categories plus the shared ones, for a model to pick from."""
    rows = await session.execute(
        select(Category.name).where((Category.user_id == user_id) | (Category.user_id.is_(None)))
    )
    return list(rows.scalars().all())


async def parse_voice_command(
    session: AsyncSession,
    user_id: uuid.UUID,
    transcript: str,
    *,
    user_default_currency: str = "USD",
) -> VoiceParseResponse:
    """Parse a transcript into a fully-resolved VoiceCommandDraft.

    NO DB WRITES — this is purely a proposal. The client edits the draft
    in the review modal and POSTs it back to /commit to persist.

    Account + category are resolved server-side so the draft is ready to
    write as-is if the user just hits Save.
    """
    # Pull category names for the LLM so it picks one verbatim from the
    # real list instead of inventing "Coffee" that _pick_category's
    # substring search can never match against "Food & Dining".
    allowed_category_names = await category_names(session, user_id)

    slots = await parse_intent(
        transcript, allowed_categories=allowed_category_names, user_id=user_id
    )
    intent = slots.get("intent") or "unknown"

    account = await _pick_account(session, user_id)
    currency = account.currency if account else user_default_currency

    response = VoiceParseResponse(
        intent=intent,
        draft=None,
        transcript=transcript.strip(),
        currency=currency,
        error=None,
    )

    if intent != "add_transaction":
        # Anything that isn't a clean add_transaction — query, unknown,
        # or anything we couldn't ground — gets handed off to the agent.
        return await _agent_handoff(session, user_id, response, confidence=None)

    if account is None:
        response.error = "No active account to attach this transaction to."
        return response

    raw_amount = slots.get("amount")
    if raw_amount is None or raw_amount <= 0:
        # Amount-less utterances go to the agent — could be a query, a
        # half-spoken command, or a clarification request. The agent's
        # broader tools handle it better than a modal error.
        return await _agent_handoff(session, user_id, response, confidence=0.3)

    # Coerce to a 2-decimal Decimal. LLMs sometimes return high-precision
    # floats (e.g. 235439.4391) that violate TransactionCreate.amount's
    # decimal_places=2 constraint.
    try:
        amount = Decimal(str(raw_amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        response.error = f"Could not parse amount '{raw_amount}'."
        return response
    if amount <= 0:
        response.error = "Could not determine an amount."
        return response

    category = await _pick_category(session, user_id, slots.get("category_hint"))
    txn_type = slots.get("transaction_type") or "expense"

    try:
        ttype = TransactionType(txn_type)
    except ValueError:
        ttype = TransactionType.EXPENSE

    # Merchant fallback chain (unchanged):
    #   1) LLM-extracted merchant
    #   2) LLM category hint (e.g. "Dinner" → "Dinner")
    #   3) Heuristic re-parse from transcript
    #   4) Income default "Salary" or generic "Voice entry"
    merchant_label = (
        (slots.get("merchant") and str(slots["merchant"]).strip())
        or (slots.get("category_hint") and str(slots["category_hint"]).strip().title())
        or (_heuristic_parse(transcript).get("merchant"))
        or ("Salary" if ttype == TransactionType.INCOME else "Voice entry")
    )

    description = (slots.get("note") or transcript.strip())[:500]

    # Build the recurrence sub-object iff the LLM detected a cadence.
    # start_date defaults to today; the modal can override (move forward
    # for "schedule for later", same-day for "log + recur from today").
    recurrence_obj: VoiceCommandRecurrence | None = None
    rec = slots.get("recurrence")
    if isinstance(rec, dict) and rec.get("frequency"):
        try:
            freq = RecurrenceFrequency(str(rec["frequency"]).lower())
        except ValueError:
            freq = None
        try:
            interval = max(1, int(rec.get("interval") or 1))
        except (TypeError, ValueError):
            interval = 1
        if freq is not None:
            recurrence_obj = VoiceCommandRecurrence(
                frequency=freq,
                interval=interval,
                start_date=await local_time.today_of(session, user_id),
            )

    try:
        response.draft = VoiceCommandDraft(
            account_id=account.id,
            category_id=(category.id if category else None),
            merchant_name=merchant_label,
            amount=amount,
            transaction_type=ttype,
            payment_method=PaymentMethod.CARD,
            description=description,
            occurred_at=datetime.now(UTC),
            recurrence=recurrence_obj,
        )
    except PydanticValidationError as exc:
        logger.warning("voice draft validation failed: %s", exc)
        response.error = "Sorry, that voice command couldn't be parsed cleanly."
        return await _agent_handoff(session, user_id, response, confidence=0.2)

    # Soft heuristic confidence: we got an amount + a non-fallback merchant.
    # "Voice entry" is the catch-all when the LLM gave nothing usable, so
    # treat that as low confidence even if everything else parsed.
    if merchant_label == "Voice entry":
        return await _agent_handoff(session, user_id, response, confidence=0.4)
    response.confidence = 0.9
    return response


def _receipt_time(raw: object, tz_name: str) -> datetime:
    """The receipt's own date and time, in UTC. A receipt prints local time
    without a zone, so it is read in the user's timezone. A date alone is
    taken as midday, so no timezone can move it to another day. Missing,
    unreadable or future values give now."""
    now = datetime.now(UTC)
    text = str(raw or "").strip()
    if not text:
        return now
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return now
    if len(text) <= 10:
        when = when.replace(hour=12)
    if when.tzinfo is None:
        try:
            when = when.replace(tzinfo=ZoneInfo(tz_name))
        except (ZoneInfoNotFoundError, ValueError):
            when = when.replace(tzinfo=UTC)
    when = when.astimezone(UTC)
    return now if when > now + timedelta(days=1) else when


async def draft_from_receipt(
    session: AsyncSession,
    user: User,
    receipt: dict[str, Any],
    *,
    transcript: str,
) -> VoiceParseResponse:
    """Build the draft straight from a scanned receipt's fields (see
    ai_service.RECEIPT_SYSTEM), keeping its date, payment method and
    category. NO DB WRITES."""
    account = await _pick_account(session, user.id)
    response = VoiceParseResponse(
        intent="add_transaction",
        transcript=transcript,
        currency=account.currency if account else user.preferred_currency,
    )
    if account is None:
        response.error = "No active account to attach this transaction to."
        return response
    try:
        amount = Decimal(str(receipt.get("amount"))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, ValueError):
        amount = Decimal(0)
    if amount <= 0:
        response.error = "Couldn't read the total on this receipt."
        return response

    try:
        ttype = TransactionType(str(receipt.get("transaction_type") or "expense"))
    except ValueError:
        ttype = TransactionType.EXPENSE
    try:
        method = PaymentMethod(str(receipt.get("payment_method") or "card").lower())
    except ValueError:
        method = PaymentMethod.CARD
    category = await _pick_category(session, user.id, receipt.get("category_hint"))
    merchant = str(receipt.get("merchant_name") or "").strip()[:200] or "Receipt"
    description = str(receipt.get("description") or "").strip()[:500] or None

    response.draft = VoiceCommandDraft(
        account_id=account.id,
        category_id=category.id if category else None,
        merchant_name=merchant,
        amount=amount,
        transaction_type=ttype,
        payment_method=method,
        description=description,
        occurred_at=_receipt_time(receipt.get("occurred_at"), user.timezone),
    )
    response.confidence = 0.9 if receipt.get("confidence") == "high" else 0.7
    return response


async def _agent_handoff(
    session: AsyncSession,
    user_id: uuid.UUID,
    response: VoiceParseResponse,
    *,
    confidence: float | None,
) -> VoiceParseResponse:
    """Flip the response into an agent_handoff. Creates an agent session
    so the frontend can attach to it without a second round-trip. The
    request-scoped session commits the row at end-of-request (via
    get_session in app.core.database)."""
    chat = await agent_service.create_session(
        session,
        user_id,
        title=response.transcript[:80] if response.transcript else None,
    )
    response.agent_session_id = chat.id
    response.confidence = confidence
    response.intent = "agent_handoff"
    return response


async def commit_voice_command(
    session: AsyncSession,
    user_id: uuid.UUID,
    draft: VoiceCommandDraft,
) -> VoiceCommitResponse:
    """Persist a VoiceCommandDraft.

    Outcomes:
      - no recurrence → 1 txn (unlinked)
      - recurrence with start_date <= today → 1 rule + 1 txn (linked, the
        rule's inline-materialized first occurrence)
      - recurrence with start_date > today → 1 rule (future) + 1 standalone
        unlinked txn for the current expense the user is logging now
    """
    # Ownership check on account.
    owner_ok = await session.scalar(
        select(Account.id).where(
            Account.id == draft.account_id,
            Account.user_id == user_id,
            Account.is_active.is_(True),
        )
    )
    if not owner_ok:
        raise NotFoundError("Account", str(draft.account_id))

    txn_create = TransactionCreate(
        account_id=draft.account_id,
        merchant_name=draft.merchant_name,
        category_id=draft.category_id,
        amount=draft.amount,
        transaction_type=draft.transaction_type,
        payment_method=draft.payment_method,
        description=draft.description,
        occurred_at=draft.occurred_at,
    )

    if draft.recurrence is None:
        # Plain one-off.
        txn = await transaction_service.create_transaction(session, user_id, txn_create)
        await session.commit()
        return VoiceCommitResponse(transaction=txn, recurring=None)

    # Recurring path. Build the rule. start_date drives whether the rule
    # also inline-materializes its first occurrence.
    rule_data = RecurringCreate(
        account_id=draft.account_id,
        merchant_name=draft.merchant_name,
        category_id=draft.category_id,
        amount=draft.amount,
        transaction_type=draft.transaction_type,
        payment_method=draft.payment_method,
        description=draft.description,
        frequency=draft.recurrence.frequency,
        interval=draft.recurrence.interval,
        start_date=draft.recurrence.start_date,
    )
    rule, first_txn = await recurring_service.create_recurring(session, user_id, rule_data)

    if first_txn is None:
        # Rule scheduled to start later. The user is logging today's
        # expense NOW, so persist that as a standalone (unlinked) txn.
        # The rule will start firing on its own when start_date arrives.
        first_txn = await transaction_service.create_transaction(session, user_id, txn_create)

    await session.commit()
    return VoiceCommitResponse(transaction=first_txn, recurring=rule)
