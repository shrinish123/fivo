# Fivo Agent — implementation plan

> Aspirational design doc, not ground truth. Code is authoritative wherever it
> disagrees with this file. Sequenced into phases; build one phase end-to-end
> before starting the next.

This plan covers the chat-first **Fivo Agent** that replaces the basic
assistant tab. The agent can read and write the user's financial data via a
tool-calling loop, with every write gated behind an inline confirmation card.
Designs live in the Claude Designer zip at `~/Downloads/fivo (1).zip` under
`agent/` (jsx mock components) and `screenshots/`.

---

## 1. Decisions locked in (do not relitigate)

| Topic | Choice | Why |
|---|---|---|
| LLM vendor | **Groq** (only) | Already used for STT. 10× cheaper than Anthropic, ~5× faster TTFT. Single vendor for voice + agent. |
| Planning model | `llama-3.3-70b-versatile` | Best Groq model for structured tool planning + JSON output. |
| Reply model | `llama-3.1-8b-instant` | Cheaper + faster for streaming the final natural-language reply. |
| Tool-calling pattern | **Hybrid JSON-mode planning + plain-text streamed reply** | See §3. JSON mode gives us reliable tool decisions; plain-text streaming gives us the typewriter UX on the final reply. |
| Failover | Retry Groq up to **10 attempts** with exponential backoff. No second vendor for now; user-setting-based failover provider deferred. | One vendor is simpler. Groq's uptime is reasonable. |
| Writes | **Confirmation cards always.** No optimistic execution for money-changing ops. | Memory: `project_assistant_agent_design.md`. |
| Reads | Optimistic; tool result streams back into the chat as the model uses it. | Reads have no blast radius. |
| Tool granularity | **15 tools, thin wrappers** over existing services (`transaction_service`, `recurring_service`, `budget_service`, `account_service`, `analytics_service`). | No parallel implementation, no service-layer logic duplication. |
| Voice routing | **Hybrid.** Confident parses keep using the existing fast-path `/voice/command/parse`. Low-confidence or `intent: "unknown"` hands off to the agent with the transcript pre-loaded. | Memory: hybrid voice routing. |
| Web layout | **Two-pane.** Chat on left, "Workspace" canvas on right that mirrors the active proposal/result. | Per design `01-agent-web-final.png` / `02-agent-web-final.png`. |
| Mobile layout | **Single column**, cards expand inline. No workspace pane. | Per design `0X-agent-confirm.png` / `0X-agent-chart.png`. |

---

## 2. Architecture overview

```
┌────────────────────────────────────────────────────────────────────┐
│  Web (/app/agent) or Mobile ((tabs)/agent.tsx)                     │
│                                                                    │
│  ┌──────────────────────┐    ┌───────────────────────────────┐    │
│  │ ChatList (left/main) │◄──►│ Workspace (web only, right)    │    │
│  │ • messages           │    │ mirrors latest proposal/result │    │
│  │ • inline cards       │    │                                │    │
│  └──────────┬───────────┘    └───────────────────────────────┘    │
│             │                                                      │
│             │ POST /agent/messages  (SSE stream)                   │
└─────────────┼──────────────────────────────────────────────────────┘
              │
┌─────────────▼──────────────────────────────────────────────────────┐
│ backend/app/services/agent_service.py — run_turn()                 │
│                                                                    │
│   load_history(session_id)                                         │
│      │                                                             │
│      ▼                                                             │
│   ┌─ PLANNING LOOP (up to 5 iterations) ────────────────────────┐  │
│   │ groq.chat.completions.create(                              │  │
│   │   model="llama-3.3-70b-versatile",                          │  │
│   │   response_format={"type": "json_object"},                  │  │
│   │   stream=False,                                             │  │
│   │   messages=[system_prompt, ...history, ...turn_so_far],     │  │
│   │ )                                                           │  │
│   │ → validate JSON envelope (pydantic), retry on failure       │  │
│   │ → if tools[].length > 0:                                    │  │
│   │     dispatch via tool_registry, asyncio.gather              │  │
│   │     append tool_results to turn_so_far                      │  │
│   │     continue                                                │  │
│   │ → if final: true: break with proposal? + say                │  │
│   └────────────────────────────────────────────────────────────┘  │
│      │                                                             │
│      ▼                                                             │
│   ┌─ REPLY STREAM ─────────────────────────────────────────────┐  │
│   │ groq.chat.completions.create(                              │  │
│   │   model="llama-3.1-8b-instant",                             │  │
│   │   stream=True,                                              │  │
│   │   messages=[system_prompt_reply, ...turn_so_far,            │  │
│   │             user: "Write the final reply for the user"],   │  │
│   │ )                                                           │  │
│   │ → emit SSE text.delta tokens as they arrive                 │  │
│   └────────────────────────────────────────────────────────────┘  │
│      │                                                             │
│      ▼                                                             │
│   persist chat_message + agent_proposals to DB                     │
│                                                                    │
└────────────────────────────────────────────────────────────────────┘
       │                                       │
       ▼                                       ▼
┌────────────────┐                  ┌─────────────────────────────┐
│ Existing       │                  │ chat_session, chat_message  │
│ services       │                  │ agent_proposals tables      │
│ (unchanged)    │                  │ (history, audit, replay)    │
└────────────────┘                  └─────────────────────────────┘
```

