import { z } from "zod";

// One Bolna phone call with the user (GET/POST /voice-agent/calls).
export const voiceCallResponse = z.object({
  id: z.string().uuid(),
  // Agent chat session holding the call's transcript + staged expenses.
  session_id: z.string().uuid().nullable(),
  trigger: z.enum(["scheduled", "retry", "manual", "inbound", "web"]),
  // daily = the evening check-in; review = the weekly review.
  kind: z.enum(["daily", "review", "reminder"]).default("daily"),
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

export type CallKind = "daily" | "review" | "reminder";

// GET /voice-agent/goal — the goal set on the latest weekly review, with
// its progress; null when there's none running.
export const weeklyGoalResponse = z.object({
  label: z.string(),
  category: z.string().nullable(),
  amount: z.coerce.number(),
  spent: z.coerce.number(),
  left: z.coerce.number(),
  days_left: z.number().int(),
  start_date: z.string(),
  end_date: z.string(),
  is_over: z.boolean(),
  // Set on a review and starting tomorrow.
  is_upcoming: z.boolean(),
});
export type WeeklyGoalResponse = z.infer<typeof weeklyGoalResponse>;

// GET /voice-agent/streak — days in a row with something logged, the best
// run, and the last 14 days (oldest first). "off" = not a call day,
// "before" = before the account existed.
export const streakResponse = z.object({
  current: z.number().int(),
  best: z.number().int(),
  today_done: z.boolean(),
  days: z.array(
    z.object({
      date: z.string(),
      status: z.enum(["done", "missed", "off", "today", "before"]),
    }),
  ),
});
export type StreakResponse = z.infer<typeof streakResponse>;


// GET /voice-agent/stats — the last 30 days of calls: how many rang, how
// many were picked up, length, items saved per call, days with something
// logged. Shown on Calls when the user turns it on in Settings.
export const callStatsResponse = z.object({
  days: z.number().int(),
  calls: z.number().int(),
  answered: z.number().int(),
  answer_rate: z.number().nullable(),
  avg_seconds: z.number().int().nullable(),
  items_logged: z.number().int(),
  items_per_call: z.number().nullable(),
  days_logged: z.number().int(),
  by_kind: z.record(z.string(), z.number().int()),
});
export type CallStatsResponse = z.infer<typeof callStatsResponse>;
