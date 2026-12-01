"""Create or update fivo's Bolna call agent from this repo.

The agent's prompts, voices and tool wiring live here (prompt_*.md + the
config below) so they're reviewed and versioned like code. Secrets come
from backend/.env via app.config — they're never in the repo.

Usage (from backend/):

    .venv/bin/python -m bolna.sync_agent --public-url https://<tunnel-or-host>

- BOLNA_AGENT_ID empty → creates the agent and prints its id; put that id
  in .env as BOLNA_AGENT_ID.
- BOLNA_AGENT_ID set → replaces that agent's config in place.

--public-url is where Bolna can reach this backend (a cloudflared tunnel
locally, the Render URL in prod). Re-run the script whenever it changes.

Two agents, so local testing never touches prod: prod's id is in
render.yaml, and backend/.env holds a separate dev agent. bolna/dev_tunnel.sh
starts a tunnel and points the dev agent at it in one step.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import httpx

from app.agent.languages import HANDOFF, PROMPT_NAMES
from app.config import settings

HERE = Path(__file__).parent

# The agent prod's Render service uses (render.yaml). Never point it at a
# tunnel: that silently moves every prod call onto a laptop.
PROD_AGENT_ID = "5b350e12-209c-483e-87a7-427133f33805"
PROD_HOST = "fivo.onrender.com"

# Voice stack — Sarvam for both languages (Indian-accent English + Hindi /
# Hinglish code-mixing). Swap per language here to A/B other providers.
TRANSCRIBER_MODEL = "saaras:v3"
VOICE = {"voice": "Suhani", "voice_id": "suhani", "model": "bulbul:v3"}
LLM = {"provider": "openai", "model": "gpt-4.1-mini", "max_tokens": 200, "temperature": 0.2}
# 500, not 250: at 250 ms 28% of caller lines arrived split in two (18 calls to
# 1 Dec 2026); a test call at 500 had none and no dropped model requests.
ENDPOINTING_MS = 500

ID_PARAM = {"type": "string", "description": "The fivo call id. Always {fivo_call_id}."}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_today_context",
        "description": (
            "Refresh what the user has already logged today and what is staged on this "
            "call. Use only when the user asks what they've logged so far."
        ),
        "pre_call_message": "One sec.",
        "properties": {"fivo_call_id": ID_PARAM},
    },
    {
        "name": "stage_expenses",
        "description": (
            "Draft one or more expenses the user mentioned. Nothing is saved until "
            "confirm_staged. Send ALL items from the user's turn in one call. Returns a "
            "numbered readback to read out and confirm."
        ),
        "pre_call_message": "Got it.",
        "properties": {
            "fivo_call_id": ID_PARAM,
            # Quote-free on purpose: Bolna %-substitutes this into a JSON
            # string template, so double quotes would corrupt the body.
            "expenses": {
                "type": "string",
                "description": (
                    "Items separated by ';', each as key:value pairs separated by '|'. "
                    "No quotes. Keys: merchant, amount, category, payment_method, type, day. "
                    "Example: merchant:Auto|amount:240|category:Transport; "
                    "merchant:Chai|amount:30|payment_method:cash"
                ),
            },
        },
    },
    {
        "name": "confirm_staged",
        "description": (
            "Save staged expenses. Call ONLY after the user clearly said yes to the readback."
        ),
        "pre_call_message": "Saving.",
        "properties": {
            "fivo_call_id": ID_PARAM,
            "which": {
                "type": "string",
                "description": "'all' or comma-separated item numbers like '1,3'.",
            },
        },
    },
    {
        "name": "discard_staged",
        "description": (
            "Drop staged expenses — when the user corrects or removes an item. Use the "
            "item numbers from the latest readback."
        ),
        "pre_call_message": "Okay.",
        "properties": {
            "fivo_call_id": ID_PARAM,
            "which": {
                "type": "string",
                "description": "'all' or comma-separated item numbers like '2'.",
            },
        },
    },
    {
        "name": "spending_summary",
        "description": (
            "How much the user spent and on what. Use when they ask 'how much did I spend "
            "today / this week / this month'."
        ),
        "pre_call_message": "Let me check.",
        "properties": {
            "fivo_call_id": ID_PARAM,
            "period": {"type": "string", "description": "today, week, or month."},
        },
    },
    {
        "name": "mark_due_paid",
        "description": (
            "Mark a loan EMI or credit-card bill paid, after you read it back and the user "
            "said yes. which = its [number] from 'Loan and card dues'."
        ),
        "pre_call_message": "Marking it paid.",
        "properties": {
            "fivo_call_id": ID_PARAM,
            "which": {"type": "string", "description": "The due's [number], e.g. 1."},
            "amount": {
                "type": "string",
                "description": "Only if they paid a different amount (e.g. the card minimum).",
            },
        },
    },
    {
        "name": "record_promise",
        "description": (
            "Save what the user says they'll do about a loan EMI or card bill that isn't paid "
            "yet: will_pay (and by when), partial (how much), or cannot (why)."
        ),
        "pre_call_message": "Noting that.",
        "properties": {
            "fivo_call_id": ID_PARAM,
            "which": {"type": "string", "description": "The due's [number], e.g. 1."},
            "intent": {"type": "string", "description": "will_pay, partial, or cannot."},
            "amount": {"type": "string", "description": "For partial: the amount, a number."},
            "pay_by": {
                "type": "string",
                "description": "For will_pay: today, tomorrow or YYYY-MM-DD.",
            },
            "reason": {"type": "string", "description": "For cannot: why, in a few words."},
        },
    },
    {
        "name": "set_weekly_goal",
        "description": (
            "On the weekly review: save the spending goal the user agreed to for the next "
            "seven days. Call once they've said yes to a category and amount."
        ),
        "pre_call_message": "Setting that.",
        "properties": {
            "fivo_call_id": ID_PARAM,
            "category": {
                "type": "string",
                "description": "A category name (e.g. Food & Dining), or all for total spending.",
            },
            "amount": {"type": "string", "description": "The cap in rupees, a number."},
        },
    },
    {
        "name": "set_budget",
        "description": (
            "Set or change a monthly budget, only when the context says budgets can be "
            "changed on calls. Call after reading back the category and amount and the "
            "user said yes."
        ),
        "pre_call_message": "Updating that.",
        "properties": {
            "fivo_call_id": ID_PARAM,
            "category": {
                "type": "string",
                "description": "A category name (e.g. Food & Dining), or all for the overall one.",
            },
            "amount": {"type": "string", "description": "The monthly cap in rupees, a number."},
        },
    },
]


def _api_tools(public_url: str) -> dict[str, Any]:
    tools = []
    params = {}
    for t in TOOLS:
        required = [name for name in t["properties"] if name != "which"]
        if t["name"] == "spending_summary":
            required = ["fivo_call_id", "period"]
        if t["name"] == "mark_due_paid":
            required = ["fivo_call_id", "which"]
        if t["name"] == "record_promise":
            required = ["fivo_call_id", "which", "intent"]
        tools.append(
            {
                "name": t["name"],
                "key": "custom_task",
                "description": t["description"],
                "pre_call_message": t["pre_call_message"],
                "parameters": {
                    "type": "object",
                    "properties": t["properties"],
                    "required": required,
                },
            }
        )
        params[t["name"]] = {
            "method": "POST",
            "url": f"{public_url}/api/v1/voice-agent/tools/{t['name']}",
            "api_token": f"Bearer {settings.bolna_tool_token}",
            "param": json.dumps({name: f"%({name})s" for name in t["properties"]}),
        }
    return {"tools": tools, "tools_params": params}


def build_agent(
    public_url: str,
    max_call_seconds: int,
    name: str,
    *,
    endpointing: int = ENDPOINTING_MS,
    linear_delay: int | None = None,
    interrupt_words: int | None = None,
) -> dict[str, Any]:
    prompt_en = (HERE / "prompt_en.md").read_text()
    prompt_hi = (HERE / "prompt_hi.md").read_text()
    lang_rule = (HERE / "prompt_lang.md").read_text()
    task = {
        "task_type": "conversation",
        "toolchain": {
            "execution": "parallel",
            "pipelines": [["transcriber", "llm", "synthesizer"]],
        },
        "tools_config": {
            "llm_agent": {
                "agent_type": "simple_llm_agent",
                "agent_flow_type": "streaming",
                "llm_config": LLM,
            },
            "transcriber": {
                "provider": "sarvam",
                "model": TRANSCRIBER_MODEL,
                "language": "en",
                "stream": True,
                "encoding": "linear16",
                "sampling_rate": 16000,
                "endpointing": endpointing,
            },
            "synthesizer": {
                "provider": "sarvam",
                "provider_config": {**VOICE, "language": "en"},
                "stream": True,
                "buffer_size": 150,
                "audio_format": "wav",
            },
            "input": {"provider": "plivo", "format": "wav"},
            "output": {"provider": "plivo", "format": "wav"},
            "api_tools": _api_tools(public_url),
            "multilingual_config": {
                "enabled": True,
                "active_language": "en",
                # A call opens in the user's language; Bolna switches when they
                # speak a full sentence in another one, or ask for it by name.
                "language_switch_trigger": "requested_or_auto_detected",
                "languages": {
                    "en": {
                        "synthesizer": {"provider": "sarvam", "provider_config": VOICE},
                        "system_prompt": prompt_en,
                        "handoff_message": HANDOFF["en"],
                        "agent_name": "Fivo",
                    },
                    "hi": {
                        "transcriber": {"language": "hi", "model": TRANSCRIBER_MODEL},
                        "synthesizer": {"provider": "sarvam", "provider_config": VOICE},
                        "system_prompt": prompt_hi,
                        "handoff_message": HANDOFF["hi"],
                        "agent_name": "Fivo",
                    },
                    **{
                        code: {
                            "transcriber": {"language": code, "model": TRANSCRIBER_MODEL},
                            "synthesizer": {
                                "provider": "sarvam",
                                "provider_config": {**VOICE, "language": code},
                            },
                            "system_prompt": lang_rule.replace("<<LANGUAGE>>", name).replace(
                                "<<SCRIPT>>", script
                            )
                            + prompt_en,
                            "handoff_message": HANDOFF[code],
                            "agent_name": "Fivo",
                        }
                        for code, (name, script) in PROMPT_NAMES.items()
                    },
                },
            },
        },
        "task_config": {
            "call_terminate": max_call_seconds,
            "hangup_after_silence": 15,
            "interruptible_hangup_message": True,
            # Sent only when set, so an agent synced without the flags keeps
            # Bolna's own values (calls so far ran with a 900 ms linear delay).
            **({"incremental_delay": linear_delay} if linear_delay is not None else {}),
            **(
                {"number_of_words_for_interruption": interrupt_words}
                if interrupt_words is not None
                else {}
            ),
        },
    }
    return {
        "agent_config": {
            "agent_name": name,
            # Both rendered per call, in the call's language (app/agent/languages.py).
            "agent_welcome_message": "{greeting} {opener}",
            "webhook_url": (
                f"{public_url}/api/v1/voice-agent/webhook?token={settings.bolna_tool_token}"
            ),
            "tasks": [task],
        },
        "agent_prompts": {"task_1": {"system_prompt": prompt_en}},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--public-url", required=True, help="Where Bolna reaches this backend")
    parser.add_argument(
        "--max-call-seconds",
        type=int,
        default=300,
        help="Hard cap per call (testing guard). Default 300.",
    )
    parser.add_argument(
        "--name",
        default="Fivo daily check-in",
        help='Agent name in the Bolna dashboard, e.g. "Fivo daily check-in (dev)"',
    )
    # Turn timing. Bolna decides when the caller has finished; these are its
    # knobs. Try new values on the dev agent before changing the defaults.
    parser.add_argument(
        "--endpointing",
        type=int,
        default=ENDPOINTING_MS,
        help=f"ms of silence before the caller's turn ends. Default {ENDPOINTING_MS}.",
    )
    parser.add_argument(
        "--linear-delay",
        type=int,
        help="ms added before replying each time more speech arrives (Bolna's "
        "incremental_delay). Unset keeps Bolna's value.",
    )
    parser.add_argument(
        "--interrupt-words",
        type=int,
        help="Words the caller must say before the agent stops talking. Unset keeps "
        "Bolna's value (2).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print the config, don't send")
    args = parser.parse_args()

    if settings.bolna_agent_id == PROD_AGENT_ID and PROD_HOST not in args.public_url:
        print(
            f"BOLNA_AGENT_ID is prod's agent; refusing to point it at {args.public_url}.\n"
            "Use the dev agent's id in backend/.env (or leave it empty to create one).",
            file=sys.stderr,
        )
        return 1
    if PROD_HOST in args.public_url and settings.bolna_agent_id != PROD_AGENT_ID:
        print(
            f"{args.public_url} is prod, but BOLNA_AGENT_ID is "
            f"{settings.bolna_agent_id or '(empty)'}, not prod's agent; refusing.\n"
            f"Set BOLNA_AGENT_ID={PROD_AGENT_ID} (backend/.env.production).",
            file=sys.stderr,
        )
        return 1

    missing = [
        name
        for name, value in (
            ("BOLNA_API_KEY", settings.bolna_api_key),
            ("BOLNA_TOOL_TOKEN", settings.bolna_tool_token),
        )
        if not value
    ]
    if missing:
        print(f"Set {', '.join(missing)} in backend/.env first.", file=sys.stderr)
        return 1

    body = build_agent(
        args.public_url.rstrip("/"),
        args.max_call_seconds,
        args.name,
        endpointing=args.endpointing,
        linear_delay=args.linear_delay,
        interrupt_words=args.interrupt_words,
    )
    if args.dry_run:
        redacted = json.dumps(body, indent=2, ensure_ascii=False).replace(
            settings.bolna_tool_token, "<BOLNA_TOOL_TOKEN>"
        )
        print(redacted)
        return 0

    headers = {"Authorization": f"Bearer {settings.bolna_api_key}"}
    if settings.bolna_agent_id:
        url = f"{settings.bolna_api_base}/v2/agent/{settings.bolna_agent_id}"
        resp = httpx.put(url, json=body, headers=headers, timeout=30)
    else:
        url = f"{settings.bolna_api_base}/v2/agent"
        resp = httpx.post(url, json=body, headers=headers, timeout=30)

    if resp.status_code >= 400:
        print(f"Bolna {resp.status_code}: {resp.text}", file=sys.stderr)
        return 1
    data = resp.json()
    if settings.bolna_agent_id:
        print(f"Updated agent {settings.bolna_agent_id}.")
    else:
        print(f"Created agent {data.get('agent_id')}. Add to backend/.env:")
        print(f"BOLNA_AGENT_ID={data.get('agent_id')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
