import { z } from "zod";

import { categoryResponse } from "./category";

export const recurrenceFrequency = z.enum([
  "daily",
  "weekly",
  "monthly",
  "yearly",
]);
export type RecurrenceFrequency = z.infer<typeof recurrenceFrequency>;

const moneyOut = z.coerce.number();
const dateOnly = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);

export const recurringResponse = z.object({
  id: z.string().uuid(),
  user_id: z.string().uuid(),
  account_id: z.string().uuid(),
  category: categoryResponse.nullable().optional(),
  merchant_name: z.string(),
  amount: moneyOut,
  transaction_type: z.string(),
  payment_method: z.string(),
  description: z.string().nullable(),
  frequency: z.string(),
  interval: z.number().int(),
  start_date: dateOnly,
  end_date: dateOnly.nullable(),
  next_run_date: dateOnly,
  last_run_date: dateOnly.nullable(),
  is_active: z.boolean(),
  created_at: z.string().datetime(),
  updated_at: z.string().datetime(),
});
export type RecurringResponse = z.infer<typeof recurringResponse>;

export const recurringCreate = z.object({
  account_id: z.string().uuid().optional(),
  merchant_name: z.string().min(1).max(200),
  category_id: z.string().uuid().nullable().optional(),
  amount: z.number().positive(),
  transaction_type: z.enum(["expense", "income"]).default("expense"),
  payment_method: z
    .enum(["upi", "card", "bank_transfer", "cash", "wallet"])
    .default("card"),
  description: z.string().nullable().optional(),
  frequency: recurrenceFrequency,
  interval: z.number().int().min(1).max(365).default(1),
  // Required. Caller decides when the rule first fires. <= today
  // inline-materializes the first occurrence in the same request;
  // > today defers until materialize_due picks it up on that date.
  start_date: dateOnly,
  end_date: dateOnly.nullable().optional(),
});
export type RecurringCreate = z.infer<typeof recurringCreate>;

export const recurringUpdate = z.object({
  merchant_name: z.string().min(1).max(200).optional(),
  category_id: z.string().uuid().nullable().optional(),
  amount: z.number().positive().optional(),
  transaction_type: z.enum(["expense", "income"]).optional(),
  payment_method: z
    .enum(["upi", "card", "bank_transfer", "cash", "wallet"])
    .optional(),
  description: z.string().nullable().optional(),
  frequency: recurrenceFrequency.optional(),
  interval: z.number().int().min(1).max(365).optional(),
  end_date: dateOnly.nullable().optional(),
  is_active: z.boolean().optional(),
});
export type RecurringUpdate = z.infer<typeof recurringUpdate>;
