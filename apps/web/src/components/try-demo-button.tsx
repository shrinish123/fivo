"use client";

import { ApiError, startDemo } from "@fivo/api";
import { useRouter } from "next/navigation";
import { useState } from "react";

/**
 * "Try it now": opens a seeded sandbox account (a week of spends, budgets
 * and past calls) with no signup, then lands on the dashboard.
 */
export function TryDemoButton({
  className,
  children,
}: {
  className: string;
  children: React.ReactNode;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onClick() {
    setBusy(true);
    setError(null);
    try {
      await startDemo();
      router.push("/app/");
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
        data-testid="try-demo"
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
