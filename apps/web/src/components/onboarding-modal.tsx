"use client";

import { ApiError, completeOnboarding } from "@fivo/api";
import { useEffect, useState } from "react";

import { useUser } from "@/components/user-provider";

const CURRENCIES = ["INR", "USD", "EUR", "GBP", "JPY", "AUD", "CAD", "SGD"];

interface Props {
  /** Called when the modal closes — successful submit or skip. */
  onComplete?: () => void;
}

/**
 * One-time onboarding modal shown when `user.onboarded_at` is null.
 * Collects currency override, opening balance, and an optional overall
 * monthly budget. All fields skippable (the only mandatory step is
 * pressing "Get started").
 */
export function OnboardingModal({ onComplete }: Props) {
  const { user, setUser } = useUser();
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [currency, setCurrency] = useState("INR");
  const [openingBalance, setOpeningBalance] = useState("");
  const [wantsBudget, setWantsBudget] = useState(false);
  const [monthlyBudget, setMonthlyBudget] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Show modal exactly once when the user lands without onboarded_at set.
  useEffect(() => {
    if (user && user.onboarded_at == null) {
      setOpen(true);
      setCurrency(user.preferred_currency || "INR");
    }
  }, [user]);

  if (!open) return null;

  async function submit() {
    setSubmitting(true);
    setError(null);
    const payload: Record<string, unknown> = {
      preferred_currency: currency,
    };
    if (openingBalance.trim()) {
      const n = Number(openingBalance);
      if (Number.isFinite(n) && n >= 0) payload.opening_balance = n;
    }
    if (wantsBudget && monthlyBudget.trim()) {
      const n = Number(monthlyBudget);
      if (Number.isFinite(n) && n > 0) payload.monthly_budget_amount = n;
    }
    try {
      const updated = await completeOnboarding(payload);
      setUser(updated);
      setOpen(false);
      onComplete?.();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Couldn't complete setup",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      data-testid="onboarding-modal"
      className="fixed inset-0 z-[110] flex items-center justify-center p-6 bg-surface-container-lowest/95 backdrop-blur-md"
    >
      <div className="bg-surface-container rounded-3xl p-8 max-w-md w-full shadow-2xl border border-outline-variant/40">
        <div className="flex items-center justify-between mb-6">
          <p className="text-[10px] uppercase font-bold tracking-widest text-primary">
            Step {step} of 3
          </p>
          <div className="flex gap-1">
            {[1, 2, 3].map((n) => (
              <span
                key={n}
                className={`h-1 w-8 rounded-full ${n <= step ? "bg-primary" : "bg-outline-variant/30"}`}
              />
            ))}
          </div>
        </div>

        {step === 1 && (
          <div data-testid="onboarding-step-1">
            <h2 className="text-2xl font-headline font-bold mb-2">
              What currency do you use?
            </h2>
            <p className="text-sm text-on-surface-variant mb-6 leading-relaxed">
              This sets the currency for your account and all transactions.
              Multi-currency support is coming later — once you record
              transactions, this is locked.
            </p>
            <select
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
              data-testid="onboarding-currency"
              className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-4 py-3 text-on-surface focus:ring-2 focus:ring-primary/40 outline-none text-lg"
            >
              {CURRENCIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        )}

        {step === 2 && (
          <div data-testid="onboarding-step-2">
            <h2 className="text-2xl font-headline font-bold mb-2">
              Opening balance?
            </h2>
            <p className="text-sm text-on-surface-variant mb-6 leading-relaxed">
              How much money is in your account today? Skip if you want to
              start at zero — you can edit this from Settings later.
            </p>
            <div className="flex items-center gap-2">
              <span className="text-2xl font-headline font-bold text-on-surface-variant w-12 text-center">
                {currency}
              </span>
              <input
                type="number"
                min="0"
                step="0.01"
                value={openingBalance}
                onChange={(e) => setOpeningBalance(e.target.value)}
                placeholder="0.00"
                data-testid="onboarding-opening-balance"
                className="flex-1 bg-surface-container-high border border-outline-variant/50 rounded-lg px-4 py-3 text-on-surface tabular-nums focus:ring-2 focus:ring-primary/40 outline-none text-lg"
              />
            </div>
          </div>
        )}

        {step === 3 && (
          <div data-testid="onboarding-step-3">
            <h2 className="text-2xl font-headline font-bold mb-2">
              Set a monthly budget?
            </h2>
            <p className="text-sm text-on-surface-variant mb-6 leading-relaxed">
              Optional. We&apos;ll show your spend vs this number on the
              dashboard.
              You can add per-category and weekly budgets later from the
              Budgets page.
            </p>
            <label className="flex items-center gap-3 mb-4 cursor-pointer">
              <input
                type="checkbox"
                checked={wantsBudget}
                onChange={(e) => setWantsBudget(e.target.checked)}
                data-testid="onboarding-budget-toggle"
                className="w-5 h-5 rounded"
              />
              <span className="text-sm font-medium">
                Yes, set a monthly budget
              </span>
            </label>
            {wantsBudget && (
              <div className="flex items-center gap-2 mt-4">
                <span className="text-2xl font-headline font-bold text-on-surface-variant w-12 text-center">
                  {currency}
                </span>
                <input
                  type="number"
                  min="0"
                  step="100"
                  value={monthlyBudget}
                  onChange={(e) => setMonthlyBudget(e.target.value)}
                  placeholder="e.g. 30000"
                  data-testid="onboarding-budget-amount"
                  className="flex-1 bg-surface-container-high border border-outline-variant/50 rounded-lg px-4 py-3 text-on-surface tabular-nums focus:ring-2 focus:ring-primary/40 outline-none text-lg"
                  autoFocus
                />
              </div>
            )}
          </div>
        )}

        {error && (
          <p
            data-testid="onboarding-error"
            className="text-xs text-error mt-4"
          >
            {error}
          </p>
        )}

        <div className="flex justify-between items-center mt-8">
          <button
            type="button"
            onClick={() => setStep((s) => (s > 1 ? ((s - 1) as 1 | 2) : s))}
            disabled={step === 1}
            data-testid="onboarding-back"
            className="text-xs uppercase font-bold tracking-widest text-on-surface-variant disabled:opacity-30 hover:text-on-surface transition"
          >
            ← Back
          </button>
          {step < 3 ? (
            <button
              type="button"
              onClick={() => setStep((s) => ((s + 1) as 2 | 3))}
              data-testid="onboarding-next"
              className="px-6 py-2.5 rounded-lg bg-primary text-on-primary text-xs font-bold uppercase tracking-widest hover:opacity-90 transition"
            >
              Next →
            </button>
          ) : (
            <button
              type="button"
              onClick={() => void submit()}
              disabled={submitting}
              data-testid="onboarding-finish"
              className="px-6 py-2.5 rounded-lg bg-primary text-on-primary text-xs font-bold uppercase tracking-widest hover:opacity-90 disabled:opacity-40 transition"
            >
              {submitting ? "Saving…" : "Get started"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
