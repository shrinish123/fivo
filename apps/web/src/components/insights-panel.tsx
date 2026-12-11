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
import { moneyInText } from "./insights-feed-card";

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
    <section data-testid="insights-panel" className="ui-panel">
      <header className="ui-panel-header">
        <h2 className="ui-panel-title">Insights</h2>
        <button
          onClick={() => void onGenerate()}
          disabled={busy}
          data-testid="insights-generate"
          className="ui-btn ui-btn-secondary ui-btn-sm"
        >
          {busy ? "Generating…" : "Generate"}
        </button>
      </header>

      {error && (
        <p
          data-testid="insights-error"
          className="border-b border-outline-variant px-4 py-2 text-[13px] text-error"
        >
          {error}
        </p>
      )}

      {loading ? (
        <p className="ui-meta px-4 py-4">Loading…</p>
      ) : items.length === 0 ? (
        <div className="px-4 py-10 text-center" data-testid="insights-empty">
          <p className="text-[14px] font-medium">No insights yet</p>
          <p className="ui-meta mt-1">
            Click &ldquo;Generate&rdquo; to analyze your recent activity.
          </p>
        </div>
      ) : (
        <ul className="ui-list">
          {items.map((i) => (
            <li key={i.id} data-testid="insight-card" className="ui-row items-start">
              <span className="material-symbols-outlined mt-px text-[18px] text-on-surface-variant" aria-hidden>
                {ICON_FOR_TYPE[i.insight_type] ?? "lightbulb"}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[14px] font-medium text-on-surface">{moneyInText(i.title)}</p>
                <p className="ui-meta mt-0.5 leading-relaxed">{moneyInText(i.description)}</p>
              </div>
              {typeof i.impact_value === "number" && i.impact_value > 0 && (
                <span className="ui-num shrink-0 whitespace-nowrap text-[14px] font-medium text-on-surface">
                  {formatCurrency(i.impact_value, currency)}
                </span>
              )}
              <button
                onClick={() => void onDismiss(i.id)}
                aria-label="Dismiss insight"
                data-testid="insight-dismiss"
                className="ui-btn ui-btn-ghost ui-btn-sm -my-1 w-7 shrink-0 px-0"
              >
                <span className="material-symbols-outlined" aria-hidden>close</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
