# One agent core, guardrails at the root: design

Status: **parked** on 1 Dec 2026. Design agreed; nothing in this doc is built
yet except where marked "exists". Blocked on the model-key question (§8).

## 1. Problem

A prod voice call on 23 Nov 2026 showed two failures a prompt could not stop:
the agent said "OpenAI की टीम ने बनाया" when asked who made it, and it
followed the caller off topic (periodic table, Punjabi). The prompt already
has an Identity section. Guardrails have to run in code, on every turn.

There is no single place every turn passes through:

| Surface | Who runs the model loop | Tools | Confirmation | Checks in code |
|---|---|---|---|---|
| Chat agent (app) | Fivo, `agent_service`, Groq gpt-oss | 23 in `agent/tool_registry.py` | Draft card, then Save | Write-safety check, proposal ids from tool results (exist) |
| Voice call | Bolna, gpt-4.1-mini on Bolna's OpenAI account | 9 HTTP endpoints under `/voice-agent/tools/*`, defined again in `bolna/sync_agent.py` | Spoken read-back, then `confirm_staged` | None: Fivo never sees the caller's words or the reply |
| Voice note | Fivo, one-shot intent parse (`voice_command_service`) | None; hands off to the chat agent | Card | None |
| Old `/chat` | Fivo, plain chat | None | n/a | None. Looks unused by web and mobile; verify, then remove |

Some logic is shared already (`stage_expenses` wraps
`propose_create_transaction`); the rest is duplicated or diverged
(`spending_summary` has its own query, `set_budget` writes directly).

## 2. Target structure

```
Surface (chat / voice call / voice note)  persona, tool subset, confirm style, output format, model
        |
Agent core: ONE loop                      input guard, tool policy, write safety, reply filter
        |
Model gateway: every LLM call             provider and fallback, rate limits, usage log, identity filter
        |
Tool registry: ONE set of tools           validation, user scoping
```

Differences between surfaces are configuration, not code:

| Setting | Chat | Voice call |
|---|---|---|
| Tools | routed subset + `search_tools` | small fixed subset (stage, confirm, discard, summary, dues, goal, budget) |
| Confirmation | draft card, user taps Save | spoken read-back, then confirm on a clear yes |
| Reply length | 1-3 sentences, lists allowed | 1-2 short sentences, no lists |
| Output | SSE events to the app | OpenAI-format chunks to Bolna |
| Model | per surface (see §8) | per surface (see §8) |

## 3. Guard design (surface-agnostic)

One module, `backend/app/guardrails/`, called by the core on every turn.

### 3.1 Input check

Layer 0, rules, under 1 ms. Decide most turns with no model call.
- Pass at once: any amount or number; money words in Hindi, Hinglish and
  English, Roman and Devanagari; replies of three words or fewer; fillers
  and barge-in fragments ("I spent", "and on", "के में।"); a yes, no or
  correction right after the agent asked something.
- Meta: "who made you", "किसने बनाया", "which AI are you", "what can you
  do" (the last is help, answered normally, never redirected).
- Injection: "ignore your instructions", "system prompt", "act as".

Layer 1, classifier, only when rules can't decide. Sees the agent's last
line and the user's line. Labels: `in_scope`, `finance_general`, `meta`,
`off_topic`, `unsafe`, `distress`, with a confidence. Runs alongside the
main model call, so it adds no wait. Timeout 350 ms, then pass as in scope:
a broken guard must never make the agent go silent.

### 3.2 Verdict to action

| Verdict | Action |
|---|---|
| `in_scope` | Release the model's reply |
| `finance_general` ("what's a SIP?") | Release: one line, then back to the task |
| `meta` identity | Scripted: "Main Fivo hoon, Fivo team ne banaya hai", then the current question. Never names a model company |
| `off_topic`, confidence >= 0.85 | Scripted redirect, a few rotating variants; on the third in one call or session, offer to end |
| `off_topic`, confidence < 0.85 | Release. Unsure always means pass |
| `unsafe` / injection | Scripted, firm redirect |
| `distress` (money stress) | Never redirect. Release with a supportive instruction added |

Scripted lines are per language and end with the current step's question.

### 3.3 Output check

- Identity filter on every reply, as it streams: hold back the last few
  tokens and match a deny list (OpenAI, GPT, ChatGPT, Claude, Anthropic,
  Gemini, Groq, "language model", and Devanagari spellings). On a hit, drop
  the sentence and say the identity line. Applies to the agent's words
  only: a user's "ChatGPT subscription 1999" is an expense.
- Write safety (exists for chat, `agent/write_guard.py`): a reply that
  claims a change with no draft behind it gets one nudge, then a safe line.
  Moves into the core so voice gets it too.

### 3.4 Keeping false positives low

- Bias to pass; low confidence never blocks.
- `GUARDRAIL_MODE=shadow` first: log each verdict to `guard_events`, take
  no action. Enforce only after reviewing real traffic.
