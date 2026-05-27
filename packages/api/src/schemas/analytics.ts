import { z } from "zod";

export const monthlySummaryResponse = z.object({
  month: z.string().regex(/^\d{4}-\d{2}$/),
  income: z.coerce.number(),
  expense: z.coerce.number(),
  net: z.coerce.number(),
  transaction_count: z.coerce.number().int(),
});
export type MonthlySummaryResponse = z.infer<typeof monthlySummaryResponse>;

export const categoryBreakdownItem = z.object({
  category_id: z.string().uuid().nullable(),
  category_name: z.string(),
  amount: z.coerce.number(),
  percentage: z.coerce.number(),
});
export type CategoryBreakdownItem = z.infer<typeof categoryBreakdownItem>;

export const categoryBreakdownResponse = z.object({
  date_from: z.string(),
  date_to: z.string(),
  transaction_type: z.string(),
  total: z.coerce.number(),
  items: z.array(categoryBreakdownItem),
});
export type CategoryBreakdownResponse = z.infer<
  typeof categoryBreakdownResponse
>;

export const trendPoint = z.object({
  month: z.string().regex(/^\d{4}-\d{2}$/),
  income: z.coerce.number(),
  expense: z.coerce.number(),
  net: z.coerce.number(),
});
export type TrendPoint = z.infer<typeof trendPoint>;

export const trendResponse = z.object({
  months: z.array(trendPoint),
});
export type TrendResponse = z.infer<typeof trendResponse>;

export const budgetVsActualItem = z.object({
  budget_id: z.string().uuid(),
  category_id: z.string().uuid(),
  category_name: z.string(),
  budgeted: z.coerce.number(),
  actual: z.coerce.number(),
  remaining: z.coerce.number(),
  utilization_pct: z.coerce.number(),
});
export type BudgetVsActualItem = z.infer<typeof budgetVsActualItem>;

export const budgetVsActualResponse = z.object({
  month: z.string().regex(/^\d{4}-\d{2}$/),
  items: z.array(budgetVsActualItem),
});
export type BudgetVsActualResponse = z.infer<typeof budgetVsActualResponse>;
