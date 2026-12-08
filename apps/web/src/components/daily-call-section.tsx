"use client";

import { ApiError, startVoiceCall, updateMe, type CallLanguage } from "@fivo/api";
import Link from "next/link";
import { useEffect, useState } from "react";

import { useUser } from "@/components/user-provider";

const LANGUAGES: Array<{ value: CallLanguage; label: string }> = [
  { value: "en", label: "English" },
  { value: "hi", label: "Hindi / Hinglish" },
  { value: "mr", label: "Marathi · मराठी" },
  { value: "ta", label: "Tamil · தமிழ்" },
  { value: "bn", label: "Bengali · বাংলা" },
  { value: "te", label: "Telugu · తెలుగు" },
];

// Monday first, matching the API (weekday 0 = Monday; daily_call_days bit 0).
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const EVERY_DAY = 0b1111111;
const RETRY_MINUTES = [15, 30, 60] as const;
const WEEKDAYS_ONLY = 0b0011111;

/** "21:30:00" → "21:30" for <input type="time">. */
function toInputTime(value: string | null | undefined, fallback: string): string {
  return value ? value.slice(0, 5) : fallback;
}

/** "every day", "weekdays", or "Mon, Wed, Fri". */
function describeDays(mask: number): string {
  if (mask === EVERY_DAY) return "every day";
  if (mask === WEEKDAYS_ONLY) return "on weekdays";
  return `on ${WEEKDAYS.filter((_, i) => mask & (1 << i))
    .map((d) => d.slice(0, 3))
    .join(", ")}`;
}

/**
 * Settings for Fivo's calls. Every call feature is opt-in: the daily
 * check-in (time + which days), the weekly review (day + time), and what
 * calls mention (weekly goal progress, budget heads-up), what calls may
 * change (budgets), and the call stats on Calls. Past calls live on the
 * Calls page, not here.
 */
