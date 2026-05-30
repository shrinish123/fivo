"use client";

import { ApiError, listAccounts, updateMe, type AccountResponse } from "@fivo/api";
import { useEffect, useState } from "react";

import { useTheme, type Theme } from "@/components/theme-provider";
import { useUser } from "@/components/user-provider";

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
      <div className="max-w-3xl mx-auto">
        <p className="text-on-surface-variant">Loading…</p>
      </div>
    );
  }

  return (
    <div className="max-w-3xl mx-auto space-y-10">
      <section>
        <h2 className="text-[3rem] font-extrabold tracking-tight font-headline leading-none mb-2">
          Settings
        </h2>
        <p className="text-on-surface-variant text-lg">
          Preferences and account controls.
        </p>
      </section>

      <section
        data-testid="settings-preferences"
        className="bg-surface-container rounded-[1.5rem] p-8"
      >
        <h3 className="text-xl font-bold font-headline mb-6">Preferences</h3>
        <form onSubmit={onSavePreferences} className="space-y-5">
          <Field label="Preferred currency">
            <div
              data-testid="settings-currency-locked"
              className="w-full bg-surface-container border border-outline-variant/40 rounded-lg px-4 py-2.5 text-on-surface-variant flex items-center justify-between cursor-not-allowed"
            >
              <span className="tabular-nums">{user?.preferred_currency}</span>
              <span className="material-symbols-outlined text-base text-on-surface-variant/60">
                lock
              </span>
            </div>
            <p className="text-[10px] text-on-surface-variant/60 mt-1">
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
              className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-4 py-2.5 text-on-surface focus:ring-2 focus:ring-primary/40 outline-none"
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

          <div className="flex items-center justify-between pt-2">
            <div className="text-xs">
              {status && (
                <span
                  data-testid="settings-status"
                  className="text-primary font-semibold"
                >
                  {status}
                </span>
              )}
              {error && (
                <span data-testid="settings-error" className="text-error">
                  {error}
                </span>
              )}
            </div>
            <button
              type="submit"
              disabled={saving}
              data-testid="settings-save"
              className="px-6 py-2.5 rounded-lg bg-primary text-on-primary text-xs font-bold uppercase tracking-widest hover:opacity-90 disabled:opacity-40 transition"
            >
              {saving ? "Saving…" : "Save changes"}
            </button>
          </div>
        </form>
      </section>

      <AppearanceSection />

      <section
        data-testid="settings-accounts"
        className="bg-surface-container rounded-[1.5rem] p-8"
      >
        <h3 className="text-xl font-bold font-headline mb-2">Accounts</h3>
        <p className="text-xs text-on-surface-variant mb-6">
          Money sources Fivo tracks for you.
        </p>
        {acctError ? (
          <p className="text-sm text-error">{acctError}</p>
        ) : accounts == null ? (
          <p className="text-sm text-on-surface-variant">Loading…</p>
        ) : accounts.length === 0 ? (
          <p className="text-sm text-on-surface-variant">
            No accounts yet.
          </p>
        ) : (
          <ul className="space-y-3">
            {accounts.map((a) => (
              <li
                key={a.id}
                data-testid="account-row"
                className="flex items-center justify-between p-4 rounded-xl bg-surface-container-low border border-outline-variant/40"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold">{a.name}</span>
                    {a.is_primary && (
                      <span className="text-[9px] uppercase tracking-widest font-bold text-primary border border-primary/40 rounded px-1.5 py-0.5">
                        Primary
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-on-surface-variant mt-0.5">
                    {a.account_type.replace("_", " ")} · {a.currency}
                  </p>
                </div>
                <span className="text-sm font-headline font-bold tabular-nums">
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

      <section
        data-testid="settings-danger"
        className="bg-surface-container rounded-[1.5rem] p-8 border border-error/20"
      >
        <h3 className="text-xl font-bold font-headline mb-2 text-error">
          Sign out
        </h3>
        <p className="text-xs text-on-surface-variant mb-5">
          You&apos;ll need your email and password to sign back in.
        </p>
        <button
          onClick={logout}
          data-testid="settings-logout"
          className="px-6 py-2.5 rounded-lg bg-error/10 text-error border border-error/30 text-xs font-bold uppercase tracking-widest hover:bg-error/20 transition"
        >
          Sign out of Fivo
        </button>
      </section>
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
    <label className="block">
      <span className="text-[10px] uppercase font-bold tracking-widest text-on-surface-variant mb-1.5 block">
        {label}
      </span>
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
  const { theme, setTheme } = useTheme();
  return (
    <section
      data-testid="settings-appearance"
      className="bg-surface-container rounded-[1.5rem] p-8"
    >
      <h3 className="text-xl font-bold font-headline mb-2">Appearance</h3>
      <p className="text-xs text-on-surface-variant mb-6">
        Saved to this browser only.
      </p>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {THEME_OPTIONS.map((opt) => {
          const selected = theme === opt.value;
          return (
            <button
              key={opt.value}
              type="button"
              onClick={() => setTheme(opt.value)}
              data-testid={`settings-theme-${opt.value}`}
              className={`flex flex-col items-start gap-2 p-4 rounded-xl border transition text-left ${
                selected
                  ? "bg-primary/10 border-primary/50 text-on-surface"
                  : "bg-surface-container-low border-outline-variant/50 hover:border-outline-variant/40"
              }`}
            >
              <span
                className={`material-symbols-outlined text-2xl ${selected ? "text-primary" : "text-on-surface-variant"}`}
              >
                {opt.icon}
              </span>
              <div>
                <p className="text-sm font-bold">{opt.label}</p>
                <p className="text-[11px] text-on-surface-variant">
                  {opt.description}
                </p>
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
