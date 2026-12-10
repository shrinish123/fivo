import { z } from "zod";

const moneyOut = z.coerce.number();
const dateOnly = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);

export const monthlySummaryResponse = z.object({
  month: z.string().regex(/^\d{4}-\d{2}$/),
  income: z.coerce.number(),
  expense: z.coerce.number(),
  net: z.coerce.number(),
  transaction_count: z.coerce.number().int(),
});
export type MonthlySummaryResponse = z.infer<typeof monthlySummaryResponse>;

/** A month's spending day by day beside the month before (index 0 is the
 *  1st), the days with something logged, and the overall monthly budget. */
export const dailySpendResponse = z.object({
  month: z.string().regex(/^\d{4}-\d{2}$/),
  today: dateOnly.nullable(),
  spend: z.array(moneyOut),
  previous_month: z.string().regex(/^\d{4}-\d{2}$/),
  previous_spend: z.array(moneyOut),
  logged: z.array(z.boolean()),
  budget: moneyOut.nullable(),
  budget_starts_on: dateOnly.nullable(),
  currency: z.string(),
});
export type DailySpendResponse = z.infer<typeof dailySpendResponse>;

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
  // Null = the user's overall (cross-category) budget; surfaced as "Overall".
  category_id: z.string().uuid().nullable(),
  category_name: z.string(),
  budgeted: z.coerce.number(),
  actual: z.coerce.number(),
  remaining: z.coerce.number(),
  utilization_pct: z.coerce.number(),
});
export type BudgetVsActualItem = z.infer<typeof budgetVsActualItem>;

export const budgetContributionItem = z.object({
  transaction_id: z.string().uuid(),
  merchant_name: z.string(),
  occurred_at: z.string().datetime(),
  contribution: moneyOut,
  source_amount: moneyOut,
  is_distributed: z.boolean(),
  distribution_months: z.number().int().nullable().optional(),
  distribution_start_month: dateOnly.nullable().optional(),
  distribution_end_month: dateOnly.nullable().optional(),
});
export type BudgetContributionItem = z.infer<typeof budgetContributionItem>;

export const budgetContributionsResponse = z.object({
  month: z.string().regex(/^\d{4}-\d{2}$/),
  category_id: z.string().uuid().nullable(),
  category_name: z.string(),
  total: moneyOut,
  items: z.array(budgetContributionItem),
});
export type BudgetContributionsResponse = z.infer<
  typeof budgetContributionsResponse
>;

export const budgetVsActualResponse = z.object({
  month: z.string().regex(/^\d{4}-\d{2}$/),
  items: z.array(budgetVsActualItem),
});
export type BudgetVsActualResponse = z.infer<typeof budgetVsActualResponse>;