Total perceived latency for a 2-tool turn: planning ~300ms × 2 + tool exec ~50ms × 2 + reply stream onset ~200ms ≈ **~1.2s to first reply token**, ~3s to fully rendered card + reply.

---

## 3. The tool-calling pattern in detail

### 3.1 Planning turn — JSON-mode envelope

The planning model receives a system prompt that includes the tool catalog (manually authored as a JSON-schema-flavored block) and is forced into JSON mode. Each planning turn emits **one** envelope:

```json
{
  "thought": "string — brief reasoning, max ~200 chars",
  "tools": [
    { "name": "list_transactions", "args": { ... } }
  ],
  "proposal": null | {
    "kind": "distribute" | "recurring" | "audit" | "transaction" | "budget",
    "payload": { ... }
  },
  "step_summary": "string — what just happened, shown to user as a tool-card title (e.g. 'Found the purchase')",
  "final": true | false
}
```

Rules:

- If `tools[]` is non-empty, `final` MUST be `false`. We run the tools, append results to the message list, loop.
- If `proposal` is non-null, `final` MUST be `true`. The proposal is persisted and surfaced as a confirmation card.
- If `final` is `true` and `proposal` is null, the turn was read-only — proceed straight to the reply stream.
- `step_summary` is the human-readable bullet for `ThinkingTrace` / `ToolCard`. It's required for every non-final turn.

### 3.2 Reply turn — plain-text streamed

Once planning terminates, we make one more Groq call with `llama-3.1-8b-instant` and `stream: true`. System prompt instructs it to write a natural-language reply given the full tool result history. We emit token deltas over SSE — that's the typewriter effect under the inline cards.

The reply model does **not** call tools. It only writes text. Splitting these responsibilities lets us pick the cheapest streamable model for the part the user reads.

### 3.3 Reliability layer — what we build that Anthropic gave us for free

1. **Envelope schema validation.** Pydantic-parse the JSON. On `ValidationError`, re-prompt the same model with the error message appended (`Your last response was invalid: <error>. Re-emit a valid envelope.`). Up to **2 retries** per planning round.
2. **Tool-name guard.** If `name` references a tool not in the registry, return a "tool not found" tool-result so the model self-corrects on the next round.
3. **Tool-args validation.** Each tool has a pydantic `BaseModel` for its args. Validate before dispatch. On failure, return the validation error as the tool-result.
4. **Hallucination guard for writes.** If `proposal.payload` references a `transaction_id` (or merchant/amount) that didn't appear in any tool result so far in the turn, reject the proposal and re-prompt. Reads can hallucinate noise — proposals cannot.
5. **Iteration cap.** Hard max of 5 planning rounds per user turn. If hit, force the model into a final round with `tools: []` and let it write a "I need more info to continue" reply.
6. **Parallel tool calls.** When `tools[]` has > 1 entry, `asyncio.gather` them. Anthropic gives this for free; here we orchestrate.
7. **Groq retry policy.** On `httpx.HTTPStatusError` (5xx) or `RateLimitError`: exponential backoff (250ms, 500ms, 1s, 2s, 4s, 8s, 8s, 8s, 8s, 8s), up to **10 attempts**. After 10, give up and emit an `error` SSE event so the UI shows `<ErrorCard>`.

