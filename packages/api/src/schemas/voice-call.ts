import { z } from "zod";

// One Bolna phone call with the user (GET/POST /voice-agent/calls).
export const voiceCallResponse = z.object({
  id: z.string().uuid(),
  // Agent chat session holding the call's transcript + staged expenses.
  session_id: z.string().uuid().nullable(),
  trigger: z.enum(["scheduled", "manual", "inbound", "web"]),
  call_date: z.string(),
  language: z.string(),
  // pending | dialing | error | any Bolna status (completed, no-answer, …)
  status: z.string(),
  duration_seconds: z.number().int().nullable(),
  cost: z.coerce.number().nullable(),
  recording_url: z.string().nullable(),
  error: z.string().nullable(),
  created_at: z.string().datetime(),
  // Expenses saved during the call.
  expense_count: z.number().int().default(0),
  expense_total: z.coerce.number().default(0),
});
export type VoiceCallResponse = z.infer<typeof voiceCallResponse>;

// GET /voice-agent/calls/{id} — the call plus what was said and saved.
export const voiceCallDetailResponse = voiceCallResponse.extend({
  transcript: z.array(
    z.object({ role: z.enum(["assistant", "user"]), text: z.string() }),
  ),
  transactions: z.array(
    z.object({
      id: z.string().uuid(),
      merchant_name: z.string(),
      amount: z.coerce.number(),
      transaction_type: z.string(),
      category: z.string().nullable(),
      occurred_at: z.string().datetime(),
    }),
  ),
});
export type VoiceCallDetailResponse = z.infer<typeof voiceCallDetailResponse>;

// POST /voice-agent/web-call — a call row plus the Bolna Web Call SDK
// session to join it with. The session is single-use with a ~120s TTL,
// so it's passed straight to BolnaWebCall and never stored.
export const webCallResponse = z.object({
  call: voiceCallResponse,
  session: z.record(z.string(), z.unknown()),
});
export type WebCallResponse = z.infer<typeof webCallResponse>;
