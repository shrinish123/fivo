"""Create or update fivo's Bolna call agent from this repo.

Bolna keeps the audio of a call: speech to text, text to speech, turn
taking. The words come from Fivo: the agent's model is registered with
Bolna as a custom, OpenAI-compatible endpoint that is this backend
(app/api/voice_llm.py), so the agent has no prompt of its own and no
tools. Its "system prompt" only says which call a request belongs to.

Usage (from backend/):

    .venv/bin/python -m bolna.sync_agent --public-url https://<tunnel-or-host>

- BOLNA_AGENT_ID empty → creates the agent and prints its id; put that id
  in .env as BOLNA_AGENT_ID.
- BOLNA_AGENT_ID set → replaces that agent's config in place.

--public-url is where Bolna can reach this backend (a cloudflared tunnel
locally, the Render URL in prod). Re-run the script whenever it changes:
it registers the model endpoint at that URL too. The backend must already
be serving there, since Bolna checks the endpoint when it is registered.

Two agents, so local testing never touches prod: prod's id is in
render.yaml, and backend/.env holds a separate dev agent. bolna/dev_tunnel.sh
starts a tunnel and points the dev agent at it in one step.

Secrets come from backend/.env via app.config — they're never in the repo.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any
from urllib.parse import urlparse

import httpx

from app.agent.languages import HANDOFF, PROMPT_NAMES
from app.config import settings
from app.services.voice_llm_service import MODEL_ID, dev_model_id, server_model_id

# The agent prod's Render service uses (render.yaml). Never point it at a
# tunnel: that silently moves every prod call onto a laptop.
PROD_AGENT_ID = "5b350e12-209c-483e-87a7-427133f33805"
PROD_HOST = "fivo-api.onrender.com"

# Voice stack — Sarvam for both languages (Indian-accent English + Hindi /
# Hinglish code-mixing). Swap per language here to A/B other providers.
TRANSCRIBER_MODEL = "saaras:v3"
VOICE = {"voice": "Suhani", "voice_id": "suhani", "model": "bulbul:v3"}
# 500, not 250: at 250 ms 28% of caller lines arrived split in two (18 calls to
# 1 Dec 2026); a test call at 500 had none and no dropped model requests.
ENDPOINTING_MS = 500

LLM_PATH = "/api/v1/voice-llm/v1"
# What Bolna sends as the system prompt: only a pointer to the call. Fivo
# reads the call id and the language Bolna is in (it switches when the
# caller speaks another one) and writes the reply itself.
POINTER = (
    "fivo_call_id={fivo_call_id}\n"
    "fivo_language=<<CODE>>\n"
    "(Fivo's own server writes every reply on this call. This text only says "
    "which call it is.)"
)


def pointer(code: str) -> str:
    return POINTER.replace("<<CODE>>", code)


def model_name(public_url: str) -> str:
    """The id the model is registered under at Bolna. It carries the host,
    for prod and for each dev tunnel, since a registered model's URL can't
    be changed: a new address always means a new name."""
    host = urlparse(public_url).hostname or ""
    return server_model_id(host) if host == PROD_HOST else dev_model_id(host)


def _models(headers: dict[str, str]) -> list[dict[str, Any]]:
    """The custom models registered at Bolna; empty when it can't say."""
    resp = httpx.get(f"{settings.bolna_api_base}/user/model/custom", headers=headers, timeout=30)
    if resp.status_code >= 400:
        return []
    data = resp.json()
    rows = data if isinstance(data, list) else data.get("models") or data.get("data") or []
    return [row for row in rows if isinstance(row, dict)]


def _name(row: dict[str, Any]) -> str:
    return str(row.get("model") or row.get("custom_model_name") or row.get("name") or "")