### 3.4 System prompts

Two prompts live in `backend/app/agent/system_prompt.py`:

- `PLANNING_PROMPT`: persona + tool catalog + envelope schema + the 7 rules. ~1500 tokens. Cached in memory at import time.
- `REPLY_PROMPT`: persona + "write a natural-language reply given the conversation. Don't fabricate. Don't call tools. Be brief and warm." ~300 tokens.

Both include a `USER CONTEXT` block injected per-turn:
```
USER CONTEXT
- Name: {first_name}
- Currency: {preferred_currency}
- Timezone: {timezone}
- Today: {today_iso}
- Active accounts: {N}
- Active recurring rules: {M}
```

---

## 4. Tool catalog (15 tools)

Each tool is a thin async function in `backend/app/agent/tools/` that delegates to an existing service. The pydantic `Args` model becomes the JSON-schema fragment in the planning system prompt.

### Reads (no confirmation)

| # | Tool name | Args (key fields) | Service called |
|---|---|---|---|
| 1 | `list_transactions` | `start_date`, `end_date`, `merchant?`, `category?`, `min_amount?`, `max_amount?`, `limit?` | `transaction_service.list` |
| 2 | `get_transaction` | `transaction_id` | `transaction_service.get` |
| 3 | `list_recurring` | `status?` (active/paused), `include_usage?` (computes "no activity in N days" signal) | `recurring_service.list` |
| 4 | `list_budgets` | `month_iso?` (defaults to current month) | `budget_service.list_with_utilization` |
| 5 | `list_accounts` | — | `account_service.list_with_balances` |
| 6 | `category_breakdown` | `start_date`, `end_date`, `compare_to_previous?: bool` | `analytics_service.category_breakdown` |
| 7 | `spending_trend` | `months: int` (1-24) | `analytics_service.monthly_trend` |
| 8 | `search_merchants` | `query: str`, `limit?: int` | `transaction_service.search_distinct_merchants` |

### Writes (proposal-only)

These tools do **not** mutate. They build and persist an `agent_proposals` row, and return its `id` + `payload` so the model can include them in its final envelope.

| # | Tool name | Args (key fields) | Maps to card kind |
|---|---|---|---|
| 9 | `propose_create_transaction` | merchant, amount, type, category, occurred_at, account_id | `transactionConfirm` (new card; matches the voice review modal) |
| 10 | `propose_update_transaction` | transaction_id, patch fields | `transactionConfirm` (edit mode) |
| 11 | `propose_distribute_transaction` | transaction_id, months (2-24), start_month | **`DistributeConfirm`** (designed) |
| 12 | `propose_create_recurring` | merchant, amount, type, category, frequency, interval, start_date | **`RecurringConfirm`** (designed) |
| 13 | `propose_pause_recurring` / `propose_cancel_recurring` | recurring_ids[] (batch) | **`AuditConfirm`** (designed; checkbox list) |
| 14 | `propose_create_budget` | category_id, month_iso, amount | `budgetConfirm` (new small card) |

### Commit endpoint

Tool 15 is **server-side only**, not callable by the model. It lives at:

```
POST /api/v1/agent/proposals/{proposal_id}/commit
Body: { edits?: { ... } }   # user's last-mile edits from the card UI
```

Logic: load proposal, validate ownership + not-expired + status==`proposed`, merge edits into payload, dispatch to the real service mutation by `kind`, mark `status=committed`, return the persisted resource.

---

## 5. Backend layout

