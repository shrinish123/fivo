"use client";

import Link from "next/link";

import { callHref } from "@/lib/calls";

/** "Call" chip on a transaction saved during a Fivo phone call. Links to
 * the call so the user can hear / read exactly what they said. */
export function CallBadge({
  callId,
  testId = "tx-call-badge",
  className = "",
}: {
  callId: string;
  testId?: string;
  className?: string;
}) {
  return (
    <Link
      href={callHref(callId)}
      // Rows are clickable (edit modal) — keep the badge's click its own.
      onClick={(e) => e.stopPropagation()}
      data-testid={testId}
      title="Logged on a Fivo phone call — open the call"
      className={`ui-chip normal-case tracking-normal transition-colors hover:border-outline hover:text-on-surface ${className}`}
    >
      <span className="material-symbols-outlined" aria-hidden>call</span>
      Call
    </Link>
  );
}
