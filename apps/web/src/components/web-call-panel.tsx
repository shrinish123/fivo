"use client";

import { getVoiceCall, type CallKind, type VoiceCallDetailResponse } from "@fivo/api";
import Link from "next/link";
import { useEffect, useState } from "react";

import { useUser } from "@/components/user-provider";
import { WeeklyGoalCard } from "@/components/weekly-goal-card";
import { useWebCall } from "@/hooks/use-web-call";
import { callHref } from "@/lib/calls";
import { formatCurrency } from "@/lib/format";

// How often the saved list refreshes during a call, and how long it keeps
// refreshing after hang-up (the last confirm can land just before the end).
const POLL_MS = 4000;
const POLL_AFTER_END_MS = 15000;

const LANGUAGE_LABEL: Record<string, string> = { en: "English", hi: "Hindi" };

/**
 * Talk to the Fivo voice agent from the browser: one big call button,
 * mute / hang up while live, and the expenses saved so far on this call.
 */
const KINDS: Array<{ value: CallKind; label: string; hint: string }> = [
  {
    value: "daily",
    label: "Daily check-in",
    hint: "Say what you spent, like “auto 80, chai 20”. Fivo reads it back before saving.",
  },
  {
    value: "review",
    label: "Weekly review",
    hint: "Fivo looks back at your last seven days with you and helps you set a goal for the next seven.",
  },
  {
    value: "reminder",
    label: "EMI reminder",
    hint: "The short call Fivo makes the day before a loan EMI or card bill is due: paid, will pay, or can't this time.",
  },
];

