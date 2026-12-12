"""A/B eval of tool descriptions: does the model still pick the right tool
with the right arguments when the descriptions are trimmed?

Scores only the FIRST model call of a turn (which tool, which args), with
the same prompt, routing and fake month snapshot as production. No tool
runs and no database is needed, so a case costs one Groq call.

A case passes when:
- the first call is one of ``expect`` ("none" = answer without a tool);
  when an expected tool wasn't offered by routing, ``search_tools`` passes;
- its args validate against the tool's pydantic model, and match the
  case's ``args`` checks (``items.0.amount`` is a path into the args,
  ``items.#`` a list's length; ``key~`` contains, ``key^`` starts with,
  case-insensitive; a list means any of its values; ``{yesterday}`` is
  the day before the prompt's today);
- it doesn't call a tool that needs an id it can't have yet (that's an
  invented id).

    python scripts/tool_eval.py --variant both --model openai/gpt-oss-20b
    python scripts/tool_eval.py --variant both --model all --only log_expense,week_compare

Paced by Groq's rate-limit headers; stops cleanly on the daily quota.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent import tool_routing  # noqa: E402
from app.agent.system_prompt import UserContext, agent_prompt, filing_block  # noqa: E402
from app.agent.tool_registry import REGISTRY  # noqa: E402
from app.agent.tool_schemas import tool_definition  # noqa: E402
from app.agent.tools import when  # noqa: E402
from app.config import settings  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from tool_eval_trimmed import trim  # noqa: E402

HERE = Path(__file__).parent
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")
# The real date, not a fixed one: gpt-oss hosts tell the model the actual
# current date, and a made-up "today" in the prompt then disagrees with it.
TODAY = date.today()


def snapshot(today: date) -> str:
    # Income is deliberately not 85000: the log_income case says "got my
    # salary of 85000", and a summary already showing it reads as recorded.
    return (
        f"THIS MONTH ({today:%B %Y}, day 1-{today.day}, in the user's currency)\n"
        "- Spent 23728, income 12000, 42 transactions\n"
        "- Biggest spending categories, in order: 1. Housing 15000, 2. Food & Dining 3241, "
        "3. Transport 1450 (the other 4 categories together: 4037)"
    )


# What the chat prompt says about the user's categories and merchant rules.
FILING = filing_block(
    [
        "Bills & Utilities",
        "Entertainment",
        "Food & Dining",
        "Groceries",
        "Health",
        "Housing",
        "Other",
        "Shopping",
        "Transport",
    ],
    [("Uber", "Transport")],
)
# The prompt's own headings. A reply that names one has quoted its notes
# ("THIS MONTH shows your top categories...").
HEADINGS = ("THIS MONTH", "USER CONTEXT", "FILING", "DRAFTS SO FAR")


SNAPSHOT = snapshot(TODAY)
PREVIOUS_REPLY = "Here's the draft. Review it and tap Save to add it."
# Tools that act on a specific existing record: calling one first means the
# model invented the id.
NEEDS_ID = {
    "get_transaction",
    "propose_update_transaction",
    "propose_delete_transaction",
    "propose_distribute_transaction",
    "propose_clear_distribution",
    "propose_pause_recurring",
    "propose_cancel_recurring",
    "propose_update_recurring",
}


class DailyQuotaError(Exception):
    pass


def tools_for(names: list[str], variant: str) -> list[dict[str, Any]]:
    defs = [tool_definition(n) for n in names]
    if variant == "trimmed":
        defs = [trim(d) for d in defs]
    return [*defs, tool_routing.SEARCH_TOOLS_DEFINITION]


def first_call(case: dict[str, Any], variant: str, model: str) -> dict[str, Any]:
    names = tool_routing.select_tools(case["prompt"], case.get("previous", ""))
    tools = tools_for(names, variant)
    ctx = UserContext(first_name="Asha", preferred_currency="INR", today=TODAY)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": agent_prompt(ctx, SNAPSHOT, FILING)}
    ]
    if case.get("previous"):
        messages += [
            {"role": "user", "content": case["previous"]},
            # What the agent really says after drafting; a bare "Done." made
            # Haiku (rightly) doubt that anything had been drafted.
            {"role": "assistant", "content": case.get("previous_reply", PREVIOUS_REPLY)},
        ]
    messages.append({"role": "user", "content": case["prompt"]})
    payload = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": 0.2,
        "reasoning_effort": "low",
        "max_completion_tokens": 800,
    }
    while True:
        r = httpx.post(
            f"{GROQ_BASE_URL}/chat/completions",
            json=payload,
            headers={"Authorization": f"Bearer {settings.groq_api_key}"},
            timeout=90,
        )
        if r.status_code == 429:
            if "per day" in r.text or "(TPD)" in r.text:
                raise DailyQuotaError(model)
            m = re.search(r"try again in ([\d.]+)s", r.text)
            time.sleep(float(m.group(1)) + 1 if m else 15)
            continue
        break
    _pace(r)
    out: dict[str, Any] = {
        "offered": names,
        "tool_def_chars": len(json.dumps(tools, separators=(",", ":"))),
    }
    body = r.json()
    if r.status_code == 200:
        msg = body["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        out["prompt_tokens"] = body["usage"]["prompt_tokens"]
        if calls:
            fn = calls[0]["function"]
            out["tool"], out["raw_args"] = fn["name"], fn.get("arguments") or "{}"
        else:
            out["tool"], out["text"] = "none", (msg.get("content") or "")[:600]
        return out
    err = body.get("error") or {}
    gen = err.get("failed_generation")
    if err.get("code") == "tool_use_failed" and gen:
        # Groq refused the call against the schema; production still runs
        # it through the args model, so score it the same way.
        try:
            call = json.loads(gen)
            out["tool"], out["raw_args"] = call["name"], json.dumps(call.get("arguments") or {})
            out["groq_rejected"] = True
            return out
        except (ValueError, KeyError):
            pass
    out["tool"], out["error"] = "error", f"{r.status_code} {str(err)[:160]}"
    return out


def _pace(r: httpx.Response) -> None:
    """Wait for the per-minute token bucket to refill instead of hitting 429s."""
    remaining = r.headers.get("x-ratelimit-remaining-tokens")
    reset = r.headers.get("x-ratelimit-reset-tokens", "")
    if remaining is not None and int(remaining) < 3000:
        m = re.match(r"(?:(\d+)m)?([\d.]+)s", reset)
        wait = (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else 20
        time.sleep(min(wait, 60) + 0.5)


def score(case: dict[str, Any], res: dict[str, Any]) -> tuple[bool, str]:
    tool = re.split(r"[.:]", res["tool"])[-1].removeprefix("tool_")
    expect = case["expect"]
    if tool == tool_routing.SEARCH_TOOLS and any(
        t != "none" and t not in res["offered"] for t in expect
    ):
        return True, "searched for an unoffered tool"
    if tool in NEEDS_ID and tool not in expect:
        return False, f"invented an id: called {tool} first"
    if tool not in expect:
        return False, f"called {tool}, expected {'/'.join(expect)}"
    if tool == "none":
        quoted = [h for h in HEADINGS if h in res.get("text", "")]
        return (False, f"reply names its notes: {quoted[0]}") if quoted else (True, "")
    try:
        args = json.loads(res.get("raw_args") or "{}")
    except json.JSONDecodeError:
        return False, "args not JSON"
    # Date arguments are the user's words; they are checked as the dates
    # they resolve to, the way dispatch resolves them.
    noon = datetime(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=UTC)
    try:
        parsed = REGISTRY[tool].args_model.model_validate(
            args, context=when.context(noon, [case["prompt"]])
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"args invalid: {str(exc).splitlines()[-1][:120]}"
    args = parsed.model_dump(mode="json")
    for key, want in case.get("args", {}).get(tool, {}).items():
        field = key.rstrip("~^")
        got = _at(args, field)
        if isinstance(want, str):
            want = want.replace("{yesterday}", (TODAY - timedelta(days=1)).isoformat())
            want = want.replace("{month_start}", TODAY.replace(day=1).isoformat())
        if isinstance(want, list):  # any of these values is right
            ok = got in want
        elif key.endswith("~"):
            ok = isinstance(got, str) and want.lower() in got.lower()
        elif key.endswith("^"):
            ok = isinstance(got, str) and got.startswith(want)
        elif isinstance(want, (int, float)) and not isinstance(want, bool):
            ok = got is not None and float(got) == float(want)
        else:
            ok = got == want
        if not ok:
            return False, f"{field}={got!r}, wanted {want!r}"
    return True, ""


def _at(args: Any, path: str) -> Any:
    """``items.0.amount`` → args["items"][0]["amount"]; None when absent.
    ``items.#`` is the number of items."""
    got = args
    for part in path.split("."):
        if part == "#":
            return len(got) if isinstance(got, list) else None
        if isinstance(got, list):
            got = got[int(part)] if part.isdigit() and int(part) < len(got) else None
        elif isinstance(got, dict):
            got = got.get(part)
        else:
            return None
    return got


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["current", "trimmed", "both"], default="both")
    ap.add_argument("--model", default="all", help="a Groq model id, or 'all'")
    ap.add_argument("--only", default="", help="comma-separated case ids")
    ap.add_argument("--out", default="tool_eval_results.jsonl")
    ap.add_argument("--repeats", type=int, default=1, help="samples per case and variant")
    ap.add_argument("--today", default="", help="YYYY-MM-DD given as today (default: real date)")
    a = ap.parse_args()
    if a.today:
        global TODAY, SNAPSHOT
        TODAY = date.fromisoformat(a.today)
        SNAPSHOT = snapshot(TODAY)

    cases = json.loads((HERE / "tool_eval_cases.json").read_text())
    if a.only:
        cases = [c for c in cases if c["id"] in a.only.split(",")]
    variants = ["current", "trimmed"] if a.variant == "both" else [a.variant]
    variants = variants * a.repeats
    models = list(MODELS) if a.model == "all" else [a.model]

    rows = []
    with open(a.out, "a") as out:
        for model in models:
            for case in cases:
                for variant in variants:
                    try:
                        res = first_call(case, variant, model)
                    except DailyQuotaError:
                        print(f"daily token quota reached on {model}; stopping this model")
                        break
                    ok, why = score(case, res)
                    row = {
                        "model": model,
                        "variant": variant,
                        "case": case["id"],
                        "ok": ok,
                        "why": why,
                        **res,
                    }
                    rows.append(row)
                    out.write(json.dumps(row) + "\n")
                    print(
                        f"{model.split('/')[-1]:13s} {variant:8s} {case['id']:22s} "
                        f"{'PASS' if ok else 'FAIL'} {res['tool']:30s} {why}"
                    )
                else:
                    continue
                break
    report(rows)


