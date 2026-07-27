import { z } from "zod";

import { recurrenceFrequency, recurringResponse } from "./recurring";
import { transactionResponse } from "./transaction";

export const voiceTranscriptionResponse = z.object({
  id: z.string().uuid(),
  transcript: z.string(),
  language: z.string().nullable().optional(),
  duration_seconds: z.number().int().nullable().optional(),
  audio_url: z.string().nullable().optional(),
  status: z.string(),
  created_at: z.string().datetime(),
});
export type VoiceTranscriptionResponse = z.infer<
  typeof voiceTranscriptionResponse
>;

export const voiceRecordListResponse = z.object({
  records: z.array(voiceTranscriptionResponse),
});
export type VoiceRecordListResponse = z.infer<typeof voiceRecordListResponse>;

// ---- Voice command parse + commit ---------------------------------------
//
// The voice transaction flow is parse-then-commit. /voice/command/parse
// runs the intent extractor (text / audio / file) and returns a Draft —
// NOTHING is written to the DB. The modal mutates the Draft locally;
// /voice/commit then writes the transaction (and optional recurring
// rule) atomically.
//
// Splitting this lets the modal show, edit, and discard a draft without
// us ever creating orphan rows. The previous write-on-parse architecture
// caused duplicates whenever the modal grew new write surfaces (e.g. a
// "Recurring" toggle that posted a SECOND rule after voice had already
// written a one-off).

const dateOnly = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);

export const voiceCommandRecurrence = z.object({
  frequency: recurrenceFrequency,
  interval: z.number().int().min(1).max(365).default(1),
  // Required at commit. Same FE default as the form picker: today. The
  // modal can shift it forward (e.g. "skip today's, fire next cycle"
  // for the promote-a-one-off case) before sending.
  start_date: dateOnly,
});
export type VoiceCommandRecurrence = z.infer<typeof voiceCommandRecurrence>;

export const voiceCommandDraft = z.object({
  account_id: z.string().uuid(),
  category_id: z.string().uuid().nullable().optional(),
  merchant_name: z.string().min(1).max(200),
  // Pydantic v2 serializes Decimal as a JSON string ("396.00"), so we
  // coerce. Matches `moneyOut` in the account / transaction schemas.
  amount: z.coerce.number().positive(),
  transaction_type: z.enum(["expense", "income"]),
  payment_method: z
    .enum(["upi", "card", "bank_transfer", "cash", "wallet"])
    .default("card"),
  description: z.string().nullable().optional(),
  occurred_at: z.string().datetime(),
  recurrence: voiceCommandRecurrence.nullable().optional(),
});
export type VoiceCommandDraft = z.infer<typeof voiceCommandDraft>;

export const voiceParseResponse = z.object({
  intent: z.string(),
  // P7 hybrid voice routing — present when intent='agent_handoff'.
  confidence: z.number().nullable().optional(),
  agent_session_id: z.string().uuid().nullable().optional(),
  draft: voiceCommandDraft.nullable().optional(),
  transcript: z.string(),
  currency: z.string(),
  error: z.string().nullable().optional(),
});
export type VoiceParseResponse = z.infer<typeof voiceParseResponse>;

export const voiceCommitRequest = z.object({
  draft: voiceCommandDraft,
});
export type VoiceCommitRequest = z.infer<typeof voiceCommitRequest>;

export const voiceCommitResponse = z.object({
  transaction: transactionResponse,
  recurring: recurringResponse.nullable().optional(),
});
export type VoiceCommitResponse = z.infer<typeof voiceCommitResponse>;
