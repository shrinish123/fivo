import { z } from "zod";

export const proposalKind = z.enum([
  "distribute",
  "recurring",
  "audit",
  "transaction",
  "budget",
]);
export type ProposalKind = z.infer<typeof proposalKind>;

export const agentSessionResponse = z.object({
  id: z.string().uuid(),
  title: z.string().nullable(),
  created_at: z.string().datetime(),
  updated_at: z.string().datetime(),
  // The chat list (D5): last reply, drafts waiting, notes kept, and for a
  // search, the line that matched.
  preview: z.string().nullable().optional(),
  drafts_waiting: z.number().int().optional(),
  notes: z.number().int().optional(),
  match: z.string().nullable().optional(),
});
export type AgentSessionResponse = z.infer<typeof agentSessionResponse>;

export const agentToolUse = z.object({
  tool_use_id: z.string(),
  name: z.string(),
  args: z.record(z.string(), z.unknown()),
  step_summary: z.string(),
});
export type AgentToolUse = z.infer<typeof agentToolUse>;

export const agentToolResult = z.object({
  tool_use_id: z.string(),
  result: z.record(z.string(), z.unknown()),
  ok: z.boolean(),
});
export type AgentToolResult = z.infer<typeof agentToolResult>;

// A draft made in a turn, as the conversation history shows it.
export const agentMessageProposal = z.object({
  id: z.string().uuid(),
  kind: z.string(),
  payload: z.record(z.string(), z.unknown()),
  status: z.enum(["proposed", "committed", "cancelled", "expired"]),
});
export type AgentMessageProposal = z.infer<typeof agentMessageProposal>;

export const agentMessageResponse = z.object({
  id: z.string().uuid(),
  session_id: z.string().uuid(),
  role: z.enum(["user", "assistant"]),
  content: z.string(),
  tool_uses: z.array(agentToolUse).nullable(),
  tool_results: z.array(agentToolResult).nullable(),
  proposals: z.array(agentMessageProposal),
  created_at: z.string().datetime(),
});
export type AgentMessageResponse = z.infer<typeof agentMessageResponse>;

// What the user asked the agent to keep in mind (D4): a correction, an
// amount set aside or plan, a rule for its answers.
export const agentFact = z.object({
  id: z.string().uuid(),
  kind: z.enum(["correction", "plan", "rule"]),
  text: z.string(),
  every_chat: z.boolean(),
  created_at: z.string().nullable(),
});
export type AgentFact = z.infer<typeof agentFact>;

export const agentMessageListResponse = z.object({
  session_id: z.string().uuid(),
  messages: z.array(agentMessageResponse),
});
export type AgentMessageListResponse = z.infer<typeof agentMessageListResponse>;

export const agentTurnRequest = z.object({
  session_id: z.string().uuid().nullable().optional(),
  content: z.string().min(1).max(8000),
});
export type AgentTurnRequest = z.infer<typeof agentTurnRequest>;

// --- SSE event payloads -----------------------------------------------------
//
// The shape mirrors the backend ``_sse`` emitter in agent_service.run_turn.
// Discriminated on `type` so consumers can switch exhaustively.

export const agentEvent = z.discriminatedUnion("type", [
  z.object({
    type: z.literal("message.created"),
    message_id: z.string().uuid(),
    session_id: z.string().uuid(),
  }),
  z.object({
    type: z.literal("text.delta"),
    delta: z.string(),
  }),
  z.object({
    type: z.literal("tool.start"),
    tool_id: z.string(),
    name: z.string(),
    args_preview: z.record(z.string(), z.unknown()),
    step_summary: z.string(),
  }),
  z.object({
    type: z.literal("tool.result"),
    tool_id: z.string(),
    summary: z.string(),
    ok: z.boolean(),
    data: z.record(z.string(), z.unknown()).optional(),
  }),
  z.object({
    type: z.literal("card.proposal"),
    proposal_id: z.string().uuid(),
    kind: proposalKind,
    payload: z.record(z.string(), z.unknown()),
  }),
  z.object({
    type: z.literal("workspace.update"),
    proposal_id: z.string().uuid(),
    kind: proposalKind,
    payload: z.record(z.string(), z.unknown()),
  }),
  z.object({
    type: z.literal("error"),
    code: z.string(),
    message: z.string(),
    retriable: z.boolean(),
  }),
  z.object({
    type: z.literal("fact.kept"),
    ...agentFact.shape,
  }),
  z.object({
    type: z.literal("done"),
    message_id: z.string().uuid(),
  }),
]);

// Event names this client knows. A newer server may send others; those
// are skipped, not reported as errors.
export const agentEventTypes: ReadonlySet<string> = new Set(
  agentEvent.options.map((o) => o.shape.type.value),
);
export type AgentEvent = z.infer<typeof agentEvent>;

// --- Proposal payloads + commit/cancel responses ---------------------------
//
// Each `kind` has its own payload schema; the agent_event.card.proposal
// event uses `z.record` because the shape is kind-dependent. Frontend
// switches on kind and parses with the right schema.

