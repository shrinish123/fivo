import { z } from "zod";

export const categoryResponse = z.object({
  id: z.string().uuid(),
  user_id: z.string().uuid().nullable(),
  name: z.string(),
  icon: z.string(),
  color: z.string(),
  parent_id: z.string().uuid().nullable(),
  is_default: z.boolean(),
  created_at: z.string().datetime(),
});
export type CategoryResponse = z.infer<typeof categoryResponse>;

export const categoryCreate = z.object({
  name: z.string().min(1).max(50),
  icon: z.string().max(50).default("category"),
  color: z
    .string()
    .regex(/^#[0-9a-fA-F]{6}$/)
    .default("#6BD8CB"),
  parent_id: z.string().uuid().nullable().optional(),
});
export type CategoryCreate = z.infer<typeof categoryCreate>;

export const categoryUpdate = categoryCreate.partial();
export type CategoryUpdate = z.infer<typeof categoryUpdate>;