```
backend/app/
├── api/
│   └── agent.py
│       • POST /agent/sessions               — create new session
│       • GET  /agent/sessions               — list (history)
│       • GET  /agent/sessions/{id}/messages — replay
│       • POST /agent/messages               — SSE stream
│       • POST /agent/proposals/{id}/commit
│       • POST /agent/proposals/{id}/cancel
│       • GET  /agent/actions/recent         — feeds the Hub "Recent actions" list
├── services/
│   └── agent_service.py
│       • run_turn(session_id, user_text) -> AsyncIterator[SSE]
│       • commit_proposal(proposal_id, edits, user)
│       • list_recent_actions(user, limit=5)
├── agent/
│   ├── groq_client.py                       — AsyncGroq + retry-with-backoff wrapper
│   ├── system_prompt.py                     — PLANNING_PROMPT, REPLY_PROMPT, build_user_context()
│   ├── envelope.py                          — Envelope pydantic model + validator
│   ├── tool_registry.py                     — name → (ArgsModel, handler, returns_proposal: bool)
│   ├── tool_catalog.py                      — generates the JSON-schema block embedded in PLANNING_PROMPT
│   ├── guards.py                            — hallucination guard for writes, args guard, etc.
│   └── tools/
│       ├── reads.py                         — tools 1-8
│       ├── writes.py                        — tools 9-14 (propose_*, persist agent_proposals only)
│       └── commit.py                        — dispatch agent_proposals by kind to real service mutations
├── models/
│   ├── chat_session.py                      — extend: kind enum (basic|agent), title (auto-generated)
│   ├── chat_message.py                      — extend: tool_uses jsonb, tool_results jsonb
│   └── agent_proposal.py                    — NEW
└── schemas/
    └── agent.py                             — request/response shapes
```

### SSE event types (frontend listens for these)

```
event: message.created      { message_id: uuid }
event: text.delta           { delta: string }              # from reply stream
event: tool.start           { tool_id, name, args_preview, step_summary }
event: tool.result          { tool_id, summary, ok: bool }
event: card.proposal        { proposal_id, kind, payload }
event: workspace.update     { proposal_id, kind, payload } # web mirror
event: error                { code, message, retriable: bool }
event: done                 { message_id }
```

---

## 6. Data model additions

```sql
-- New: agent_proposals
CREATE TABLE agent_proposals (
    id            UUID PRIMARY KEY,
    user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_id    UUID NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    message_id    UUID NOT NULL REFERENCES chat_messages(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL CHECK (kind IN
                    ('distribute','recurring','audit','transaction','budget')),
    payload       JSONB NOT NULL,
    status        TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN
                    ('proposed','committed','cancelled','expired')),
    result_id     UUID,           -- id of the persisted resource after commit
    committed_at  TIMESTAMPTZ,
    expires_at    TIMESTAMPTZ NOT NULL,   -- now() + 24h at creation
    created_at    TIMESTAMPTZ DEFAULT NOW(),
    updated_at    TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_agent_proposals_user_status
    ON agent_proposals(user_id, status, created_at DESC);

-- chat_sessions extension
ALTER TABLE chat_sessions
    ADD COLUMN kind  TEXT NOT NULL DEFAULT 'basic'
        CHECK (kind IN ('basic','agent')),
    ADD COLUMN title TEXT;     -- auto-generated from first user message

-- chat_messages extension
ALTER TABLE chat_messages
    ADD COLUMN tool_uses    JSONB,   -- list of {tool_use_id, name, args, step_summary}
    ADD COLUMN tool_results JSONB;   -- list of {tool_use_id, result, ok}
```

Proposal TTL (`expires_at = created_at + 24h`) prevents stale `distribute` proposals from being committed against a budget that no longer matches reality. A nightly Celery job sweeps `status='proposed' AND expires_at < now()` and flips them to `expired`.

---

## 7. Frontend

### 7.1 Routes

| Platform | Route | Component | Replaces |
|---|---|---|---|
| Web | `/app/agent` | `apps/web/src/app/app/agent/page.tsx` | `/app/assistant` (sidenav entry swaps) |
| Mobile | `(tabs)/agent.tsx` | `apps/mobile/app/(tabs)/agent.tsx` | `(tabs)/assistant.tsx` |

### 7.2 Component tree

Shared component names across web (`apps/web/src/components/agent/`) and mobile (`apps/mobile/components/agent/`):

