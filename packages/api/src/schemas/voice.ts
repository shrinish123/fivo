import { z } from "zod";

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