def register_model(public_url: str, headers: dict[str, str]) -> str:
    """Make sure Bolna knows this backend as a custom model; returns the
    model's name. Bolna calls the endpoint to check it before saving."""
    name = model_name(public_url)
    url = f"{public_url}{LLM_PATH}"
    resp = httpx.post(
        f"{settings.bolna_api_base}/user/model/custom",
        json={
            "custom_model_name": name,
            "custom_model_url": url,
            "custom_model_key": settings.bolna_tool_token,
            "custom_model_family": "claude",
            "custom_model_languages": ",".join(["en", "hi", *PROMPT_NAMES]),
        },
        headers=headers,
        timeout=60,
    )
    if resp.status_code == 409:
        # The name is taken: fine when an earlier run registered it at this
        # same URL, and a silent miss otherwise, since calls would keep
        # going to wherever the name already points.
        stored = next(
            (str(row.get("base_url") or "") for row in _models(headers) if _name(row) == name),
            None,
        )
        if stored is None or stored.rstrip("/") != url.rstrip("/"):
            where = stored or "an address it would not show"
            raise RuntimeError(
                f"Bolna already has a model named {name} at {where}, not {url}. "
                "Delete that model at Bolna, then run this again."
            )
        return name
    if resp.status_code >= 400:
        raise RuntimeError(f"Bolna {resp.status_code} registering the model: {resp.text}")
    return name


def is_left_behind(name: str, keep: str) -> bool:
    """Whether a model at Bolna is an earlier address of the server ``keep``
    is for: a dev run clears old tunnels, a prod run clears prod's old
    hosts, and neither touches the other's."""
    if name == keep or not (name == MODEL_ID or name.startswith(f"{MODEL_ID}-")):
        return False
    dev = dev_model_id("")
    return name.startswith(dev) == keep.startswith(dev)


def drop_old_models(keep: str, headers: dict[str, str]) -> None:
    """Remove the models earlier addresses left behind. Best effort: Bolna
    refuses to delete one an agent still uses."""
    for row in _models(headers):
        name = _name(row)
        model_id = row.get("id") or row.get("model_id")
        if is_left_behind(name, keep) and model_id:
            httpx.delete(
                f"{settings.bolna_api_base}/user/model/custom/{model_id}",
                headers=headers,
                timeout=30,
            )


def build_agent(
    public_url: str,
    max_call_seconds: int,
    name: str,
    *,
    endpointing: int = ENDPOINTING_MS,
    linear_delay: int | None = None,
    interrupt_words: int | None = None,
) -> dict[str, Any]:
    llm = {
        "provider": "custom",
        "model": model_name(public_url),
        "base_url": f"{public_url}{LLM_PATH}",
        "family": "claude",
        # Fivo's own replies are a sentence or two; this only bounds them.
        "max_tokens": 300,
        "temperature": 0.2,
    }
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
                "llm_config": llm,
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
            "multilingual_config": {
                "enabled": True,
                "active_language": "en",
                # A call opens in the user's language; Bolna switches when they
                # speak a full sentence in another one, or ask for it by name.
                "language_switch_trigger": "requested_or_auto_detected",
                "languages": {
                    "en": {
                        "synthesizer": {"provider": "sarvam", "provider_config": VOICE},
                        "system_prompt": pointer("en"),
                        "handoff_message": HANDOFF["en"],
                        "agent_name": "Fivo",
                    },
                    "hi": {
                        "transcriber": {"language": "hi", "model": TRANSCRIBER_MODEL},
                        "synthesizer": {"provider": "sarvam", "provider_config": VOICE},
                        "system_prompt": pointer("hi"),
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
                            "system_prompt": pointer(code),
                            "handoff_message": HANDOFF[code],
                            "agent_name": "Fivo",
                        }
                        for code in PROMPT_NAMES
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
        "agent_prompts": {"task_1": {"system_prompt": pointer("en")}},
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
    try:
        registered = register_model(args.public_url.rstrip("/"), headers)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Model {registered} is registered at {args.public_url.rstrip('/')}{LLM_PATH}.")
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
    drop_old_models(registered, headers)
    if settings.bolna_agent_id:
        print(f"Updated agent {settings.bolna_agent_id}.")
    else:
        print(f"Created agent {data.get('agent_id')}. Add to backend/.env:")
        print(f"BOLNA_AGENT_ID={data.get('agent_id')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
