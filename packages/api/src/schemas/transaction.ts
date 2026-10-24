import { z } from "zod";

import { categoryResponse } from "./category";
import { paginatedResponse } from "./common";

export const transactionType = z.enum(["income", "expense"]);
export type TransactionType = z.infer<typeof transactionType>;

export const paymentMethod = z.enum([
  "upi",
  "card",
  "bank_transfer",
  "cash",
  "wallet",
]);
export type PaymentMethod = z.infer<typeof paymentMethod>;

export const transactionStatus = z.enum([
  "completed",
  "pending",
  "failed",
  "cancelled",
]);
export type TransactionStatus = z.infer<typeof transactionStatus>;

const moneyOut = z.coerce.number();
const dateOnly = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);

export const transactionAllocationItem = z.object({
  id: z.string().uuid(),
  period_start: dateOnly,
  period_end: dateOnly,
  amount: moneyOut,
  is_projected: z.boolean(),
});
export type TransactionAllocationItem = z.infer<typeof transactionAllocationItem>;

export const transactionDistributionResponse = z.object({
  months: z.number().int(),
  start_month: dateOnly,
  end_month: dateOnly,
  allocations: z.array(transactionAllocationItem),
});
export type TransactionDistributionResponse = z.infer<
  typeof transactionDistributionResponse
>;

export const transactionResponse = z.object({
  id: z.string().uuid(),
  user_id: z.string().uuid(),
  account_id: z.string().uuid(),
  category: categoryResponse.nullable(),
  merchant_name: z.string(),
  amount: moneyOut,
  transaction_type: z.string(),
  payment_method: z.string(),
  description: z.string().nullable(),
  status: z.string(),
  notes: z.string().nullable(),
  tags: z.array(z.string()).nullable(),
  receipt_url: z.string().nullable(),
  occurred_at: z.string().datetime(),
  // Set when this transaction was materialized from a recurring rule.
  // The UI shows a "Recurring" badge when present.
  recurring_transaction_id: z.string().uuid().nullable().optional(),
  // Set when this transaction was saved during a Fivo phone call. The
  // UI shows a "Call" badge linking to that call's transcript.
  voice_call_id: z.string().uuid().nullable().optional(),
  // Null = single-month budget impact. Non-null = spread across the
  // listed periods. The UI shows a "Distributed" badge when present and
  // gates analytics views through the per-month allocations.
  distribution: transactionDistributionResponse.nullable().optional(),
  created_at: z.string().datetime(),
  updated_at: z.string().datetime(),
});
export type TransactionResponse = z.infer<typeof transactionResponse>;

export const transactionGroup = z.object({
  date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
  label: z.string(),
  transactions: z.array(transactionResponse),
});
export type TransactionGroup = z.infer<typeof transactionGroup>;

export const transactionListResponse = z.object({
  groups: z.array(transactionGroup),
  pagination: paginatedResponse,
});
export type TransactionListResponse = z.infer<typeof transactionListResponse>;

export const transactionCreate = z.object({
  account_id: z.string().uuid(),
  merchant_name: z.string().min(1).max(200),
  category_id: z.string().uuid().nullable().optional(),
  amount: z.number().positive(),
  transaction_type: transactionType,
  payment_method: paymentMethod.default("card"),
  description: z.string().nullable().optional(),
  notes: z.string().nullable().optional(),
  tags: z.array(z.string()).nullable().optional(),
  occurred_at: z.string().datetime().nullable().optional(),
});
export type TransactionCreate = z.infer<typeof transactionCreate>;

// Mirrors backend's TransactionUpdate Pydantic model. Every field optional
// since this is a PATCH payload — callers send only what changed.
export const transactionUpdate = z.object({
  merchant_name: z.string().min(1).max(200).optional(),
  category_id: z.string().uuid().nullable().optional(),
  amount: z.number().positive().optional(),
  transaction_type: transactionType.optional(),
  payment_method: paymentMethod.optional(),
  description: z.string().nullable().optional(),
  status: transactionStatus.optional(),
  notes: z.string().nullable().optional(),
  tags: z.array(z.string()).nullable().optional(),
});
export type TransactionUpdate = z.infer<typeof transactionUpdate>;