// `kind` is pinned by a CHECK constraint on agent_proposals, so a second
// write against the same resource (edit a transaction, undo a spread)
// reuses the kind and discriminates with `op`. Cards switch on it to pick
// their copy, their editable fields, and whether the action is
// destructive.
export const proposalOp = z.enum([
  "create",
  "update",
  "delete",
  "set",
  "clear",
  "pause",
  "cancel",
]);
export type ProposalOp = z.infer<typeof proposalOp>;

export const distributeProposalPayload = z.object({
  proposal_id: z.string().uuid().optional(),
  op: z.literal("set").optional(),
  transaction_id: z.string().uuid(),
  merchant_name: z.string(),
  total: z.string(),
  months: z.number().int().min(2).max(24),
  start_month: z.string(),
  per_month: z.string(),
  schedule: z.array(
    z.object({
      period_start: z.string(),
      amount: z.string(),
    }),
  ),
});
export type DistributeProposalPayload = z.infer<typeof distributeProposalPayload>;

export const clearDistributionProposalPayload = z.object({
  proposal_id: z.string().uuid().optional(),
  op: z.literal("clear"),
  transaction_id: z.string().uuid(),
  merchant_name: z.string(),
  total: z.string(),
  months: z.number().int(),
  restore_month: z.string(),
});
export type ClearDistributionProposalPayload = z.infer<
  typeof clearDistributionProposalPayload
>;

export const transactionProposalPayload = z.object({
  proposal_id: z.string().uuid().optional(),
  op: z.enum(["create", "update", "delete"]).optional(),
  // Present only on op="update" / "delete" — a create has no row yet.
  transaction_id: z.string().uuid().optional(),
  merchant_name: z.string(),
  amount: z.string(),
  transaction_type: z.enum(["expense", "income"]),
  category_id: z.string().uuid().nullable().optional(),
  category_name: z.string().nullable().optional(),
  // Creates pin an account; edits leave the existing one alone.
  account_id: z.string().uuid().optional(),
  account_name: z.string().optional(),
  occurred_at: z.string().optional(),
  description: z.string().nullable().optional(),
  payment_method: z.string().optional(),
  changed_fields: z.array(z.string()).optional(),
  previous: z.record(z.string(), z.unknown()).optional(),
});
export type TransactionProposalPayload = z.infer<typeof transactionProposalPayload>;

export const recurringProposalPayload = z.object({
  // proposal_id is injected by the agent into the envelope payload; the
  // tool result that originally produced it carries the canonical id.
  proposal_id: z.string().uuid().optional(),
  op: z.enum(["create", "update"]).optional(),
  recurring_id: z.string().uuid().optional(),
  merchant_name: z.string(),
  amount: z.string(), // Decimal serialized as string
  transaction_type: z.enum(["expense", "income"]).optional(),
  category_id: z.string().uuid().nullable().optional(),
  category_name: z.string().nullable().optional(),
  account_id: z.string().uuid().optional(),
  account_name: z.string().optional(),
  frequency: z.enum(["daily", "weekly", "monthly", "yearly"]),
  interval: z.number().int().min(1),
  start_date: z.string().optional(), // ISO date
  description: z.string().nullable().optional(),
  payment_method: z.string().optional(),
  changed_fields: z.array(z.string()).optional(),
  previous: z.record(z.string(), z.unknown()).optional(),
});
export type RecurringProposalPayload = z.infer<typeof recurringProposalPayload>;

export const budgetProposalPayload = z.object({
  proposal_id: z.string().uuid().optional(),
  op: z.literal("create").optional(),
  category_id: z.string().uuid(),
  category_name: z.string(),
  amount: z.string(),
  period: z.enum(["monthly", "quarterly", "yearly"]),
  start_date: z.string(), // ISO date
});
export type BudgetProposalPayload = z.infer<typeof budgetProposalPayload>;

// Result shape of the `prepare_export` read tool. Not a proposal — the
// tool hands back an endpoint descriptor and the UI renders a download
// button that fetches it with the user's own auth.
export const agentExportDescriptor = z.object({
  format: z.enum(["csv", "pdf"]),
  path: z.string(),
  params: z.record(z.string(), z.string()),
  label: z.string(),
});
export type AgentExportDescriptor = z.infer<typeof agentExportDescriptor>;

export const agentProposalResponse = z.object({
  id: z.string().uuid(),
  session_id: z.string().uuid(),
  message_id: z.string().uuid().nullable(),
  kind: proposalKind,
  payload: z.record(z.string(), z.unknown()),
  status: z.enum(["proposed", "committed", "cancelled", "expired"]),
  result_id: z.string().uuid().nullable(),
  committed_at: z.string().nullable(),
  expires_at: z.string(),
  created_at: z.string(),
});
export type AgentProposalResponse = z.infer<typeof agentProposalResponse>;

export const agentProposalCommitResponse = z.object({
  proposal: agentProposalResponse,
  resource: z.record(z.string(), z.unknown()),
});
export type AgentProposalCommitResponse = z.infer<
  typeof agentProposalCommitResponse
>;

export const agentRecentAction = z.object({
  id: z.string().uuid(),
  kind: proposalKind,
  payload: z.record(z.string(), z.unknown()),
  result_id: z.string().uuid().nullable(),
  committed_at: z.string().nullable(),
});
export type AgentRecentAction = z.infer<typeof agentRecentAction>;
