import { z } from "zod";

export const chatSessionResponse = z.object({
  id: z.string().uuid(),
  title: z.string().nullable(),
  created_at: z.string().datetime(),
  updated_at: z.string().datetime(),
});
export type ChatSessionResponse = z.infer<typeof chatSessionResponse>;

export const chatMessageResponse = z.object({
  id: z.string().uuid(),
  session_id: z.string().uuid(),
  role: z.enum(["user", "assistant"]),
  content: z.string(),
  visualization_data: z.record(z.string(), z.unknown()).nullable(),
  created_at: z.string().datetime(),
});
export type ChatMessageResponse = z.infer<typeof chatMessageResponse>;

export const chatMessageListResponse = z.object({
  session_id: z.string().uuid(),
  messages: z.array(chatMessageResponse),
});
export type ChatMessageListResponse = z.infer<typeof chatMessageListResponse>;

export const chatSessionCreate = z.object({
  title: z.string().max(200).nullable().optional(),
});
export type ChatSessionCreate = z.infer<typeof chatSessionCreate>;

export const chatMessageCreate = z.object({
  content: z.string().min(1).max(8000),
});
export type ChatMessageCreate = z.infer<typeof chatMessageCreate>;