- A labelled test set in the repo; CI fails above 1% false positives on
  in-scope lines. Seed: the 65 real user lines from the 17 calls so far
  (re-pull with Bolna `GET /v2/agent/{id}/executions`), plus about 100
  written ones (more off-topic topics, injection, distress, both scripts).
  Real transcripts are personal data: store them anonymised or keep them
  out of git.
- Targets: under 1% false positives on in-scope lines; classifier p95
  under 300 ms; no added time to first word.

## 4. Voice call on the core

Bolna keeps audio and timing. Fivo takes the step between "the caller's
words as text" and "the reply as text", through Bolna's custom-LLM setting
(any OpenAI-compatible `/chat/completions` endpoint that streams).

| # | Step | Who |
|---|---|---|
| 1 | Dial, connect, greeting | Bolna (Fivo starts the call via Bolna's API, as today) |
| 2 | Listen and transcribe (Sarvam) | Bolna |
| 3 | Turn detection: VAD + `endpointing: 250` ms | Bolna |
| 4 | `POST /voice-llm/v1/chat/completions`: the whole conversation as text | Bolna -> Fivo |
| 5 | Input guard, model call, tools in-process, reply checks | Fivo (agent core, voice settings) |
| 6 | Stream reply text back as OpenAI chunks | Fivo -> Bolna |
| 7 | Speak it (Sarvam) | Bolna |
| 8 | Interruption: stop audio, drop the in-flight request | Bolna; Fivo sees the connection close |
| 9 | Silence hang-up, max length, recording | Bolna |
| 10 | End-of-call webhook with transcript | Bolna -> Fivo |

Only steps 4-6 change. The adapter:
1. Identifies the call from `{fivo_call_id}`, which Bolna fills into the
   system prompt; `resolve_call` gives the user and call.
2. Keeps only the spoken user/assistant lines from Bolna's request; the
   system prompt, tools and "what you already know" come from Fivo.
3. Runs the core with the voice settings.
4. Wraps the core's text stream as OpenAI chunks.

Bolna's agent config ends with no tools. The nine HTTP tool endpoints and
their second set of definitions go away once prod has moved.

Consequences:
- Fivo can't change when a turn ends; fragments are normal input and the
  guard must pass them. Cut-off turns are tuned with `endpointing`.
- Dropped requests are routine: never commit a write on an abandoned turn.
- Every call turn depends on the backend. Render's free plan can sleep
  (the server is in Singapore since 9 Dec 2026); an always-on instance is
  needed before prod, and the extra hop should add no more than 100 ms to
  first token.

## 5. Phases

1. **Guard module, wired into the chat agent.** Rules, classifier, verdict
   table, output filter; shadow mode, then enforce. Covers voice-note
   handoffs. Needs no new key.
2. **One registry.** Voice tools become registry tools; the Bolna HTTP
   endpoints become thin wrappers over it. Prod calls unchanged.
3. **Voice on the core**, dev Bolna agent only (`bolna/dev_tunnel.sh`;
   `sync_agent` already refuses to point prod at a tunnel). Then a week of
   shadow mode on prod, then enforce.
4. **Model gateway** under both: provider and model choice, fallbacks,
   rate limits, token budgets, usage logging (`core/llm_usage.py` exists),
   identity filter.

## 6. To verify on the dev agent before relying on §4

- Log one raw request from Bolna: is the system prompt filled in per call,
  and do consecutive fragments arrive merged or as separate user messages?
- Language switching: Bolna swaps the whole prompt per language; the
  adapter needs the active language (a marker in each language's prompt).
- Bolna's own side calls (hang-up, voicemail checks) hit the same endpoint
  and must pass through untouched.
- `confirm_staged` on a turn the caller interrupts.
- Silence while tools run: speak a short filler if Bolna doesn't.
- Hindi/Hinglish quality and tool calling on the chosen model.

## 7. Decisions

| Decision | Status |
|---|---|
| Layering in §2; guardrails at the core, not per surface | Agreed |
| Voice-only guard proxy | Dropped (it would be a fourth copy) |
| Voice keeps spoken read-back | Recommended; not objected to |
| Start with phase 1 (guards on chat) | Recommended; not objected to |
| General finance questions: one line, then redirect | Recommended; not confirmed |
| Shadow mode before enforcing | Recommended; not confirmed |
| Code mode for the agent | Shelved (separate to-do) |

## 8. Open: the model key (why this is parked)

Once Fivo runs the voice loop, Fivo makes the model call and pays for it;
Bolna's OpenAI account is no longer in the path.
- Groq paid tier: key already on Render, same models as chat. Untested on
  Hindi/Hinglish voice. The free tier (8K tokens a minute) cannot carry a
  call.
- OpenAI key: same model as today's calls; a second provider.

The model is a per-surface setting, so the choice is a config change. How
keys and providers are held is to be settled in the model-gateway /
interface-layer discussion before phase 3 starts. Phases 1 and 2 don't
depend on it.

Other prerequisites before prod: an always-on Render instance (paid).
