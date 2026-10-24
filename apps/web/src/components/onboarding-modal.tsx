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
      className="fixed inset-0 z-[110] flex items-center justify-center overflow-y-auto bg-surface-container-lowest/80 p-4 backdrop-blur-sm"
    >
      <div className="ui-panel my-auto w-full max-w-md text-[14px] text-on-surface">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">Set up Fivo</h2>
          <div className="flex items-center gap-3">
            <span className="ui-meta ui-num">Step {step} of 3</span>
            <div className="flex gap-1">
              {[1, 2, 3].map((n) => (
                <span
                  key={n}
                  className={`h-1 w-6 rounded-full ${n <= step ? "bg-on-surface" : "bg-surface-container-high"}`}
                />
              ))}
            </div>
          </div>
        </div>

        <div className="px-4 py-4">
          {step === 1 && (
            <div data-testid="onboarding-step-1">
              <h3 className="text-[16px] font-semibold text-on-surface">
                What currency do you use?
              </h3>
              <p className="ui-meta mt-1 mb-4">
                This sets the currency for your account and all transactions.
                Multi-currency support is coming later — once you record
                transactions, this is locked.
              </p>
              <label className="block">
                <span className="ui-label mb-1.5 block">Currency</span>
                <select
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                  data-testid="onboarding-currency"
                  className="ui-input"
                >
                  {CURRENCIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {step === 2 && (
            <div data-testid="onboarding-step-2">
              <h3 className="text-[16px] font-semibold text-on-surface">
                Opening balance?
              </h3>
              <p className="ui-meta mt-1 mb-4">
                How much money is in your account today? Skip if you want to
                start at zero — you can edit this from Settings later.
              </p>
              <label className="block">
                <span className="ui-label mb-1.5 block">Opening balance ({currency})</span>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={openingBalance}
                  onChange={(e) => setOpeningBalance(e.target.value)}
                  placeholder="0.00"
                  data-testid="onboarding-opening-balance"
                  className="ui-input ui-num"
                />
              </label>
            </div>
          )}

          {step === 3 && (
            <div data-testid="onboarding-step-3">
              <h3 className="text-[16px] font-semibold text-on-surface">
                Set a monthly budget?
              </h3>
              <p className="ui-meta mt-1 mb-4">
                Optional. We&apos;ll show your spend vs this number on the
                dashboard.
                You can add per-category and weekly budgets later from the
                Budgets page.
              </p>
              <label className="flex cursor-pointer items-center gap-2.5">
                <input
                  type="checkbox"
                  checked={wantsBudget}
                  onChange={(e) => setWantsBudget(e.target.checked)}
                  data-testid="onboarding-budget-toggle"
                  className="h-4 w-4 cursor-pointer accent-on-surface"
                />
                <span className="text-[14px] font-medium">
                  Yes, set a monthly budget
                </span>
              </label>
              {wantsBudget && (
                <label className="mt-4 block">
                  <span className="ui-label mb-1.5 block">Monthly budget ({currency})</span>
                  <input
                    type="number"
                    min="0"
                    step="100"
                    value={monthlyBudget}
                    onChange={(e) => setMonthlyBudget(e.target.value)}
                    placeholder="e.g. 30000"
                    data-testid="onboarding-budget-amount"
                    className="ui-input ui-num"
                    autoFocus
                  />
                </label>
              )}
            </div>
          )}

          {error && (
            <p data-testid="onboarding-error" className="mt-4 text-[13px] text-error">
              {error}
            </p>
          )}
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-outline-variant px-4 py-3">
          <button
            type="button"
            onClick={() => setStep((s) => (s > 1 ? ((s - 1) as 1 | 2) : s))}
            disabled={step === 1}
            data-testid="onboarding-back"
            className="ui-btn ui-btn-ghost"
          >
            ← Back
          </button>
          {step < 3 ? (
            <button
              type="button"
              onClick={() => setStep((s) => ((s + 1) as 2 | 3))}
              data-testid="onboarding-next"
              className="ui-btn ui-btn-primary"
            >
              Next →
            </button>
          ) : (
            <button
              type="button"
              onClick={() => void submit()}
              disabled={submitting}
              data-testid="onboarding-finish"
              className="ui-btn ui-btn-primary"
            >
              {submitting ? "Saving…" : "Get started"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
