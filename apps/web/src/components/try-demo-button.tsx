"use client";

import { ApiError, startDemo, startLenderDemo } from "@fivo/api";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { clearAccountState, markDemoSession } from "@/lib/account-state";

/**
 * "Try it now": opens a seeded sandbox account (a week of spends, budgets
 * and past calls) with no signup, then lands on the dashboard. With
 * `lender`, a loan officer on the demo branch, landing on the lender board.
 */
export function TryDemoButton({
  className,
  children,
  lender = false,
}: {
  className: string;
  children: React.ReactNode;
  lender?: boolean;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onClick() {
    setBusy(true);
    setError(null);
    try {
      if (lender) {
        await startLenderDemo();
        clearAccountState();
        router.push("/lender/");
      } else {
        await startDemo();
        clearAccountState();
        markDemoSession();
        router.push("/app/");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't open the demo. Try again.");
      setBusy(false);
    }
  }

  return (
    <span className="inline-flex flex-col items-start gap-1.5">
      <button
        type="button"
        onClick={onClick}
        disabled={busy}
        data-testid={lender ? "try-lender" : "try-demo"}
        className={className}
      >
        {busy ? "Setting up your demo…" : children}
      </button>
      {error && (
        <span role="alert" className="text-[13px] text-error">
          {error}
        </span>
      )}
    </span>
  );
}