```
<AgentScreen>
 ├ <AgentHeader>           # avatar + name + status ("Ready · acts with your approval") + (+) + history (↻)
 ├ <ChatList>
 │   └ <Message>
 │      ├ <UserMsg />      # right-aligned bubble
 │      └ <AgentMsg>       # left-aligned avatar + label + body
 │         ├ <ThinkingTrace>
 │         │    • collapsed: "Worked for Ns · K steps →"
 │         │    • expanded: per-step icon + action + detail
 │         ├ <ToolCard>     # "Found the purchase · Apple Store · ₹62,000 · 12 Apr"
 │         ├ <ProposalCard> # one of:
 │         │    • <DistributeConfirm />
 │         │    • <AuditConfirm />
 │         │    • <RecurringConfirm />
 │         │    • <TransactionConfirm />   (new, matches voice review)
 │         │    • <BudgetConfirm />        (new)
 │         ├ <ChartCard>    # category_breakdown / spending_trend output with alt-view chips
 │         ├ <ErrorCard>    # headline + body + detail + retryLabel
 │         └ <ResultLine>   # post-confirm summary prose
 ├ <Composer>               # text input + push-to-talk mic
 └ Web only: <Workspace>    # right pane mirror
     • empty: sparkle icon + "Workspace" + helper
     • proposal: 3 metric tiles (Total / Per Month / Months) + month list
     • result: same layout + "Executed" badge
```

`<EmptyState>` (rendered when `messages.length === 0`) is the Hub:

```
<Greeting>"Hi {first_name} — what should I take care of?"</Greeting>
<SubHelper>"Tell me in plain words. I'll do the work, show you the plan,
            and ask before anything changes."</SubHelper>
<SuggestionChips kind="action"  items=[
   "Spread a big purchase", "See my spending",
   "Cancel unused subscriptions", "Set rent as recurring"
] />
<SectionLabel "See how Fivo handles the messy stuff" />
<SuggestionChips kind="messy"   items=[
   "Pay a bill", "Cancel a subscription", "Book a flight"
] dashed />
<SectionLabel "Running automations" />
<AutomationList /> ← list_recurring(status=active) + list_budgets(current month)
<SectionLabel "Recent actions" />
<RecentActionsList /> ← GET /agent/actions/recent
```

### 7.3 Shared types (in `packages/api/src/schemas/agent.ts`)

```ts
export const agentEvent = z.discriminatedUnion("type", [
  z.object({ type: z.literal("message.created"), message_id: z.string().uuid() }),
  z.object({ type: z.literal("text.delta"), delta: z.string() }),
  z.object({ type: z.literal("tool.start"), tool_id: z.string(), name: z.string(),
             args_preview: z.unknown(), step_summary: z.string() }),
  z.object({ type: z.literal("tool.result"), tool_id: z.string(),
             summary: z.string(), ok: z.boolean() }),
  z.object({ type: z.literal("card.proposal"), proposal_id: z.string().uuid(),
             kind: proposalKind, payload: z.unknown() }),
  z.object({ type: z.literal("workspace.update"), proposal_id: z.string().uuid(),
             kind: proposalKind, payload: z.unknown() }),
  z.object({ type: z.literal("error"), code: z.string(), message: z.string(),
             retriable: z.boolean() }),
  z.object({ type: z.literal("done"), message_id: z.string().uuid() }),
]);
export type AgentEvent = z.infer<typeof agentEvent>;
```

### 7.4 State (Zustand, shared in `packages/store/src/agent-store.ts`)

```ts
interface AgentState {
  sessionId: string | null;
  messages: AgentMessage[];
  currentTurn: {
    text: string;                  // accumulated from text.delta
    steps: ToolStep[];             // from tool.start / tool.result pairs
    proposal: Proposal | null;
    workspace: WorkspaceArtifact | null;
    error: AgentError | null;
  } | null;

  newSession(): Promise<void>;
  loadSession(id: string): Promise<void>;
  startTurn(text: string): Promise<void>;
  confirmProposal(proposalId: string, edits?: Record<string, unknown>): Promise<void>;
  cancelProposal(proposalId: string): Promise<void>;
}
```

`startTurn`:

1. Append the user message locally (optimistic).
2. Open SSE via `fetch` (web) / `EventSource` polyfill (mobile).
3. Push each event into `currentTurn`.
4. On `done`, collapse `currentTurn` into a finalized `AgentMessage`, append to `messages`, reset `currentTurn`.
5. On `error`, surface an `<ErrorCard>` in the in-progress message; offer a retry that re-sends the same user text.

