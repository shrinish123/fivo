import { z } from "zod";

export const paginatedResponse = z.object({
  page: z.number().int(),
  per_page: z.number().int(),
  total_items: z.number().int(),
  total_pages: z.number().int(),
});
export type PaginatedResponse = z.infer<typeof paginatedResponse>;

export const messageResponse = z.object({
  message: z.string(),
});
export type MessageResponse = z.infer<typeof messageResponse>;

export const apiErrorResponse = z.object({
  detail: z.union([
    z.string(),
    z.object({
      code: z.string(),
      message: z.string(),
      details: z.array(z.unknown()).optional(),
    }),
  ]),
});
export type ApiErrorResponse = z.infer<typeof apiErrorResponse>;
