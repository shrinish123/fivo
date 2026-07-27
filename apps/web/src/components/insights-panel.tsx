"use client";

import {
  ApiError,
  generateInsights,
  listInsights,
  updateInsightStatus,
  type InsightResponse,
} from "@fivo/api";
import { useCallback, useEffect, useState } from "react";

import { formatCurrency } from "@/lib/format";

const ICON_FOR_TYPE: Record<string, string> = {
  spending_pattern: "trending_up",
  savings_opportunity: "savings",
  subscription_optimization: "subscriptions",
  budget_alert: "warning",
  trend_analysis: "insights",
  yield_opportunity: "monitoring",
};

export function InsightsPanel({ currency }: { currency: string }) {
  const [items, setItems] = useState<InsightResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listInsights("active", 5);
      setItems(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load insights");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const onGenerate = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await generateInsights();
      setItems(res.items);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Generation failed",
      );
    } finally {
      setBusy(false);
    }
  }, []);

  const onDismiss = useCallback(async (id: string) => {
    const before = items;
    setItems(items.filter((i) => i.id !== id));
    try {
      await updateInsightStatus(id, "dismissed");
    } catch (err) {
      // restore on failure
      setItems(before);
      setError(err instanceof ApiError ? err.message : "Dismiss failed");
    }
  }, [items]);

  return (
    <section
      data-testid="insights-panel"
      className="bg-surface-container rounded-[1.5rem] p-8"
    >
      <header className="flex items-center justify-between mb-6">
        <div>
          <h3 className="text-xl font-bold font-headline">AI Insights</h3>
          <p className="text-xs text-on-surface-variant mt-1">
            Targeted observations based on this month&apos;s activity.
          </p>
        </div>
        <button
          onClick={() => void onGenerate()}
          disabled={busy}
          data-testid="insights-generate"
          className="px-4 py-2 rounded-lg bg-primary text-on-primary text-xs font-bold uppercase tracking-widest hover:opacity-90 disabled:opacity-40 transition"
        >
          {busy ? "Generating…" : "Generate"}
        </button>
      </header>

      {error && (
        <p data-testid="insights-error" className="text-xs text-error mb-4">
          {error}
        </p>
      )}

      {loading ? (
        <p className="text-sm text-on-surface-variant">Loading…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-on-surface-variant" data-testid="insights-empty">
          No insights yet. Click &ldquo;Generate&rdquo; to analyze your recent
          activity.
        </p>
      ) : (
        <ul className="space-y-3">
          {items.map((i) => (
            <li
              key={i.id}
              data-testid="insight-card"
              className="flex gap-4 p-4 rounded-xl bg-surface-container-low border border-outline-variant/40"
            >
              <div className="flex-shrink-0 w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center text-primary">
                <span className="material-symbols-outlined text-xl">
                  {ICON_FOR_TYPE[i.insight_type] ?? "lightbulb"}
                </span>
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-baseline justify-between gap-3">
                  <h4 className="text-sm font-bold truncate">{i.title}</h4>
                  {typeof i.impact_value === "number" && i.impact_value > 0 && (
                    <span className="text-xs font-semibold text-primary whitespace-nowrap">
                      {formatCurrency(i.impact_value, currency)}
                    </span>
                  )}
                </div>
                <p className="text-xs text-on-surface-variant mt-1 leading-relaxed">
                  {i.description}
                </p>
              </div>
              <button
                onClick={() => void onDismiss(i.id)}
                aria-label="Dismiss insight"
                data-testid="insight-dismiss"
                className="text-on-surface-variant/70 hover:text-on-surface transition"
              >
                <span className="material-symbols-outlined text-base">close</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