### 7.5 Workspace mirroring (web)

`<Workspace>` is a pure projection of `agentStore.currentTurn?.workspace ?? lastMessageWithArtifact?.workspace`. Confirm/Cancel buttons live in the **inline card** only — the workspace is read-only. Single source of truth for affordances.

### 7.6 Composer (shared push-to-talk)

Behaviour mirrors the existing mobile voice modal:

- Empty input → mic button. Hold-to-talk: `mousedown`/`touchstart` starts recording, `mouseup`/`touchend`/`mouseleave` stops + uploads to `/voice/transcribe` + dispatches the transcript as the new turn.
- Text in input → arrow-up "send" button. `Enter` sends.
- Low-confidence STT result automatically routes through the agent path (see §8).

---

## 8. Voice routing (hybrid)

`voice_command_service.parse_voice_command` already returns:

```python
VoiceParseResponse(
    intent: Literal["add_transaction", "query", "unknown"],
    confidence: float | None,
    transcript: str,
    draft: VoiceCommandDraft | None,
    ...
)
```

Add one branch at the end:

```python
if response.intent == "unknown" or (response.confidence is not None and response.confidence < 0.55):
    # Hand off to the agent: create or reuse the user's active agent session,
    # return its id + transcript. Frontend navigates to /agent and auto-sends.
    session = await agent_service.get_or_create_active_session(user.id)
    return VoiceParseResponse(
        intent="agent_handoff",
        agent_session_id=session.id,
        transcript=response.transcript,
        draft=None,
        ...
    )
```

Frontend (web `voice-modal.tsx`, mobile `voice.tsx`) handles `intent === "agent_handoff"` by:

1. Closing the voice modal.
2. Routing to the agent screen with the transcript pre-loaded as the next user message.
3. Calling `startTurn(transcript)` automatically.

Anything not matching that branch stays on the existing fast Groq STT-and-parse path — zero regression for confident commands like "200 on coffee".

---

## 9. Sequencing — phases

Each phase ends with a demoable scenario from the designer's `SCENARIOS` map (`agent-screen.jsx`).