export function WebCallPanel({ initialKind = "daily" }: { initialKind?: CallKind }) {
  const { user } = useUser();
  const [kind, setKind] = useState<CallKind>(initialKind);
  const currency = user?.preferred_currency ?? "INR";
  const { state, callId, connected, error, muted, level, start, stop, setMuted } =
    useWebCall();
  const saved = useSavedOnCall(callId, state === "active", state === "ended");

  const live = state === "active";
  const busy = state === "connecting" || state === "ringing";
  const speaking = live && level > 0.04;

  const status = busy
    ? "Connecting…"
    : live
      ? muted
        ? "You're muted"
        : speaking
          ? "Fivo is speaking"
          : "Listening"
      : state === "ended" && connected
        ? "Call ended"
        : "Tap to talk";

  return (
    <div className="flex w-full flex-col items-center">
      {!(live || busy) && (
        <div
          role="radiogroup"
          aria-label="Kind of call"
          className="mb-8 flex max-w-full flex-wrap justify-center rounded-md border border-outline-variant bg-surface-container-low p-0.5"
        >
          {KINDS.map((k) => (
            <button
              key={k.value}
              type="button"
              role="radio"
              aria-checked={kind === k.value}
              data-testid={`call-kind-${k.value}`}
              onClick={() => setKind(k.value)}
              className={`rounded px-3 py-1.5 text-[13px] font-medium transition-colors ${
                kind === k.value
                  ? "bg-surface-container-high text-on-surface shadow-[inset_0_0_0_1px_var(--color-outline)]"
                  : "text-on-surface-variant hover:text-on-surface"
              }`}
            >
              {k.label}
            </button>
          ))}
        </div>
      )}
      {!(live || busy) && (
        <p className="ui-meta -mt-5 mb-8 max-w-xs text-center">
          {KINDS.find((k) => k.value === kind)?.hint}
        </p>
      )}
      <button
        type="button"
        onClick={live || busy ? stop : () => start(kind)}
        aria-label={live || busy ? "End call" : "Start call"}
        data-testid="web-call-button"
        className={`relative grid size-40 place-items-center rounded-full transition-colors duration-200 ${
          live ? "bg-primary text-on-primary" : "bg-on-surface text-surface"
        } ${busy ? "animate-pulse" : ""}`}
      >
        {/* Ring that swells with the agent's voice. */}
        <span
          aria-hidden
          className={`absolute inset-0 rounded-full border-2 border-primary transition-[transform,opacity] duration-100 ${
            live ? "opacity-60" : "opacity-0"
          }`}
          style={{ transform: `scale(${1.06 + level * 0.5})` }}
        />
        <span className="material-symbols-outlined text-[44px]" aria-hidden>
          {live ? "graphic_eq" : busy ? "more_horiz" : "call"}
        </span>
      </button>

      <p className="mt-6 text-[17px] font-semibold tracking-[-0.01em] text-on-surface" aria-live="polite">
        {status}
      </p>
      <p className="ui-meta mt-1 max-w-xs text-center">
        {live || busy
          ? KINDS.find((k) => k.value === kind)?.hint
          : `Fivo answers in ${LANGUAGE_LABEL[user?.call_language ?? "en"] ?? "English"}. No phone number needed.`}
      </p>

      {live && (
        <div className="mt-6 flex gap-2">
          <button
            type="button"
            onClick={() => setMuted(!muted)}
            className="ui-btn ui-btn-secondary"
            aria-pressed={muted}
          >
            <span className="material-symbols-outlined" aria-hidden>{muted ? "mic_off" : "mic"}</span>
            {muted ? "Unmute" : "Mute"}
          </button>
          <button type="button" onClick={stop} className="ui-btn ui-btn-danger">
            <span className="material-symbols-outlined" aria-hidden>call_end</span>
            End call
          </button>
        </div>
      )}

      {error && (
        <p
          role="alert"
          className="mt-6 max-w-sm rounded-md border border-error/40 px-3 py-2 text-center text-[13px] text-error"
        >
          {error}
        </p>
      )}

      {callId &&
      connected &&
      (saved?.transactions.length || (state === "ended" && kind === "daily")) ? (
        <section className="ui-panel mt-8 w-full max-w-md overflow-hidden" data-testid="web-call-saved">
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">Saved on this call</h2>
            {state === "ended" && (
              <Link href={callHref(callId)} className="ui-btn ui-btn-ghost ui-btn-sm">
                View call
              </Link>
            )}
          </div>
          {!saved?.transactions.length ? (
            <p className="ui-meta px-4 py-4">Nothing saved on this call.</p>
          ) : (
            <ul className="ui-list">
              {saved.transactions.map((t) => (
                <li key={t.id} className="ui-row py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[14px] font-medium text-on-surface">
                      {t.merchant_name}
                    </p>
                    {t.category && <p className="ui-meta mt-0.5">{t.category}</p>}
                  </div>
                  <span
                    className={`ui-num text-[14px] font-medium ${t.transaction_type === "income" ? "text-primary" : "text-on-surface"}`}
                  >
                    {t.transaction_type === "income" ? "+" : "−"}
                    {formatCurrency(t.amount, currency)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}

      {kind === "review" && state === "ended" && connected && (
        <div className="mt-6 w-full max-w-md">
          <WeeklyGoalCard refreshKey={callId ? callId.length : 0} showEmpty={false} />
        </div>
      )}
    </div>
  );
}

/** The call's detail, refreshed while it's live and briefly after it ends. */
function useSavedOnCall(
  callId: string | null,
  live: boolean,
  ended: boolean,
): VoiceCallDetailResponse | null {
  // Kept with its id so a new call never shows the previous call's list.
  const [detail, setDetail] = useState<VoiceCallDetailResponse | null>(null);

  useEffect(() => {
    if (!callId || (!live && !ended)) return;
    let alive = true;
    const load = () =>
      getVoiceCall(callId)
        .then((d) => alive && setDetail(d))
        .catch(() => {});
    void load();
    const timer = setInterval(load, POLL_MS);
    const stopAfter = ended ? setTimeout(() => clearInterval(timer), POLL_AFTER_END_MS) : null;
    return () => {
      alive = false;
      clearInterval(timer);
      if (stopAfter) clearTimeout(stopAfter);
    };
  }, [callId, live, ended]);

  return detail?.id === callId ? detail : null;
}
