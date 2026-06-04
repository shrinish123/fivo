"""Turn a transcript into a structured command (and optionally execute it)."""

from __future__ import annotations

import json
import logging
import re
import uuid
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.category import Category
from app.schemas.recurring import (
    RecurrenceFrequency,
    RecurringCreate,
)
from app.schemas.transaction import (
    PaymentMethod,
    TransactionCreate,
    TransactionType,
)
from app.services import ai_service, recurring_service, transaction_service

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
    "a", "an", "the", "for", "at", "to", "from", "of", "on", "in", "and",
    "or", "with", "my", "i", "spent", "paid", "bought", "got", "ordered",
    "order", "expense", "income", "salary", "credit", "credited", "refund",
    "received", "earned", "today", "yesterday", "tomorrow",
}


_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12,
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
        if n_raw.isdigit():
            n = int(n_raw)
        else:
            n = _NUMBER_WORDS.get(n_raw, 0)
        if n >= 1:
            freq = (
                "daily" if unit.startswith("day")
                else "weekly" if unit.startswith("week")
                else "monthly" if unit.startswith("month")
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
        r"(?:for|at|to|from|of|on)\s+([A-Za-z][A-Za-z0-9 &'\-]{1,40})", text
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
            if result.get("intent") == "add_transaction" and not result.get(
                "recurrence"
            ):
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


async def execute_command(
    session: AsyncSession,
    user_id: uuid.UUID,
    transcript: str,
    *,
    user_default_currency: str = "USD",
) -> dict[str, Any]:
    """Parse + (best-effort) create a transaction. Returns:
        { intent, slots, transaction (optional), error (optional) }
    """
    # Fetch this user's visible categories (default + their own) up front so
    # the LLM can pick `category_hint` verbatim from the real list. Without
    # this, the LLM invented names like "Coffee" that _pick_category's
    # substring search could never match against "Food & Dining".
    cat_name_rows = await session.execute(
        select(Category.name).where(
            (Category.user_id == user_id) | (Category.user_id.is_(None))
        )
    )
    allowed_category_names = list(cat_name_rows.scalars().all())

    slots = await parse_intent(
        transcript, allowed_categories=allowed_category_names
    )
    intent = slots.get("intent")
    out: dict[str, Any] = {"intent": intent, "slots": slots, "transaction": None}

    if intent != "add_transaction":
        return out

    raw_amount = slots.get("amount")
    if raw_amount is None or raw_amount <= 0:
        out["error"] = "Could not determine an amount."
        return out

    # Coerce to a 2-decimal Decimal. LLMs sometimes hand back high-precision
    # floats (e.g. 235439.4391) that violate `TransactionCreate.amount`'s
    # decimal_places=2 constraint and would 500 the request otherwise.
    try:
        amount = Decimal(str(raw_amount)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, ValueError):
        out["error"] = f"Could not parse amount '{raw_amount}'."
        return out
    if amount <= 0:
        out["error"] = "Could not determine an amount."
        return out

    account = await _pick_account(session, user_id)
    if account is None:
        out["error"] = "No active account to attach this transaction to."
        return out

    category = await _pick_category(session, user_id, slots.get("category_hint"))
    txn_type = slots.get("transaction_type") or "expense"

    try:
        ttype = TransactionType(txn_type)
    except ValueError:
        ttype = TransactionType.EXPENSE

    # Merchant fallback chain:
    #   1) LLM-extracted merchant
    #   2) LLM-extracted category hint (e.g. "Dinner" if user said "of dinner")
    #   3) Heuristic re-parse from transcript (catches "of/on X" + first
    #      content word patterns)
    #   4) Income default ("Salary") or generic "Voice entry"
    merchant_label = (
        (slots.get("merchant") and str(slots["merchant"]).strip())
        or (slots.get("category_hint") and str(slots["category_hint"]).strip().title())
        or (_heuristic_parse(transcript).get("merchant"))
        or ("Salary" if ttype == TransactionType.INCOME else "Voice entry")
    )

    description = (slots.get("note") or transcript.strip())[:500]
    recurrence = slots.get("recurrence")

    # Recurring path — when the user explicitly mentioned a cadence we set up
    # a rule AND (per the user's default) log today's occurrence as the first
    # transaction. The frontend confirm modal can still surface this and let
    # the user opt out before sending.
    if isinstance(recurrence, dict) and recurrence.get("frequency"):
        try:
            freq = RecurrenceFrequency(str(recurrence["frequency"]).lower())
        except ValueError:
            freq = None
        try:
            interval = max(1, int(recurrence.get("interval") or 1))
        except (TypeError, ValueError):
            interval = 1

        if freq is not None:
            try:
                rule_data = RecurringCreate(
                    account_id=account.id,
                    merchant_name=merchant_label,
                    category_id=(category.id if category else None),
                    amount=amount,
                    transaction_type=ttype,
                    payment_method=PaymentMethod.CARD,
                    description=description,
                    frequency=freq,
                    interval=interval,
                    log_first_occurrence=True,
                )
                rule, first_txn = await recurring_service.create_recurring(
                    session, user_id, rule_data
                )
            except PydanticValidationError as exc:
                logger.warning("voice recurring validation failed: %s", exc)
                out["error"] = (
                    "Sorry, that recurring command couldn't be parsed cleanly."
                )
                return out

            await session.commit()
            out["recurring"] = json.loads(rule.model_dump_json())
            # Surface the materialized first transaction so the modal can
            # offer edit + discard alongside the rule.
            if first_txn is not None:
                out["transaction"] = json.loads(first_txn.model_dump_json())
            out["currency"] = account.currency
            return out

    try:
        create = TransactionCreate(
            account_id=account.id,
            merchant_name=merchant_label,
            category_id=(category.id if category else None),
            amount=amount,
            transaction_type=ttype,
            description=description,
        )
    except PydanticValidationError as exc:
        # Surface schema errors as a user-facing message instead of 500ing
        logger.warning("voice command validation failed: %s", exc)
        out["error"] = "Sorry, that voice command couldn't be parsed cleanly."
        return out

    txn = await transaction_service.create_transaction(session, user_id, create)
    await session.commit()

    out["transaction"] = json.loads(txn.model_dump_json())
    # Single-currency mode: the amount is always in the account's currency.
    # We no longer detect a spoken currency — see voice_command_service prompt.
    out["currency"] = account.currency
    return out
