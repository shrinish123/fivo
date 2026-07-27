import { z } from "zod";

import { categoryResponse } from "./category";

export const budgetPeriod = z.enum(["monthly", "quarterly", "yearly"]);
export type BudgetPeriod = z.infer<typeof budgetPeriod>;

const moneyOut = z.coerce.number();
const dateOnly = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);

export const budgetResponse = z.object({
  id: z.string().uuid(),
  user_id: z.string().uuid(),
  category: categoryResponse,
  amount: moneyOut,
  period: z.string(),
  start_date: dateOnly,
  end_date: dateOnly.nullable(),
  is_active: z.boolean(),
  created_at: z.string().datetime(),
  updated_at: z.string().datetime(),
});
export type BudgetResponse = z.infer<typeof budgetResponse>;

export const budgetWithActualResponse = z.object({
  id: z.string().uuid(),
  // null for the overall (cross-category) budget created at onboarding.
  category: categoryResponse.nullable(),
  allocated: moneyOut,
  actual: moneyOut,
  percentage_used: moneyOut,
  status: z.string(), // on_track | warning | exceeded
  period: z.string(),
  remaining: moneyOut,
});
export type BudgetWithActualResponse = z.infer<typeof budgetWithActualResponse>;

export const budgetOverviewResponse = z.object({
  budgets: z.array(budgetWithActualResponse),
  total_allocated: moneyOut,
  total_spent: moneyOut,
  overall_percentage: moneyOut,
});
export type BudgetOverviewResponse = z.infer<typeof budgetOverviewResponse>;

export const budgetCreate = z.object({
  category_id: z.string().uuid(),
  amount: z.number().positive(),
  period: budgetPeriod.default("monthly"),
  start_date: dateOnly,
  end_date: dateOnly.nullable().optional(),
});
export type BudgetCreate = z.infer<typeof budgetCreate>;
