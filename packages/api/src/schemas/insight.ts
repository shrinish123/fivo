import { z } from "zod";

export const insightStatus = z.enum(["active", "dismissed", "executed"]);
export type InsightStatus = z.infer<typeof insightStatus>;

export const insightResponse = z.object({
  id: z.string().uuid(),
  insight_type: z.string(),
  title: z.string(),
  description: z.string(),
  impact_value: z.coerce.number().nullable().optional(),
  impact_percentage: z.coerce.number().nullable().optional(),
  category: z.string().nullable().optional(),
  action_type: z.string().nullable().optional(),
  status: insightStatus,
  data: z.record(z.string(), z.unknown()).nullable().optional(),
  created_at: z.string().datetime(),
});
export type InsightResponse = z.infer<typeof insightResponse>;

export const insightListResponse = z.object({
  items: z.array(insightResponse),
});
export type InsightListResponse = z.infer<typeof insightListResponse>;

export const insightGenerationResponse = z.object({
  generated: z.coerce.number().int(),
  items: z.array(insightResponse),
});
export type InsightGenerationResponse = z.infer<
  typeof insightGenerationResponse
>;

export const insightFeedResponse = z.object({
  items: z.array(insightResponse),
  age_seconds: z.coerce.number().int().nullable().optional(),
  refreshing: z.boolean(),
});
export type InsightFeedResponse = z.infer<typeof insightFeedResponse>;
