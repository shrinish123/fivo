"use client";

import { ApiError, updateMe } from "@fivo/api";
import { useEffect, useState } from "react";

import { useUser } from "@/components/user-provider";

export default function ProfilePage() {
  const { user, loading, setUser } = useUser();
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (user) {
      setFirstName(user.first_name);
      setLastName(user.last_name);
    }
  }, [user]);

  async function onSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setStatus(null);
    setError(null);
    try {
      const updated = await updateMe({
        first_name: firstName,
        last_name: lastName,
      });
      setUser(updated);
      setStatus("Saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save profile");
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
          Profile
        </h2>
        <p className="text-on-surface-variant text-lg">
          Your account details.
        </p>
      </section>

      <div className="bg-surface-container rounded-[1.5rem] p-8">
        <div className="flex items-center gap-6 mb-10">
          <div
            className="w-20 h-20 rounded-full bg-gradient-to-br from-primary to-primary-container flex items-center justify-center shadow-lg"
            data-testid="profile-avatar"
          >
            <span className="text-on-primary-container text-3xl font-headline font-bold">
              {user?.first_name?.[0]?.toUpperCase() ?? "?"}
              {user?.last_name?.[0]?.toUpperCase() ?? ""}
            </span>
          </div>
          <div>
            <p className="text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-1">
              {user?.tier ?? ""} tier
            </p>
            <h3 className="text-2xl font-headline font-bold" data-testid="profile-email">
              {user?.email}
            </h3>
            <p className="text-xs text-on-surface-variant mt-1">
              Joined {user?.created_at ? new Date(user.created_at).toLocaleDateString() : ""}
            </p>
          </div>
        </div>

        <form onSubmit={onSave} className="space-y-5">
          <div className="grid grid-cols-2 gap-4">
            <Field label="First name">
              <input
                type="text"
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                disabled={saving}
                required
                data-testid="profile-first-name"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-4 py-2.5 text-on-surface focus:ring-2 focus:ring-primary/40 outline-none"
              />
            </Field>
            <Field label="Last name">
              <input
                type="text"
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                disabled={saving}
                required
                data-testid="profile-last-name"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-4 py-2.5 text-on-surface focus:ring-2 focus:ring-primary/40 outline-none"
              />
            </Field>
          </div>
          <Field label="Preferred currency">
            <div
              data-testid="profile-currency-locked"
              className="w-full bg-surface-container border border-outline-variant/40 rounded-lg px-4 py-2.5 text-on-surface-variant flex items-center justify-between cursor-not-allowed"
            >
              <span className="tabular-nums">{user?.preferred_currency}</span>
              <span className="material-symbols-outlined text-base text-on-surface-variant/60">
                lock
              </span>
            </div>
            <p className="text-[10px] text-on-surface-variant/60 mt-1">
              Currency is locked until multi-currency support ships. Changing
              it now would leave existing balances + transactions in the wrong
              denomination.
            </p>
          </Field>
          <Field label="Email">
            <input
              type="email"
              value={user?.email ?? ""}
              disabled
              className="w-full bg-surface-container border border-outline-variant/40 rounded-lg px-4 py-2.5 text-on-surface-variant cursor-not-allowed"
            />
            <p className="text-[10px] text-on-surface-variant/60 mt-1">
              Email changes require support — contact us if you need this.
            </p>
          </Field>

          <div className="flex items-center justify-between pt-4">
            <div className="text-xs">
              {status && (
                <span
                  data-testid="profile-status"
                  className="text-primary font-semibold"
                >
                  {status}
                </span>
              )}
              {error && (
                <span data-testid="profile-error" className="text-error">
                  {error}
                </span>
              )}
            </div>
            <button
              type="submit"
              disabled={saving}
              data-testid="profile-save"
              className="px-6 py-2.5 rounded-lg bg-primary text-on-primary text-xs font-bold uppercase tracking-widest hover:opacity-90 disabled:opacity-40 transition"
            >
              {saving ? "Saving…" : "Save changes"}
            </button>
          </div>
        </form>
      </div>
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
