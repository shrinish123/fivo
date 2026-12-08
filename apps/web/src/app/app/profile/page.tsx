"use client";

import { ApiError, updateMe } from "@fivo/api";
import { useEffect, useState } from "react";

import { PageHeader } from "@/components/page-header";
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
      <div className="mx-auto max-w-3xl">
        <p className="ui-meta">Loading…</p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Profile" description="Your account details." />

      <section className="ui-panel">
        <div className="flex items-center gap-3 border-b border-outline-variant px-4 py-4">
          <div
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary-container text-on-primary-container"
            data-testid="profile-avatar"
          >
            <span className="text-[14px] font-semibold">
              {user?.first_name?.[0]?.toUpperCase() ?? "?"}
              {user?.last_name?.[0]?.toUpperCase() ?? ""}
            </span>
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2
                className="truncate text-[14px] font-medium text-on-surface"
                data-testid="profile-email"
              >
                {user?.email}
              </h2>
              {user?.tier && (
                <span className="ui-chip capitalize">{user.tier} tier</span>
              )}
            </div>
            <p className="ui-meta mt-0.5">
              Joined {user?.created_at ? new Date(user.created_at).toLocaleDateString() : ""}
            </p>
          </div>
        </div>

        <form onSubmit={onSave}>
          <div className="grid grid-cols-1 gap-4 px-4 py-4 sm:grid-cols-2">
            <Field label="First name">
              <input
                type="text"
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                disabled={saving}
                required
                data-testid="profile-first-name"
                className="ui-input"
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
                className="ui-input"
              />
            </Field>
            <Field label="Preferred currency">
              <div
                data-testid="profile-currency-locked"
                className="ui-input flex cursor-not-allowed items-center justify-between bg-surface-container-low text-on-surface-variant"
              >
                <span className="ui-num">{user?.preferred_currency}</span>
                <span className="material-symbols-outlined text-[16px] text-on-surface-variant" aria-hidden>
                  lock
                </span>
              </div>
              <p className="ui-meta mt-1.5 text-[12px]">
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
                className="ui-input cursor-not-allowed bg-surface-container-low text-on-surface-variant"
              />
              <p className="ui-meta mt-1.5 text-[12px]">
                Email changes require support — contact us if you need this.
              </p>
            </Field>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-outline-variant px-4 py-3">
            {status && (
              <span data-testid="profile-status" className="text-[13px] text-primary">
                {status}
              </span>
            )}
            {error && (
              <span data-testid="profile-error" className="text-[13px] text-error">
                {error}
              </span>
            )}
            <button
              type="submit"
              disabled={saving}
              data-testid="profile-save"
              className="ui-btn ui-btn-primary"
            >
              {saving ? "Saving…" : "Save changes"}
            </button>
          </div>
        </form>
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
    <label className="block min-w-0">
      <span className="ui-label mb-1.5 block">{label}</span>
      {children}
    </label>
  );
}
