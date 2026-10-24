// Display helpers for Fivo's voice calls, shared by the Calls screens and
// the daily-call panel in Settings. Mirrors apps/web/src/lib/calls.ts.

const CALL_STATUS_LABEL: Record<string, string> = {
  pending: "Starting",
  dialing: "Ringing",
  initiated: "Ringing",
  queued: "Ringing",
  ringing: "Ringing",
  "in-progress": "On call",
  "call-disconnected": "Wrapping up",
  completed: "Completed",
  "no-answer": "No answer",
  busy: "Busy",
  failed: "Failed",
  canceled: "Cancelled",
  error: "Failed",
};

const CALL_TRIGGER_LABEL: Record<string, string> = {
  scheduled: "Daily call",
  retry: "Missed call, rung again",
  manual: "Call me now",
  inbound: "You called",
  web: "Web call",
};

export const CALL_LANGUAGE_LABEL: Record<string, string> = {
  en: "English",
  hi: "Hindi",
};

export function callStatusLabel(status: string): string {
  return CALL_STATUS_LABEL[status] ?? status;
}

/** "Weekly review" / "EMI reminder" by kind, else how the call started. */
export function callLabel(call: { trigger: string; kind?: string }): string {
  if (call.kind === "review") return "Weekly review";
  if (call.kind === "reminder") return "EMI reminder";
  return callTriggerLabel(call.trigger);
}

export function callTriggerLabel(trigger: string): string {
  return CALL_TRIGGER_LABEL[trigger] ?? trigger;
}

export function isCallFailed(status: string): boolean {
  return status === "error" || status === "failed";
}

export function formatDuration(seconds: number | null): string {
  if (seconds == null) return "";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m ? `${m}m ${s}s` : `${s}s`;
}

/** "Thu, 23 Oct, 9:04 pm" */
export function callWhen(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function callHref(callId: string): string {
  return `/calls/${callId}`;
}

export function formatCallAmount(amount: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency,
      maximumFractionDigits: 0,
    }).format(amount);
  } catch {
    return `${currency} ${Math.round(amount)}`;
  }
}
