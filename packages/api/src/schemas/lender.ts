import { z } from "zod";

// The lender's early-warning board. Aggregates only — weekly totals,
// check-in days, dues and promises — never a borrower's transactions.
export const lenderFlag = z.object({
  code: z.string(),
  label: z.string(),
  severity: z.enum(["high", "medium", "info"]),
});
export type LenderFlag = z.infer<typeof lenderFlag>;

export const lenderDue = z.object({
  name: z.string(),
  kind: z.string(),
  amount_due: z.number(),
  frequency: z.string(),
  next_due_date: z.string(),
  status: z.string(),
  days_until_due: z.number().int(),
  promise: z
    .object({
      intent: z.enum(["will_pay", "partial", "cannot"]),
      amount: z.number().nullable(),
      pay_by: z.string().nullable(),
      reason: z.string().nullable(),
    })
    .nullable(),
});
export type LenderDue = z.infer<typeof lenderDue>;

export const borrowerRow = z.object({
  user_id: z.string(),
  name: z.string(),
  income_week: z.number(),
  spend_week: z.number(),
  checkins: z.number().int(),
  checkins_expected: z.number().int(),
  last_checkin: z.string().nullable(),
  emi_month: z.number(),
  emi_ratio: z.number().nullable(),
  dues: z.array(lenderDue),
  flags: z.array(lenderFlag),
  risk: z.number().int(),
});
export type BorrowerRow = z.infer<typeof borrowerRow>;

export const portfolioResponse = z.object({
  lender: z.object({ name: z.string(), branch: z.string().nullable(), is_demo: z.boolean() }),
  kpis: z.object({
    enrolled: z.number().int(),
    invited: z.number().int(),
    checkin_rate: z.number().nullable(),
    flagged: z.number().int(),
    avg_emi_ratio: z.number().nullable(),
    due_this_week: z.number(),
  }),
  borrowers: z.array(borrowerRow),
});
export type PortfolioResponse = z.infer<typeof portfolioResponse>;

export const borrowerDetailResponse = borrowerRow.extend({
  consented_at: z.string().nullable(),
  weeks: z.array(
    z.object({ start: z.string(), end: z.string(), income: z.number(), spend: z.number() }),
  ),
  checkin_days: z.array(z.object({ date: z.string(), status: z.string() })),
  payments: z.array(
    z.object({
      loan: z.string(),
      amount: z.number(),
      due_date: z.string(),
      paid_on: z.string(),
      late_days: z.number().int(),
    }),
  ),
});
export type BorrowerDetailResponse = z.infer<typeof borrowerDetailResponse>;

// Borrower side: lenders that asked to see (or see) my weekly totals.
export const lenderLink = z.object({
  id: z.string(),
  lender: z.string(),
  branch: z.string().nullable(),
  status: z.enum(["invited", "active", "revoked"]),
  consented_at: z.string().nullable(),
});
export type LenderLink = z.infer<typeof lenderLink>;
