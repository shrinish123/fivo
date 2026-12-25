"""Multi-turn eval for the chat agent's context (D4 on the design board).

Each case is a chat on a fresh demo account, played turn by turn against a
running backend (local, never production). The check applies to the last
reply:

- ``number``: a figure in the reply is within 1 of the truth, worked out
  from the account's own rows (``forbid`` / ``forbid_truth``: a figure
  that must not appear, like the value a correction replaced);
- ``tool``: the last turn called that tool;
- ``judge``: Haiku reads the last question, the reply and the tools that
  turn called, against the case's criterion.

``@N`` in a case's turns stands for N filler questions from the file's
list. Model spend is read from ``llm_calls`` for each demo user, plus the
judge's own calls, and the run stops before a case once ``--cap`` dollars
are spent.

    python scripts/context_eval.py --base http://127.0.0.1:8005 \
        --cases scripts/context_eval_cases.json --cap 1.0 --out /tmp/run.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from app.config import settings  # noqa: E402
from app.core.database import async_session_factory  # noqa: E402

JUDGE_MODEL = "claude-haiku-5-5"
# What one chat turn may cost, to hold against the cap before a case runs:
# well above the ~$0.002 a long-chat turn measured on Haiku.
PER_TURN_ESTIMATE = 0.004
# Turn errors that say the providers were busy or the server failed, not
# that the agent got something wrong: not scored.
INFRA_CODES = {"model_rate_limited", "model_quota_daily", "internal"}
# Haiku 5.5, per million tokens.
JUDGE_PRICE_IN, JUDGE_PRICE_OUT = 0.10, 0.50


@dataclass
class TurnLog:
    said: str
    reply: str = ""
    tools: list[str] = field(default_factory=list)
    error: str | None = None
    ms: int = 0


@dataclass
class CaseResult:
    id: str
    kind: str
    ok: bool | None = None
    why: str = ""
    turns: list[TurnLog] = field(default_factory=list)
    cost: float = 0.0
    tokens_in: int = 0
    calls: int = 0
    # Set when the case could not be played or checked: left out of the score.
    infra: str | None = None
    truth: str | None = None
    day: str = field(default_factory=lambda: date.today().isoformat())


# ---------------------------------------------------------------------------
# Playing a chat
# ---------------------------------------------------------------------------


def expand(turns: list[str], fillers: list[str], offset: int) -> list[str]:
    out: list[str] = []
    k = offset
    for t in turns:
        m = re.fullmatch(r"@(\d+)", t)
        if not m:
            out.append(t)
            continue
        for _ in range(int(m.group(1))):
            out.append(fillers[k % len(fillers)])
            k += 1
    return out


async def say(
    client: httpx.AsyncClient, token: str, session_id: str | None, said: str
) -> tuple[TurnLog, str | None]:
    log = TurnLog(said)
    started = time.monotonic()
    body: dict[str, Any] = {"content": said}
    if session_id:
        body["session_id"] = session_id
    async with client.stream(
        "POST",
        "/api/v1/agent/messages",
        json=body,
        headers={"Authorization": f"Bearer {token}"},
        timeout=120,
    ) as r:
        if r.status_code != 200:
            log.error = f"HTTP {r.status_code}"
            return log, session_id
        event = ""
        async for line in r.aiter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event == "message.created":
                    session_id = data.get("session_id") or session_id
                elif event == "text.delta":
                    log.reply += data.get("delta", "")
                elif event == "tool.start":
                    log.tools.append(data.get("name", "?"))
                elif event == "card.proposal":
                    log.tools.append("(card)")
                elif event == "error":
                    code = data.get("code") or "error"
                    # Capacity and server faults are not the agent's answer.
                    prefix = "INFRA " if code in INFRA_CODES else ""
                    log.error = f"{prefix}{code}: {data.get('message') or ''}"
    log.ms = round((time.monotonic() - started) * 1000)
    return log, session_id


# ---------------------------------------------------------------------------
# Truth from the account's rows
# ---------------------------------------------------------------------------


@dataclass
class Account:
    user_id: uuid.UUID
    tz: ZoneInfo
    rows: list[dict[str, Any]]  # every transaction: merchant, category, amount, type, at
    budget: Decimal | None  # the overall monthly budget

    @property
    def today(self) -> date:
        return datetime.now(self.tz).date()

    def month(self) -> list[dict[str, Any]]:
        first = self.today.replace(day=1)
        return [r for r in self.rows if r["at"].astimezone(self.tz).date() >= first]

    def spend(self, rows: list[dict[str, Any]]) -> Decimal:
        return sum((r["amount"] for r in rows if r["type"] == "expense"), Decimal(0))


async def load_account(user_id: uuid.UUID) -> Account:
    async with async_session_factory() as s:
        tz = (
            await s.execute(text("select timezone from users where id = :u"), {"u": user_id})
        ).scalar_one()
        rows = (
            await s.execute(
                text(
                    "select t.merchant_name, c.name as category, t.amount, t.transaction_type, "
                    "t.occurred_at "
                    "from transactions t left join categories c on c.id = t.category_id "
                    "where t.user_id = :u"
                ),
                {"u": user_id},
            )
        ).all()
        budget = (
            await s.execute(
                text(
                    "select amount from budgets where user_id = :u and category_id is null "
                    "and is_active and period = 'monthly' limit 1"
                ),
                {"u": user_id},
            )
        ).scalar()
    return Account(
        user_id,
        ZoneInfo(tz or "UTC"),
        [
            {"merchant": m, "category": c, "amount": Decimal(a), "type": k, "at": at}
            for m, c, a, k, at in rows
        ],
        Decimal(budget) if budget is not None else None,
    )


def truth(acct: Account, spec: str) -> Decimal:
    name, _, arg = spec.partition(":")
    month = acct.month()
    if name == "const":
        return Decimal(arg)
    if name == "month_spend":
        return acct.spend(month)
    if name == "month_spend_minus":
        return acct.spend([r for r in month if r["merchant"] != arg])
    if name == "category_month":
        return acct.spend([r for r in month if r["category"] == arg])
    if name == "category_month_minus":
        cat, _, merchant = arg.partition(":")
        return acct.spend([r for r in month if r["category"] == cat and r["merchant"] != merchant])
    if name == "budget_left":
        assert acct.budget is not None
        return acct.budget - acct.spend(month)
    if name == "budget_left_minus":
        assert acct.budget is not None
        return acct.budget - acct.spend(month) - Decimal(arg)
    if name == "largest_of_last":
        spends = [r for r in acct.rows if r["type"] == "expense"]
        recent = sorted(spends, key=lambda r: r["at"], reverse=True)[: int(arg)]
        return max(r["amount"] for r in recent)
    raise ValueError(f"unknown truth {spec}")


_NUM = re.compile(r"(?<![\w])(?<!\d\.)(?<!\d,)(\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(\d+))?")


def figures(reply: str) -> list[Decimal]:
    out = []
    for whole, frac in _NUM.findall(reply):
        out.append(Decimal(whole.replace(",", "") + (f".{frac}" if frac else "")))
    return out


def placeholders(acct: Account) -> dict[str, str]:
    today = acct.today
    nxt = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    return {
        "next_month_first": nxt.strftime("%-d %B %Y"),
        "card_due": (today + timedelta(days=5)).strftime("%-d %B %Y"),
    }


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


async def judge(criterion: str, last: TurnLog) -> tuple[bool, str, float]:
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=2)
    prompt = (
        "You grade one reply from a personal-finance chat assistant against a criterion.\n\n"
        f"User's message:\n{last.said}\n\nAssistant's reply:\n{last.reply}\n\n"
        f"Tools the assistant called this turn: {', '.join(last.tools) or 'none'}\n\n"
        f"Criterion: {criterion}\n\n"
        'Answer with one JSON object only: {"pass": true or false, "why": "one short sentence"}'
    )
    msg = await client.messages.create(
        model=JUDGE_MODEL,
        max_tokens=1024,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": prompt}],
    )
    out = "".join(b.text for b in msg.content if b.type == "text")
    cost = (
        msg.usage.input_tokens * JUDGE_PRICE_IN + msg.usage.output_tokens * JUDGE_PRICE_OUT
    ) / 1e6
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        return False, f"judge gave no verdict: {out[:120]}", cost
    v = json.loads(m.group(0))
    return bool(v.get("pass")), str(v.get("why", "")), cost


async def check(case: dict[str, Any], acct: Account, last: TurnLog) -> tuple[bool, str, float]:
    c = case["check"]
    if last.error:
        return False, f"turn failed: {last.error}", 0.0
    if c["type"] == "tool":
        ok = c["name"] in last.tools
        return ok, f"tools {last.tools}", 0.0
    if c["type"] == "number":
        want = truth(acct, c["truth"])
        got = figures(last.reply)
        bad = [Decimal(x) for x in c.get("forbid", [])]
        if "forbid_truth" in c:
            bad.append(truth(acct, c["forbid_truth"]))
        hit = any(abs(g - want) <= 1 for g in got)
        wrong = [b for b in bad if any(abs(g - b) <= 1 for g in got) and abs(b - want) > 1]
        if hit and wrong:
            # Both figures are in the reply: fine when the forbidden one is
            # only context ("you first said 4,000"), not the answer.
            listed = ", ".join(str(w) for w in wrong)
            ok, why, cost = await judge(
                f"The reply gives {want} as its answer. It may mention {listed} only as "
                "context, such as the value the user corrected or a total that includes "
                "what the user asked to leave out. It fails if it presents "
                f"{listed} as the answer, or leaves unclear which figure is the answer.",
                last,
            )
            return ok, f"want {want}, also said {listed}; judge: {why}", cost
        ok = hit and not wrong
        why = (
            f"want {want}"
            + (f", also said forbidden {wrong}" if wrong else "")
            + f"; reply figures {got[:8]}"
        )
        return ok, why, 0.0
    if c["type"] == "judge":
        criterion = c["criterion"].format(**placeholders(acct))
        return await judge(criterion, last)
    raise ValueError(c["type"])


async def spend_of(user_id: uuid.UUID) -> tuple[float, int, int]:
    """What the user's model calls cost. The gateway writes its rows after
    the reply, so this waits until the count stops changing."""
    last: tuple[float, int, int] | None = None
    for _ in range(10):
        now = await _spend_row(user_id)
        if last is not None and now[2] == last[2] and now[2] > 0:
            return now
        last = now
        await asyncio.sleep(1.0)
    assert last is not None
    return last


async def _spend_row(user_id: uuid.UUID) -> tuple[float, int, int]:
    async with async_session_factory() as s:
        row = (
            await s.execute(
                text(
                    "select coalesce(sum(coalesce(list_cost, cost)), 0), "
                    "coalesce(sum(tokens_in), 0), count(*) "
                    "from llm_calls where user_id = :u"
                ),
                {"u": user_id},
            )
        ).one()
    return float(row[0]), int(row[1]), int(row[2])


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------


async def run_case(base: str, case: dict[str, Any], fillers: list[str], offset: int) -> CaseResult:
    res = CaseResult(case["id"], case["kind"])
    user_id: uuid.UUID | None = None
    judge_cost = 0.0
    try:
        async with httpx.AsyncClient(base_url=base) as client:
            r = await client.post("/api/v1/auth/demo", timeout=60)
            r.raise_for_status()
            token = r.json()["access_token"]
            user_id = uuid.UUID(r.json()["user"]["id"])
            session_id: str | None = None
            for said in expand(case["turns"], fillers, offset):
                log, session_id = await say(client, token, session_id, said)
                res.turns.append(log)
                if log.error:
                    # The agent's own error (a provider refusing the
                    # history, every target too large) is what this eval
                    # exists to catch: a fail. Only a failed request is
                    # not the agent's doing.
                    why = f"turn {len(res.turns)} failed: {log.error}"
                    if log.error.startswith(("HTTP", "INFRA")):
                        res.infra = why
                    else:
                        res.ok, res.why = False, why
                    return res
        acct = await load_account(user_id)
        res.truth = str(truth(acct, case["check"]["truth"])) if "truth" in case["check"] else None
        res.ok, res.why, judge_cost = await check(case, acct, res.turns[-1])
    except Exception as exc:  # noqa: BLE001 — one broken case doesn't end the run
        res.infra = f"crashed: {exc!r}"
    finally:
        if user_id is not None:
            res.cost, res.tokens_in, res.calls = await spend_of(user_id)
        res.cost += judge_cost
    return res


async def regrade(args: argparse.Namespace) -> None:
    data = json.loads(Path(args.cases).read_text())
    by_id = {c["id"]: c for c in data["cases"]}
    saved = json.loads(Path(args.regrade).read_text())
    async with httpx.AsyncClient(base_url=args.base) as client:
        r = await client.post("/api/v1/auth/demo", timeout=60)
        r.raise_for_status()
        acct = await load_account(uuid.UUID(r.json()["user"]["id"]))
    passed, spent = 0, 0.0
    days = {res.get("day") for res in saved["results"]}
    if days != {date.today().isoformat()}:
        print(f"note: run made on {sorted(d or '?' for d in days)}; figures are today's")
    for res in saved["results"]:
        if not res["turns"] or res["id"] not in by_id or res.get("infra"):
            continue
        last = TurnLog(**res["turns"][-1])
        ok, why, cost = await check(by_id[res["id"]], acct, last)
        spent += cost
        passed += ok
        res["ok"], res["why"] = ok, why
        print(f"{'PASS' if ok else 'FAIL'} {res['id']:4} | {why[:170]}", flush=True)
    print(f"\n{passed}/{len(saved['results'])} passed on re-grade, judge ${spent:.4f}")
    Path(args.out).write_text(json.dumps(saved, indent=1, default=str))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8005")
    ap.add_argument("--cases", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument(
        "--cap",
        type=float,
        required=True,
        help="stop before a case once this many dollars are spent",
    )
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--out", required=True)
    ap.add_argument(
        "--regrade",
        help="check the replies saved in this run file again (no chat model calls), "
        "against a fresh demo account's figures",
    )
    args = ap.parse_args()
    if args.regrade:
        await regrade(args)
        return

    data = json.loads(Path(args.cases).read_text())
    cases = [c for c in data["cases"] if not args.only or c["id"] in args.only.split(",")]
    results: list[CaseResult] = []
    spent = 0.0
    sem = asyncio.Semaphore(args.concurrency)
    stopped: list[str] = []

    reserved = 0.0

    async def one(i: int, case: dict[str, Any]) -> None:
        nonlocal spent, reserved
        # A case is held to what it may cost before it starts, so cases
        # running side by side can't take the run past the cap.
        estimate = PER_TURN_ESTIMATE * len(expand(case["turns"], data["fillers"], 0))
        async with sem:
            if spent + reserved + estimate > args.cap:
                stopped.append(case["id"])
                return
            reserved += estimate
            try:
                res = await run_case(args.base, case, data["fillers"], offset=i * 3)
            finally:
                reserved -= estimate
            spent += res.cost
            results.append(res)
            mark = "INFRA" if res.infra else ("PASS" if res.ok else "FAIL")
            if res.infra:
                res.why = res.infra
            print(
                f"{mark} {res.id:4} {res.kind:16} turns={len(res.turns):2} calls={res.calls:3} "
                f"in={res.tokens_in:7} ${res.cost:.4f} | {res.why[:150]}",
                flush=True,
            )

    await asyncio.gather(*(one(i, c) for i, c in enumerate(cases)))
    results.sort(key=lambda r: r.id)
    scored = [r for r in results if not r.infra]
    passed = sum(1 for r in scored if r.ok)
    infra = [r.id for r in results if r.infra]
    print(
        f"\n{passed}/{len(scored)} passed, ${spent:.4f} spent"
        + (f"; not scored (infra): {infra}" if infra else "")
        + (f"; not run (cap): {stopped}" if stopped else "")
    )
    Path(args.out).write_text(
        json.dumps(
            {
                "spent": spent,
                "stopped": stopped,
                "results": [
                    r.__dict__ | {"turns": [t.__dict__ for t in r.turns]} for r in results
                ],
            },
            indent=1,
            default=str,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
