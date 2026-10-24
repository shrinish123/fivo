import { z } from "zod";

// Loans, EMIs and credit cards. The next installment is (next_due_date,
// amount_due); for a card amount_due is the statement amount and min_due
// its minimum. Paying moves next_due_date on one frequency.
export const loanKind = z.enum(["loan", "credit_card"]);
export type LoanKind = z.infer<typeof loanKind>;

export const loanFrequency = z.enum(["weekly", "fortnightly", "monthly"]);
export type LoanFrequency = z.infer<typeof loanFrequency>;

// due_soon = within 3 days.
export const loanStatus = z.enum(["overdue", "due_today", "due_soon", "upcoming", "closed"]);
export type LoanStatus = z.infer<typeof loanStatus>;

export const loanPaymentResponse = z.object({
  id: z.string(),
  loan_id: z.string(),
  due_date: z.string(),
  amount: z.coerce.number(),
  paid_on: z.string(),
  source: z.enum(["app", "call"]),
  transaction_id: z.string().nullable(),
});
export type LoanPaymentResponse = z.infer<typeof loanPaymentResponse>;

// What the borrower said on a call about the installment now due.
export const loanPromiseResponse = z.object({
  intent: z.enum(["will_pay", "partial", "cannot"]),
  amount: z.coerce.number().nullable(),
  pay_by: z.string().nullable(),
  reason: z.string().nullable(),
  created_at: z.string(),
});
export type LoanPromiseResponse = z.infer<typeof loanPromiseResponse>;

export const loanResponse = z.object({
  id: z.string(),
  kind: loanKind,
  name: z.string(),
  lender_name: z.string().nullable(),
  amount_due: z.coerce.number(),
  min_due: z.coerce.number().nullable(),
  frequency: loanFrequency,
  next_due_date: z.string(),
  outstanding: z.coerce.number().nullable(),
  installments_left: z.number().int().nullable(),
  remind: z.boolean(),
  is_active: z.boolean(),
  status: loanStatus,
  // Negative when overdue.
  days_until_due: z.number().int(),
  last_payment: loanPaymentResponse.nullable().optional(),
  promise: loanPromiseResponse.nullable().optional(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type LoanResponse = z.infer<typeof loanResponse>;

export const loanCreate = z.object({
  kind: loanKind.optional(),
  name: z.string().min(1).max(100),
  lender_name: z.string().max(100).nullable().optional(),
  amount_due: z.number().positive(),
  min_due: z.number().positive().nullable().optional(),
  frequency: loanFrequency.optional(),
  next_due_date: z.string(),
  outstanding: z.number().nonnegative().nullable().optional(),
  installments_left: z.number().int().min(1).nullable().optional(),
  remind: z.boolean().optional(),
});
export type LoanCreate = z.infer<typeof loanCreate>;

export const loanUpdate = loanCreate.omit({ kind: true }).partial().extend({
  is_active: z.boolean().optional(),
});
export type LoanUpdate = z.infer<typeof loanUpdate>;
