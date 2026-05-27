import { z } from "zod";

export const budgetOverallProgressResponse = z.object({
  has_budget: z.boolean(),
  amount: z.coerce.number(),
  spent: z.coerce.number(),
  remaining: z.coerce.number(),
  utilization_pct: z.coerce.number(),
  currency: z.string(),
  period: z.string(),
});
export type BudgetOverallProgressResponse = z.infer<
  typeof budgetOverallProgressResponse
>;

export interface OnboardingCompletePayload {
  preferred_currency?: string;
  opening_balance?: number | string;
  monthly_budget_amount?: number | string;
  monthly_budget_start_date?: string;
}
