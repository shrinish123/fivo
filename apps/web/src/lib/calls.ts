// Display helpers shared by the Settings call card and the Calls page.

export const CALL_STATUS_LABEL: Record<string, string> = {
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

export function callTriggerLabel(trigger: string): string {
  return CALL_TRIGGER_LABEL[trigger] ?? trigger;
}

/** "Weekly review" for a review call, else how the call was started. */
export function callLabel(call: { trigger: string; kind?: string }): string {
  if (call.kind === "review") return "Weekly review";
  if (call.kind === "reminder") return "EMI reminder";
  return callTriggerLabel(call.trigger);
}

export function callStatusLabel(status: string): string {
  return CALL_STATUS_LABEL[status] ?? status;
}

export function formatDuration(seconds: number | null): string {
  if (seconds == null) return "";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m ? `${m}m ${s}s` : `${s}s`;
}

export function callHref(callId: string): string {
  // Query param, not a dynamic segment: the web app is a static export.
  return `/app/calls/?id=${callId}`;
}