def report(rows: list[dict[str, Any]]) -> None:
    print("\nmodel          variant   pass   rejected  tool-def chars  prompt tokens")
    for model in MODELS:
        for variant in ("current", "trimmed"):
            r = [x for x in rows if x["model"] == model and x["variant"] == variant]
            if not r:
                continue
            tok = [x["prompt_tokens"] for x in r if x.get("prompt_tokens")]
            passed = sum(x["ok"] for x in r)
            print(
                f"{model.split('/')[-1]:13s}  {variant:8s} {passed:3d}/{len(r):<3d} "
                f"{sum(bool(x.get('groq_rejected')) for x in r):5d}     "
                f"{sum(x['tool_def_chars'] for x in r) / len(r):10.0f}  "
                f"{(sum(tok) / len(tok)) if tok else 0:10.0f}"
            )
    counts: dict[tuple[str, str, str], list[bool]] = {}
    for x in rows:
        counts.setdefault((x["model"], x["case"], x["variant"]), []).append(x["ok"])
    diffs = sorted(
        (m, c)
        for (m, c, v) in counts
        if v == "current"
        and (m, c, "trimmed") in counts
        and sum(counts[(m, c, "current")]) != sum(counts[(m, c, "trimmed")])
    )
    if diffs:
        print("\nCases where the variants differ (passes per variant):")
        for m, c in diffs:
            cur, tri = counts[(m, c, "current")], counts[(m, c, "trimmed")]
            whys = {x["why"] for x in rows if x["model"] == m and x["case"] == c and x["why"]}
            print(
                f"  {m.split('/')[-1]:13s} {c:22s} current {sum(cur)}/{len(cur)}  "
                f"trimmed {sum(tri)}/{len(tri)}  {'; '.join(sorted(whys))[:120]}"
            )


if __name__ == "__main__":
    main()
