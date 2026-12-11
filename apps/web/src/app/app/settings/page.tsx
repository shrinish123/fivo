"use client";

import { ApiError, listAccounts, updateMe, type AccountResponse } from "@fivo/api";
import { useEffect, useState } from "react";

import { DailyCallSection } from "@/components/daily-call-section";
import { PageHeader } from "@/components/page-header";
import { useTheme, type Theme } from "@/components/theme-provider";
import { useUser } from "@/components/user-provider";
import { LOOKS } from "@/lib/looks";

// Common IANA tz subset; "Other" lets the user type their own.
const TIMEZONES = [
  "UTC",
  "America/Los_Angeles",
  "America/New_York",
  "Europe/London",
  "Europe/Berlin",
  "Asia/Kolkata",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Australia/Sydney",
];

export default function SettingsPage() {
  const { user, loading, logout, setUser } = useUser();
  const [timezone, setTimezone] = useState("UTC");
  const [accounts, setAccounts] = useState<AccountResponse[] | null>(null);
  const [acctError, setAcctError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (user) {
      setTimezone(user.timezone);
    }
  }, [user]);

  useEffect(() => {
    let alive = true;
    listAccounts()
      .then((rows) => {
        if (alive) setAccounts(rows);
      })
      .catch((err) => {
        if (alive) {
          setAcctError(
            err instanceof ApiError ? err.message : "Couldn't load accounts",
          );
        }
      });
    return () => {
      alive = false;
    };
  }, []);

  async function onSavePreferences(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setStatus(null);
    setError(null);
    try {
      const updated = await updateMe({ timezone });
      setUser(updated);
      setStatus("Preferences saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save settings");
    } finally {
      setSaving(false);
    }
  }


  if (loading) {
    return (
      <div className="mx-auto max-w-3xl">
        <p className="ui-meta">Loading…</p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Settings" description="Preferences, daily call and accounts." />

      <div className="flex flex-col gap-6">
        <section data-testid="settings-preferences" className="ui-panel">
          <PanelHeader
            title="Preferences"
            description="Currency and timezone used across Fivo."
          />
          <form onSubmit={onSavePreferences}>
            <div className="grid grid-cols-1 gap-4 px-4 py-4 sm:grid-cols-2">
              <Field label="Preferred currency">
                <div
                  data-testid="settings-currency-locked"
                  className="ui-input flex cursor-not-allowed items-center justify-between bg-surface-container-low text-on-surface-variant"
                >
                  <span className="ui-num">{user?.preferred_currency}</span>
                  <span className="material-symbols-outlined text-[16px] text-on-surface-variant" aria-hidden>
                    lock
                  </span>
                </div>
                <p className="ui-meta mt-1.5 text-[12px]">
                  Locked until multi-currency support ships. Changing it now would
                  leave existing transactions and account balances in the wrong
                  denomination.
                </p>
              </Field>

              <Field label="Timezone">
                <select
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                  disabled={saving}
                  data-testid="settings-timezone"
                  className="ui-input"
                >
                  {(TIMEZONES.includes(timezone)
                    ? TIMEZONES
                    : [...TIMEZONES, timezone]
                  ).map((tz) => (
                    <option key={tz} value={tz}>
                      {tz}
                    </option>
                  ))}
                </select>
              </Field>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-3 border-t border-outline-variant px-4 py-3">
              {status && (
                <span data-testid="settings-status" className="text-[13px] text-primary">
                  {status}
                </span>
              )}
              {error && (
                <span data-testid="settings-error" className="text-[13px] text-error">
                  {error}
                </span>
              )}
              <button
                type="submit"
                disabled={saving}
                data-testid="settings-save"
                className="ui-btn ui-btn-primary"
              >
                {saving ? "Saving…" : "Save changes"}
              </button>
            </div>
          </form>
        </section>

        <DailyCallSection />

        <AppearanceSection />

        <section data-testid="settings-accounts" className="ui-panel">
          <PanelHeader title="Accounts" description="Money sources Fivo tracks for you." />
          {acctError ? (
            <p className="px-4 py-4 text-[13px] text-error">{acctError}</p>
          ) : accounts == null ? (
            <p className="ui-meta px-4 py-4">Loading…</p>
          ) : accounts.length === 0 ? (
            <div className="px-4 py-10 text-center">
              <p className="text-[14px] font-medium">No accounts yet.</p>
              <p className="ui-meta mt-1">Accounts you add will show up here.</p>
            </div>
          ) : (
            <ul className="ui-list">
              {accounts.map((a) => (
                <li key={a.id} data-testid="account-row" className="ui-row">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-[14px] font-medium text-on-surface">
                        {a.name}
                      </span>
                      {a.is_primary && <span className="ui-chip">Primary</span>}
                    </div>
                    <p className="ui-meta mt-0.5 capitalize">
                      {a.account_type.replace("_", " ")} · {a.currency}
                    </p>
                  </div>
                  <span className="ui-num text-[14px] font-medium text-on-surface">
                    {Number(a.balance).toLocaleString(undefined, {
                      style: "currency",
                      currency: a.currency,
                    })}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section data-testid="settings-danger" className="ui-panel">
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-4">
            <div className="min-w-0">
              <h2 className="ui-panel-title">Sign out</h2>
              <p className="ui-meta mt-0.5">
                You&apos;ll need your email and password to sign back in.
              </p>
            </div>
            <button
              onClick={logout}
              data-testid="settings-logout"
              className="ui-btn ui-btn-danger"
            >
              Sign out of Fivo
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}

function PanelHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="ui-panel-header">
      <div className="min-w-0">
        <h2 className="ui-panel-title">{title}</h2>
        {description && <p className="ui-meta mt-0.5">{description}</p>}
      </div>
      {actions}
    </div>
  );
}

function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block min-w-0">
      <span className="ui-label mb-1.5 block">{label}</span>
      {children}
    </label>
  );
}

const THEME_OPTIONS: Array<{
  value: Theme;
  label: string;
  description: string;
  icon: string;
}> = [
  {
    value: "system",
    label: "System",
    description: "Follow your OS appearance",
    icon: "settings_brightness",
  },
  {
    value: "light",
    label: "Light",
    description: "Bright surfaces, dark text",
    icon: "light_mode",
  },
  {
    value: "dark",
    label: "Dark",
    description: "Dimmed surfaces, light text",
    icon: "dark_mode",
  },
];

function AppearanceSection() {
  const { theme, setTheme, resolvedTheme, look, setLook } = useTheme();
  return (
    <section data-testid="settings-appearance" className="ui-panel">
      <PanelHeader title="Appearance" description="Saved to this browser only." />
      <div className="px-4 pt-4">
        <p id="settings-look-label" className="text-[13px] font-medium text-on-surface">
          Theme
        </p>
        <div
          role="group"
          aria-labelledby="settings-look-label"
          className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4"
        >
          {LOOKS.map((opt) => {
            const selected = look === opt.id;
            const swatch = opt.swatch[resolvedTheme];
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => setLook(opt.id)}
                aria-pressed={selected}
                data-testid={`settings-look-${opt.id}`}
                className={`rounded-md border p-2 text-left transition-colors ${
                  selected
                    ? "border-on-surface bg-surface-container-high"
                    : "border-outline-variant hover:bg-surface-container-high"
                }`}
              >
                {/* The theme in small: its page, a panel, Home's card, its voice colour. */}
                <span
                  aria-hidden
                  className="flex h-14 items-stretch gap-1.5 rounded border border-outline-variant p-1.5"
                  style={{ background: swatch.page }}
                >
                  <span className="flex-1 rounded-sm" style={{ background: swatch.hero }} />
                  <span
                    className="flex w-7 items-end justify-center rounded-sm pb-1"
                    style={{ background: swatch.panel }}
                  >
                    <span className="size-2.5 rounded-full" style={{ background: swatch.accent }} />
                  </span>
                </span>
                <span className="mt-2 flex items-center justify-between gap-2">
                  <span className="text-[14px] font-medium text-on-surface">{opt.label}</span>
                  {selected && (
                    <span className="material-symbols-outlined text-[16px] text-on-surface" aria-hidden>
                      check
                    </span>
                  )}
                </span>
                <span className="ui-meta block text-[12px]">{opt.description}</span>
              </button>
            );
          })}
        </div>
      </div>
      <div className="px-4 py-4">
        <p id="settings-mode-label" className="text-[13px] font-medium text-on-surface">
          Mode
        </p>
        <div
          role="group"
          aria-labelledby="settings-mode-label"
          className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-3"
        >
          {THEME_OPTIONS.map((opt) => {
            const selected = theme === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => setTheme(opt.value)}
                aria-pressed={selected}
                data-testid={`settings-theme-${opt.value}`}
                className={`flex items-start gap-2.5 rounded-md border px-3 py-2.5 text-left transition-colors ${
                  selected
                    ? "border-on-surface bg-surface-container-high"
                    : "border-outline-variant hover:bg-surface-container-high"
                }`}
              >
                <span
                  className={`material-symbols-outlined mt-px text-[18px] ${selected ? "text-on-surface" : "text-on-surface-variant"}`}
                  aria-hidden
                >
                  {opt.icon}
                </span>
                <span className="min-w-0">
                  <span className="block text-[14px] font-medium text-on-surface">
                    {opt.label}
                  </span>
                  <span className="ui-meta block text-[12px]">{opt.description}</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}