export function DailyCallSection() {
  const { user, setUser } = useUser();
  const [phone, setPhone] = useState("");
  const [language, setLanguage] = useState<CallLanguage>("en");
  const [daily, setDaily] = useState(false);
  const [time, setTime] = useState("21:00");
  const [days, setDays] = useState(EVERY_DAY);
  const [review, setReview] = useState(false);
  const [reviewDay, setReviewDay] = useState(6);
  const [reviewTime, setReviewTime] = useState("19:00");
  const [goalUpdates, setGoalUpdates] = useState(true);
  const [budgetAlerts, setBudgetAlerts] = useState(true);
  const [streaks, setStreaks] = useState(true);
  const [budgetEdits, setBudgetEdits] = useState(false);
  const [stats, setStats] = useState(false);
  const [retry, setRetry] = useState(false);
  const [retryMinutes, setRetryMinutes] = useState(30);
  const [saving, setSaving] = useState(false);
  const [calling, setCalling] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    setPhone(user.phone_number ?? "");
    setLanguage(user.call_language ?? "en");
    setDaily(user.daily_call_enabled ?? false);
    setTime(toInputTime(user.daily_call_time, "21:00"));
    setDays(user.daily_call_days ?? EVERY_DAY);
    setReview(user.weekly_review_enabled ?? false);
    setReviewDay(user.weekly_review_day ?? 6);
    setReviewTime(toInputTime(user.weekly_review_time, "19:00"));
    setGoalUpdates(user.call_goal_updates ?? true);
    setBudgetAlerts(user.call_budget_alerts ?? true);
    setStreaks(user.streaks_enabled ?? true);
    setBudgetEdits(user.call_budget_edits ?? false);
    setStats(user.call_stats_enabled ?? false);
    setRetry(user.call_retry_enabled ?? false);
    setRetryMinutes(user.call_retry_minutes ?? 30);
  }, [user]);

  const isDemo = !!user?.is_demo;
  const hasPhone = !!phone.trim();

  function toggleDay(i: number) {
    const next = days ^ (1 << i);
    if (next !== 0) setDays(next); // at least one day
  }

  async function onSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setStatus(null);
    setError(null);
    try {
      const updated = await updateMe(
        isDemo
          ? {
              call_goal_updates: goalUpdates,
              call_budget_alerts: budgetAlerts,
              streaks_enabled: streaks,
              call_budget_edits: budgetEdits,
              call_stats_enabled: stats,
            }
          : {
              phone_number: phone.trim() || null,
              call_language: language,
              daily_call_enabled: daily && hasPhone,
              daily_call_time: time,
              daily_call_days: days,
              weekly_review_enabled: review && hasPhone,
              weekly_review_day: reviewDay,
              weekly_review_time: reviewTime,
              call_goal_updates: goalUpdates,
              call_budget_alerts: budgetAlerts,
              streaks_enabled: streaks,
              call_budget_edits: budgetEdits,
              call_stats_enabled: stats,
              call_retry_enabled: retry && hasPhone,
              call_retry_minutes: retryMinutes as 15 | 30 | 60,
            },
      );
      setUser(updated);
      const plans = [
        updated.daily_call_enabled && `a check-in ${describeDays(days)} at ${time}`,
        updated.weekly_review_enabled && `a review every ${WEEKDAYS[reviewDay]} at ${reviewTime}`,
      ].filter(Boolean);
      setStatus(plans.length ? `Saved. Fivo will call you for ${plans.join(" and ")}.` : "Saved.");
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
        setStatus("Calling you now. Pick up!");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't place the call");
    } finally {
      setCalling(false);
    }
  }

  return (
    <section data-testid="settings-daily-call" className="ui-panel">
      <div className="ui-panel-header">
        <div className="min-w-0">
          <h2 className="ui-panel-title">Fivo calls</h2>
          <p className="ui-meta mt-0.5">
            Everything here is opt-in. Fivo only calls when you turn a call on, and nothing is saved
            until you say yes on the call.
          </p>
        </div>
      </div>

      <form onSubmit={onSave}>
        {isDemo ? (
          <div
            data-testid="daily-call-demo"
            className="flex flex-wrap items-center justify-between gap-3 px-4 py-4"
          >
            <p className="ui-meta max-w-md">
              Phone calls are off in the demo. Real users choose when Fivo rings them; you can have
              the same conversations in your browser.
            </p>
            <Link href="/talk" className="ui-btn ui-btn-primary">
              <span className="material-symbols-outlined" aria-hidden>call</span>
              Talk to Fivo
            </Link>
          </div>
        ) : (
          <>
            <Group title="Phone and language">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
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
              </div>
              <p className="ui-meta mt-2">
                Calls start in this language. Speak another one mid-call and Fivo switches.
              </p>
              {!hasPhone && (
                <p className="ui-meta mt-1">Add your number to turn on the calls below.</p>
              )}
            </Group>

            <Group
              title="Daily check-in"
              description="A one-minute call to log the day's spending."
              toggle={
                <Toggle
                  checked={daily}
                  onChange={setDaily}
                  disabled={saving || !hasPhone}
                  testId="daily-call-enabled"
                  label="Daily check-in"
                />
              }
            >
              <div className={`flex flex-col gap-3 ${daily ? "" : "opacity-50"}`}>
                <Field label={`Time (${user?.timezone ?? "UTC"})`}>
                  <input
                    type="time"
                    value={time}
                    onChange={(e) => setTime(e.target.value)}
                    disabled={saving || !daily}
                    data-testid="daily-call-time"
                    className="ui-input ui-num !w-40"
                  />
                </Field>
                <div>
                  <span className="ui-label mb-1.5 block">Days</span>
                  <div className="flex flex-wrap gap-1.5" role="group" aria-label="Call days">
                    {WEEKDAYS.map((day, i) => {
                      const on = !!(days & (1 << i));
                      return (
                        <button
                          key={day}
                          type="button"
                          aria-pressed={on}
                          aria-label={day}
                          disabled={saving || !daily}
                          onClick={() => toggleDay(i)}
                          data-testid={`daily-call-day-${i}`}
                          className={`h-8 w-11 rounded-md border text-[13px] font-medium transition-colors ${
                            on
                              ? "border-on-surface bg-surface-container-high text-on-surface"
                              : "border-outline-variant text-on-surface-variant"
                          }`}
                        >
                          {day.slice(0, 3)}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
            </Group>

            <Group
              title="Weekly review"
              description="A look back at your week, one question, and a goal for the next seven days."
              toggle={
                <Toggle
                  checked={review}
                  onChange={setReview}
                  disabled={saving || !hasPhone}
                  testId="weekly-review-enabled"
                  label="Weekly review"
                />
              }
            >
              <div className={`flex flex-wrap gap-4 ${review ? "" : "opacity-50"}`}>
                <Field label="Day">
                  <select
                    value={reviewDay}
                    onChange={(e) => setReviewDay(Number(e.target.value))}
                    disabled={saving || !review}
                    data-testid="weekly-review-day"
                    className="ui-input !w-40"
                  >
                    {WEEKDAYS.map((day, i) => (
                      <option key={day} value={i}>
                        {day}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Time">
                  <input
                    type="time"
                    value={reviewTime}
                    onChange={(e) => setReviewTime(e.target.value)}
                    disabled={saving || !review}
                    data-testid="weekly-review-time"
                    className="ui-input ui-num !w-40"
                  />
                </Field>
              </div>
            </Group>

            <Group
              title="Missed calls"
              description="If you don't pick up a daily check-in or review, Fivo rings once more (never after 11 pm), and the next call offers to catch up on a day with nothing logged."
              toggle={
                <Toggle
                  checked={retry}
                  onChange={setRetry}
                  disabled={saving || !hasPhone}
                  testId="call-retry-enabled"
                  label="Ring again if I miss a call"
                />
              }
            >
              <div className={retry ? "" : "opacity-50"}>
                <Field label="Ring again after">
                  <select
                    value={retryMinutes}
                    onChange={(e) => setRetryMinutes(Number(e.target.value))}
                    disabled={saving || !retry}
                    data-testid="call-retry-minutes"
                    className="ui-input !w-40"
                  >
                    {RETRY_MINUTES.map((m) => (
                      <option key={m} value={m}>
                        {m === 60 ? "1 hour" : `${m} minutes`}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
            </Group>
          </>
        )}

        <Group
          title="Streak"
          description="Count the days in a row you log something. It shows on Home, and Fivo mentions it as a call wraps up. Days you've chosen no call don't break it."
          toggle={
            <Toggle
              checked={streaks}
              onChange={setStreaks}
              disabled={saving}
              testId="streaks-enabled"
              label="Streak"
            />
          }
        />

        <Group title="On calls, Fivo mentions">
          <div className="flex flex-col gap-3">
            <Check
              checked={goalUpdates}
              onChange={setGoalUpdates}
              disabled={saving}
              testId="call-goal-updates"
              title="My weekly goal"
              body="After saving, one line on how the goal from your weekly review is going."
            />
            <Check
              checked={budgetAlerts}
              onChange={setBudgetAlerts}
              disabled={saving}
              testId="call-budget-alerts"
              title="Budget heads-up"
              body="A short warning when a budget is close to or over its limit."
            />
          </div>
        </Group>

        <Group title="On calls, Fivo can">
          <Check
            checked={budgetEdits}
            onChange={setBudgetEdits}
            disabled={saving}
            testId="call-budget-edits"
            title="Change my budgets"
            body="Say “make my food budget ₹3,000” and Fivo reads it back, then saves it after your yes."
          />
        </Group>

        <Group
          title="Call stats"
          description="On the Calls page: how many calls you picked up, how long they ran, what got saved per call, and days logged — the last 30 days."
          toggle={
            <Toggle
              checked={stats}
              onChange={setStats}
              disabled={saving}
              testId="call-stats-enabled"
              label="Call stats"
            />
          }
        />

        <div className="flex flex-wrap items-center justify-end gap-3 border-t border-outline-variant px-4 py-3">
          {status && (
            <span data-testid="daily-call-status" className="mr-auto text-[13px] text-primary">
              {status}
            </span>
          )}
          {error && (
            <span data-testid="daily-call-error" className="mr-auto text-[13px] text-error">
              {error}
            </span>
          )}
          <div className="flex flex-wrap gap-2">
            {!isDemo && (
              <button
                type="button"
                onClick={onCallNow}
                disabled={calling || saving || !user?.phone_number}
                title={user?.phone_number ? undefined : "Save a phone number first"}
                data-testid="daily-call-now"
                className="ui-btn ui-btn-secondary"
              >
                {calling ? "Calling…" : "Call me now"}
              </button>
            )}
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
    </section>
  );
}

function Group({
  title,
  description,
  toggle,
  children,
}: {
  title: string;
  description?: string;
  toggle?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="border-t border-outline-variant px-4 py-4 first:border-t-0">
      <div className={`flex items-start justify-between gap-3 ${children ? "mb-3" : ""}`}>
        <div className="min-w-0">
          <h3 className="text-[14px] font-medium text-on-surface">{title}</h3>
          {description && <p className="ui-meta mt-0.5">{description}</p>}
        </div>
        {toggle}
      </div>
      {children}
    </div>
  );
}

function Toggle({
  checked,
  onChange,
  disabled,
  testId,
  label,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  disabled?: boolean;
  testId: string;
  label: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      data-testid={testId}
      className={`relative inline-flex h-6 w-10 shrink-0 items-center rounded-full p-0.5 transition-colors disabled:opacity-40 ${
        checked ? "bg-primary" : "bg-surface-container-highest"
      }`}
    >
      {/* In the track's flow (not absolute): 2px inset, slides the 16px
          left over in a 40px track. */}
      <span
        aria-hidden
        className={`block size-5 rounded-full bg-white shadow transition-transform ${
          checked ? "translate-x-4" : "translate-x-0"
        }`}
      />
    </button>
  );
}

function Check({
  checked,
  onChange,
  disabled,
  testId,
  title,
  body,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  disabled?: boolean;
  testId: string;
  title: string;
  body: string;
}) {
  return (
    <label className="flex cursor-pointer select-none items-start gap-2.5">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        disabled={disabled}
        data-testid={testId}
        className="mt-0.5 h-4 w-4 accent-[var(--color-primary)]"
      />
      <span>
        <span className="block text-[14px] text-on-surface">{title}</span>
        <span className="ui-meta block">{body}</span>
      </span>
    </label>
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
