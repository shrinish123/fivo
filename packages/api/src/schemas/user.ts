import { z } from "zod";

// Languages the Bolna call agent is configured for (mirrors the backend's
// CallLanguage).
// Matches backend app/agent/languages.py and the Bolna agent's languages.
export const callLanguage = z.enum(["en", "hi", "mr", "ta", "bn", "te"]);
export type CallLanguage = z.infer<typeof callLanguage>;

export const userResponse = z.object({
  id: z.string().uuid(),
  email: z.string().email(),
  first_name: z.string(),
  last_name: z.string(),
  full_name: z.string(),
  tier: z.string(),
  preferred_currency: z.string(),
  timezone: z.string(),
  avatar_url: z.string().nullable(),
  is_active: z.boolean(),
  // Onboarding stamp — null means the onboarding modal should still show
  onboarded_at: z.string().datetime().nullable().optional(),
  // A "Try Fivo" sandbox account: seeded, no phone calls, gone after a day.
  is_demo: z.boolean().optional(),
  // Set on a lender's staff accounts (the lender board).
  lender_id: z.string().nullable().optional(),
  // Daily check-in call. Optional so older API builds still parse.
  phone_number: z.string().nullable().optional(),
  call_language: callLanguage.optional(),
  daily_call_enabled: z.boolean().optional(),
  // "HH:MM:SS", in the user's timezone.
  daily_call_time: z.string().nullable().optional(),
  // Which weekdays the daily call runs: bit 0 = Monday … bit 6 = Sunday.
  daily_call_days: z.number().int().min(1).max(127).optional(),
  // What calls mention: weekly goal progress, the budget heads-up.
  call_goal_updates: z.boolean().optional(),
  call_budget_alerts: z.boolean().optional(),
  call_budget_edits: z.boolean().optional(),
  call_stats_enabled: z.boolean().optional(),
  // Opt-in: the logging streak, and one retry after a missed call.
  streaks_enabled: z.boolean().optional(),
  call_retry_enabled: z.boolean().optional(),
  call_retry_minutes: z.number().int().optional(),
  weekly_review_enabled: z.boolean().optional(),
  // 0 = Monday … 6 = Sunday.
  weekly_review_day: z.number().int().min(0).max(6).optional(),
  weekly_review_time: z.string().nullable().optional(),
  created_at: z.string().datetime(),
  updated_at: z.string().datetime(),
});
export type UserResponse = z.infer<typeof userResponse>;

export const userCreate = z.object({
  email: z.string().email(),
  password: z.string().min(8).max(128),
  first_name: z.string().min(1).max(100),
  last_name: z.string().min(1).max(100),
  // Left out, the server's default applies (INR).
  preferred_currency: z.string().max(3).optional(),
  timezone: z.string().max(50).optional(),
});
export type UserCreate = z.infer<typeof userCreate>;

export const userUpdate = z.object({
  first_name: z.string().min(1).max(100).optional(),
  last_name: z.string().min(1).max(100).optional(),
  preferred_currency: z.string().max(3).optional(),
  timezone: z.string().max(50).optional(),
  avatar_url: z.string().nullable().optional(),
  phone_number: z
    .string()
    .regex(/^\+[1-9]\d{6,14}$/, "Use international format, e.g. +919876543210")
    .nullable()
    .optional(),
  call_language: callLanguage.optional(),
  daily_call_enabled: z.boolean().optional(),
  daily_call_time: z.string().nullable().optional(),
  // Which weekdays the daily call runs: bit 0 = Monday … bit 6 = Sunday.
  daily_call_days: z.number().int().min(1).max(127).optional(),
  // What calls mention: weekly goal progress, the budget heads-up.
  call_goal_updates: z.boolean().optional(),
  call_budget_alerts: z.boolean().optional(),
  call_budget_edits: z.boolean().optional(),
  call_stats_enabled: z.boolean().optional(),
  // Opt-in: the logging streak, and one retry after a missed call.
  streaks_enabled: z.boolean().optional(),
  call_retry_enabled: z.boolean().optional(),
  call_retry_minutes: z.union([z.literal(15), z.literal(30), z.literal(60)]).optional(),
  weekly_review_enabled: z.boolean().optional(),
  // 0 = Monday … 6 = Sunday.
  weekly_review_day: z.number().int().min(0).max(6).optional(),
  weekly_review_time: z.string().nullable().optional(),
});
export type UserUpdate = z.infer<typeof userUpdate>;

export const loginRequest = z.object({
  email: z.string().email(),
  password: z.string(),
  timezone: z.string().max(50).optional(),
});
export type LoginRequest = z.infer<typeof loginRequest>;

export const tokenResponse = z.object({
  access_token: z.string(),
  refresh_token: z.string(),
  token_type: z.literal("bearer"),
  user: userResponse,
});
export type TokenResponse = z.infer<typeof tokenResponse>;

export const refreshRequest = z.object({
  refresh_token: z.string(),
});
export type RefreshRequest = z.infer<typeof refreshRequest>;
