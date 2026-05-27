import { z } from "zod";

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
  created_at: z.string().datetime(),
  updated_at: z.string().datetime(),
});
export type UserResponse = z.infer<typeof userResponse>;

export const userCreate = z.object({
  email: z.string().email(),
  password: z.string().min(8).max(128),
  first_name: z.string().min(1).max(100),
  last_name: z.string().min(1).max(100),
  preferred_currency: z.string().max(3).default("USD"),
});
export type UserCreate = z.infer<typeof userCreate>;

export const userUpdate = z.object({
  first_name: z.string().min(1).max(100).optional(),
  last_name: z.string().min(1).max(100).optional(),
  preferred_currency: z.string().max(3).optional(),
  timezone: z.string().max(50).optional(),
  avatar_url: z.string().nullable().optional(),
});
export type UserUpdate = z.infer<typeof userUpdate>;

export const loginRequest = z.object({
  email: z.string().email(),
  password: z.string(),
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
