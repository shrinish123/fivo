import { z } from "zod";

export const accountType = z.enum([
  "bank",
  "credit_card",
  "debit_card",
  "savings",
  "wallet",
  "investment",
]);
export type AccountType = z.infer<typeof accountType>;

// Pydantic Decimal serializes as string; coerce on read for ergonomic JS use.
const moneyOut = z.coerce.number();

export const accountResponse = z.object({
  id: z.string().uuid(),
  user_id: z.string().uuid(),
  name: z.string(),
  account_type: z.string(),
  bank_name: z.string().nullable(),
  mask_last4: z.string().nullable(),
  currency: z.string(),
  balance: moneyOut,
  is_primary: z.boolean(),
  is_active: z.boolean(),
  created_at: z.string().datetime(),
  updated_at: z.string().datetime(),
});
export type AccountResponse = z.infer<typeof accountResponse>;

export const accountSummaryResponse = z.object({
  total_balance: moneyOut,
  total_accounts: z.number().int(),
  currency: z.string(),
  accounts: z.array(accountResponse),
  change_percentage: moneyOut.nullable().optional(),
});
export type AccountSummaryResponse = z.infer<typeof accountSummaryResponse>;

export const accountCreate = z.object({
  name: z.string().min(1).max(100),
  account_type: accountType,
  bank_name: z.string().max(100).nullable().optional(),
  mask_last4: z.string().max(4).nullable().optional(),
  currency: z.string().max(3).default("USD"),
  balance: z.number().default(0),
  is_primary: z.boolean().default(false),
});
export type AccountCreate = z.infer<typeof accountCreate>;
