"use client";

import {
  ApiError,
  listVoiceCalls,
  startVoiceCall,
  updateMe,
  type CallLanguage,
  type VoiceCallResponse,
} from "@fivo/api";
import Link from "next/link";
import { useEffect, useState } from "react";

import { useUser } from "@/components/user-provider";
import { callHref, callStatusLabel, formatDuration } from "@/lib/calls";

const LANGUAGES: Array<{ value: CallLanguage; label: string }> = [
  { value: "en", label: "English" },
  { value: "hi", label: "Hindi / Hinglish" },
];

/** "21:30:00" → "21:30" for <input type="time">. */
function toInputTime(value: string | null | undefined): string {
  return value ? value.slice(0, 5) : "21:00";
}

/**
 * Settings card for the Bolna daily check-in call: phone, language,
 * time, on/off, a "Call me now" test button and recent call history.
 */
export function DailyCallSection() {
  const { user, setUser } = useUser();
  const [phone, setPhone] = useState("");
  const [language, setLanguage] = useState<CallLanguage>("en");
  const [time, setTime] = useState("21:00");
  const [enabled, setEnabled] = useState(false);
  const [saving, setSaving] = useState(false);
  const [calling, setCalling] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [calls, setCalls] = useState<VoiceCallResponse[] | null>(null);

  useEffect(() => {
    if (!user) return;
    setPhone(user.phone_number ?? "");
    setLanguage(user.call_language ?? "en");
    setTime(toInputTime(user.daily_call_time));
    setEnabled(user.daily_call_enabled ?? false);
  }, [user]);

  async function refreshCalls() {
    try {
      setCalls(await listVoiceCalls());
    } catch {
      setCalls([]);
    }
  }

  useEffect(() => {
    void refreshCalls();
  }, []);

  async function onSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setStatus(null);
    setError(null);
    try {
      const updated = await updateMe({
        phone_number: phone.trim() || null,
        call_language: language,
        daily_call_time: time,
        daily_call_enabled: enabled && !!phone.trim(),
      });
      setUser(updated);
      setStatus(
        updated.daily_call_enabled
          ? `Fivo will call you every day at ${time}.`
          : "Saved.",
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save call settings");
    } finally {
      setSaving(false);
    }
  }

  async function onCallNow() {
    setCalling(true);
    setStatus(null);
    setError(null);
    try {
      const call = await startVoiceCall();
      if (call.status === "error") {
        setError(call.error ?? "Couldn't place the call");
      } else {
        setStatus("Calling you now — pick up!");
      }
      await refreshCalls();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't place the call");
    } finally {
      setCalling(false);
    }
  }

  const savedPhone = user?.phone_number;

  return (
    <section data-testid="settings-daily-call" className="ui-panel">
      <div className="ui-panel-header">
        <div className="min-w-0">
          <h2 className="ui-panel-title">Daily check-in call</h2>
          <p className="ui-meta mt-0.5">
            Fivo calls you once a day to log what you spent. Say &ldquo;that&apos;s
            all&rdquo; to end it anytime — nothing is saved until you say yes.
          </p>
        </div>
        {calls && calls.length > 0 && (
          <Link href="/app/calls/" className="ui-btn ui-btn-ghost ui-btn-sm shrink-0">
            All calls
          </Link>
        )}
      </div>

      {user?.is_demo ? (
        <div data-testid="daily-call-demo" className="flex flex-wrap items-center justify-between gap-3 px-4 py-4">
          <p className="ui-meta max-w-md">
            Phone calls are off in the demo. Real users get this call on their phone every
            evening; you can have the same conversation in your browser.
          </p>
          <Link href="/talk" className="ui-btn ui-btn-primary">
            <span className="material-symbols-outlined">call</span>
            Talk to Fivo
          </Link>
        </div>
      ) : (
        <form onSubmit={onSave}>
          <div className="flex flex-col gap-4 px-4 py-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <Field label="Phone number">
                <input
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+919876543210"
                  disabled={saving}
                  data-testid="daily-call-phone"
                  className="ui-input ui-num"
                />
              </Field>
              <Field label="Language">
                <select
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as CallLanguage)}
                  disabled={saving}
                  data-testid="daily-call-language"
                  className="ui-input"
                >
                  {LANGUAGES.map((l) => (
                    <option key={l.value} value={l.value}>
                      {l.label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={`Call time (${user?.timezone ?? "UTC"})`}>
                <input
                  type="time"
                  value={time}
                  onChange={(e) => setTime(e.target.value)}
                  disabled={saving}
                  data-testid="daily-call-time"
                  className="ui-input ui-num"
                />
              </Field>
            </div>

            <label className="flex w-fit cursor-pointer select-none items-center gap-2 text-[14px] text-on-surface">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
                disabled={saving || !phone.trim()}
                data-testid="daily-call-enabled"
                className="h-4 w-4 accent-[var(--color-primary)]"
              />
              Call me every day
            </label>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-outline-variant px-4 py-3">
            {status && (
              <span data-testid="daily-call-status" className="text-[13px] text-primary">
                {status}
              </span>
            )}
            {error && (
              <span data-testid="daily-call-error" className="text-[13px] text-error">
                {error}
              </span>
            )}
            <div className="flex gap-2">
              <button
                type="button"
                onClick={onCallNow}
                disabled={calling || saving || !savedPhone}
                title={savedPhone ? undefined : "Save a phone number first"}
                data-testid="daily-call-now"
                className="ui-btn ui-btn-secondary"
              >
                {calling ? "Calling…" : "Call me now"}
              </button>
              <Link href="/talk" data-testid="daily-call-web" className="ui-btn ui-btn-secondary">
                Talk in browser
              </Link>
              <button
                type="submit"
                disabled={saving}
                data-testid="daily-call-save"
                className="ui-btn ui-btn-primary"
              >
                {saving ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </form>
      )}

      {calls && calls.length > 0 && (
        <div className="border-t border-outline-variant">
          <p className="ui-label px-4 pb-1 pt-3">Recent calls</p>
          <ul className="ui-list">
            {calls.slice(0, 5).map((c) => (
              <li key={c.id}>
                <Link
                  href={callHref(c.id)}
                  data-testid="daily-call-row"
                  className="ui-row ui-row-hover"
                >
                  <span className="flex min-w-0 flex-1 items-center gap-2">
                    <span className="ui-num truncate text-[14px] text-on-surface">
                      {new Date(c.created_at).toLocaleString(undefined, {
                        day: "numeric",
                        month: "short",
                        hour: "numeric",
                        minute: "2-digit",
                      })}
                    </span>
                    <span className="ui-chip">
                      {c.trigger === "scheduled" ? "daily" : c.trigger}
                    </span>
                  </span>
                  <span className="ui-meta ui-num shrink-0">
                    {callStatusLabel(c.status)}
                    {c.duration_seconds ? ` · ${formatDuration(c.duration_seconds)}` : ""}
                    {c.expense_count > 0 ? ` · ${c.expense_count} saved` : ""}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block min-w-0">
      <span className="ui-label mb-1.5 block">{label}</span>
      {children}
    </label>
  );
}