| Phase | Scope | Demo scenario |
|---|---|---|
| **P1. Skeleton** | Routes (`/app/agent`, `(tabs)/agent.tsx`). Empty Hub, header, text-only composer. `agent_service.run_turn` wired with **only `list_transactions`** + reply stream. Envelope validation + retry. Session+message DB writes. No proposals yet. | "Show my last 5 transactions" → tool runs, text reply streams. |
| **P2. Tool loop + ThinkingTrace** | Full read tool registry (tools 1-8). Parallel tool dispatch. `tool.start`/`tool.result` events. `<ThinkingTrace>` + `<ToolCard>` components. `chat_messages.tool_uses/tool_results` persisted. | "Where did my money go last month vs this month?" → assistant pulls + summarizes in text (chart card lands in P4). |
| **P3. First write proposal — recurring** | `propose_create_recurring` tool. `agent_proposals` table + migration. `/agent/proposals/{id}/commit` + `/cancel`. `<RecurringConfirm>` component. Hallucination guard for proposals. | "Set rent of ₹28,000 as recurring monthly" → review card → confirm. Rule appears in `/recurring`. |
| **P4. ChartCard + analytics** | `<ChartCard>` with alt-view chips (Compare M/M, Total trend, April split). `category_breakdown` + `spending_trend` tools return chart-ready payloads. | "Where did my money go…" now renders the bar chart inline. |
| **P5. Distribute proposal + Workspace pane (web)** | `propose_distribute_transaction` + `<DistributeConfirm>`. `search_merchants` for "MacBook → Apple Store" fuzzy lookup. `<Workspace>` right pane on web. `workspace.update` SSE events. | "Spread my ₹62,000 MacBook over a few months" → review card inline + mirror in workspace → confirm. |
| **P6. Audit proposal (batch)** | `list_recurring(include_usage=true)` computes last-fire-vs-created-at signal. `propose_pause_recurring` / `propose_cancel_recurring` (batch). `<AuditConfirm>` checkbox card. | "Cancel unused subscriptions" → checkboxes pre-selected → confirm. |
| **P7. Voice handoff** | Confidence threshold branch in `voice_command_service.parse_voice_command`. Frontend handlers for `intent="agent_handoff"`. Auto-route + auto-send. | Speak "Pay my BESCOM bill" → hands off to agent → renders `<ErrorCard>` (we don't have bill-pay; demo of graceful failure). |
| **P8. Session persistence + history** | `+` (new chat) and history (↻) icons functional. Past sessions list + replay. `chat_sessions.title` auto-generated from first user message. | Switch between sessions, resume mid-flow. |
| **P9. Polish + edge cases** | `<ErrorCard>` (billpay-style). Clarification flow (`scope` scenario — agent emits a "narrow this for me" envelope when ambiguous). Hub `<AutomationList>` and `<RecentActionsList>` pull real data. Nightly proposal-expiry Celery job. | Hub renders real data; clarify-flow narrows ambiguous asks. |

P1-P5 is the MVP that demonstrates the design's core promise. P6-P9 round it out.

---

## 10. Open questions (decide before P1 starts)

1. **Render free tier and SSE.** Render free instances close idle TCP connections at 30s. A multi-tool agent turn can run > 30s. Either:
   - move the backend to a paid Render plan (recommended), or
   - aggressively flush keepalives, or
   - chunk turns so no single SSE response exceeds 25s.
2. **Proposal TTL.** 24h is the default. If the user lets a `distribute` proposal sit overnight, the source month's budget may have shifted. Confirm 24h is OK, or shrink to 1h for distribute specifically.
3. **Web home → agent voice handoff routing.** Mobile is straightforward (tab nav). On web, today's voice modal lives on the dashboard. Decide: should `intent=agent_handoff` open `/app/agent` and auto-send, or just push the transcript into the agent session silently while staying on `/app`?
4. **Cost ceiling alarm.** Even at $0.001 per turn, a misbehaving session loop could ratchet up cost. Add a soft cap per user per day (e.g. 200 turns) and a Sentry breadcrumb when 80% of cap is reached.
5. **Hub auto-suggestions vs scripted chips.** The designer's chips are static ("Spread a big purchase" etc.). Stay static for v1, or have the model generate 3 dynamic chips based on the user's actual data (e.g. "Find your biggest expense this month")? Static is simpler; deferred to P9 if we want dynamic.

---

## 11. Risks + mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Llama 3.3 70B hallucinates a transaction_id and we commit nonsense | Medium without guard, Low with | §3.3 hallucination guard for write proposals — transaction_id must appear in a prior tool result this turn |
| JSON-mode response occasionally malformed | Low on 70B, Medium on 8B | 2 retries on `ValidationError`, planning runs on 70B only |
| 10-retry Groq stack adds latency under partial outage | High during incidents | Exponential backoff caps at 8s × last 5 attempts ≈ 47s total. After that, `<ErrorCard>` with retry. Acceptable. |
| Confirmation card lets user edit values that don't match the proposal | Medium | Server re-validates `edits` against the proposal payload at commit time; out-of-bounds edits (e.g. months > 24) are rejected with a 422 |
| Streaming reply gets cut off by network blip mid-stream | Medium | Persist the assistant message **after** planning, not after reply. If reply stream dies, the assistant message exists in DB without `text` — frontend shows a "retry reply" affordance |

---

## 12. What this plan deliberately does **not** include

- Multi-currency in the agent. Memory: multi-currency is deferred.
- Agent-initiated push notifications. Out of scope for v1.
- Voice on the assistant tab beyond push-to-talk (e.g. continuous listening / wake-word). Out of scope.
- Tools that hit external APIs (bill payment, brokerage, banking integration). The `billpay` scenario in the designer's mocks intentionally renders an `<ErrorCard>` — we ship that as the demo of how the agent fails gracefully, not as a real feature.
- RAG over user data. The `rag/` placeholder in `backend/app/` stays empty for v1. The agent reads via tools, not vector search. RAG is a future expansion for "what did I spend on coffee last summer" style fuzzy time queries.
