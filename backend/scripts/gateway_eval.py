"""The tool eval (scripts/tool_eval.py) run through the model gateway, one
pinned target at a time: the gate for a target to join chat.agent.

Same prompt, routing, cases and scoring as tool_eval.py; the call goes
through gateway.complete(Request(route="chat.agent", pin=target)), so the
adapter, message translation and error handling are what is tested.

    python scripts/gateway_eval.py                       # all chat.agent targets
    python scripts/gateway_eval.py --targets gemini/flash-lite --only log_expense

Targets run concurrently, each paced on its own. Real provider calls;
each writes an llm_calls row like any other gateway call.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import tool_eval as te  # noqa: E402

from app import gateway  # noqa: E402
from app.agent import tool_routing  # noqa: E402
from app.agent.system_prompt import UserContext, agent_prompt  # noqa: E402
from app.gateway.catalogue import CATALOGUE  # noqa: E402

# Seconds between calls per provider, to stay inside free limits.
GAP = {"groq": 12.0, "gemini": 4.0, "cloudflare": 1.0, "anthropic": 0.5}


def build(case: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    names = tool_routing.select_tools(case["prompt"], case.get("previous", ""))
    tools = te.tools_for(names, "current")
    ctx = UserContext(first_name="Asha", preferred_currency="INR", today=te.TODAY)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": agent_prompt(ctx, te.SNAPSHOT, te.FILING)}
    ]
    if case.get("previous"):
        messages += [
            {"role": "user", "content": case["previous"]},
            {"role": "assistant", "content": case.get("previous_reply", te.PREVIOUS_REPLY)},
        ]
    messages.append({"role": "user", "content": case["prompt"]})
    return messages, tools, names


async def one(target: str, case: dict[str, Any]) -> dict[str, Any]:
    messages, tools, names = build(case)
    req = gateway.Request(
        route="chat.agent",
        messages=messages,
        tools=tools,
        pin=target,
        temperature=0.2,
        max_output_tokens=1500,
        surface="eval",
        turn_id=f"eval-{case['id']}",
    )
    out: dict[str, Any] = {"offered": names, "waits": 0}
    for _ in range(6):
        t0 = time.perf_counter()
        try:
            result = await gateway.complete(req)
        except gateway.RateLimited as exc:
            wait = 20.0
            if exc.retry_at:
                wait = max(1.0, (exc.retry_at - datetime.now(UTC)).total_seconds() + 1)
            if isinstance(exc, gateway.QuotaExhausted) or wait > 120:
                out.update(tool="error", error=f"quota: {exc}")
                return out
            out["waits"] += 1
            await asyncio.sleep(wait)
            continue
        except gateway.GatewayError as exc:
            out.update(tool="error", error=f"{type(exc).__name__}: {exc}")
            return out
        out["seconds"] = round(time.perf_counter() - t0, 2)
        out["prompt_tokens"] = result.usage.tokens_in
        out["cost"] = result.cost
        if result.tool_calls:
            out["tool"], out["raw_args"] = (
                result.tool_calls[0]["name"],
                result.tool_calls[0]["arguments"] or "{}",
            )
        else:
            out["tool"], out["text"] = "none", result.text[:160]
        return out
    out.update(tool="error", error="still rate limited")
    return out


async def run_target(target: str, cases: list[dict[str, Any]], f: Any) -> list[dict[str, Any]]:
    gap = GAP.get(CATALOGUE.targets[target].provider, 2.0)
    rows = []
    for case in cases:
        res = await one(target, case)
        ok, why = (
            (False, res.get("error", "error")) if res["tool"] == "error" else te.score(case, res)
        )
        row = {"target": target, "case": case["id"], "ok": ok, "why": why, **res}
        rows.append(row)
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()
        print(
            f"{target:26s} {case['id']:24s} {'PASS' if ok else 'FAIL'} {res['tool'][:28]:28s} "
            f"{res.get('seconds', '-')}s {why[:80]}",
            flush=True,
        )
        await asyncio.sleep(gap)
    return rows


async def main() -> None:
    ap = argparse.ArgumentParser()
    default = ",".join(e.target for e in CATALOGUE.routes["chat.agent"].entries)
    ap.add_argument("--targets", default=default)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="gateway_eval_results.jsonl")
    args = ap.parse_args()
    cases = json.loads((te.HERE / "tool_eval_cases.json").read_text())
    if args.only:
        keep = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in keep]
    targets = args.targets.split(",")
    with open(args.out, "w") as f:
        results = await asyncio.gather(*(run_target(t, cases, f) for t in targets))
    await gateway.flush()
    print("\ntarget                      passed  errors  median s  avg in-tok  cost $")
    for t, rows in zip(targets, results, strict=True):
        secs = sorted(r["seconds"] for r in rows if "seconds" in r)
        tok = [r["prompt_tokens"] for r in rows if r.get("prompt_tokens")]
        passed = sum(r["ok"] for r in rows)
        errors = sum(r["tool"] == "error" for r in rows)
        median = secs[len(secs) // 2] if secs else 0
        avg_tok = sum(tok) // len(tok) if tok else 0
        cost = sum(r.get("cost") or 0 for r in rows)
        print(
            f"{t:26s}  {passed:3d}/{len(rows):<3d} {errors:6d}  {median:8.2f}  {avg_tok:10d}"
            f"  {cost:.4f}"
        )


if __name__ == "__main__":
    asyncio.run(main())
