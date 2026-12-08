"use client";

import { getInsightsFeed, type InsightResponse } from "@fivo/api";
import { useEffect, useState } from "react";

const ICON_FOR_TYPE: Record<string, string> = {
  spending_pattern: "trending_up",
  savings_opportunity: "savings",
  subscription_optimization: "subscriptions",
  budget_alert: "warning",
  trend_analysis: "insights",
  yield_opportunity: "monitoring",
};

interface Props {
  refreshKey?: number;
  /** How many insights to show. Dashboard surfaces 1; analytics page can
   *  ask for more. */
  limit?: number;
}

// While the server is writing new insights, when to ask again: quickly
// at first, then less often, for about a minute. After that the card
// stops saying more is coming and leaves it for the next visit.
const ASK_AGAIN_AFTER_MS = [4000, 4000, 8000, 8000, 16000, 16000];

/**
 * Compact insight card(s) for the dashboard. /insights/feed answers at
 * once with what it has. When that is nothing yet, or out of date, the
 * server writes new insights in the background and says `refreshing`;
 * the card then asks again a few times so they appear without a reload.
 * Caller refreshes by bumping `refreshKey`.
 */
export function InsightsFeedCard({ refreshKey = 0, limit = 3 }: Props) {
  // The fetched payload is tagged with the inputs it was fetched for, so
  // `loading` is DERIVED ("what I hold doesn't match what was asked for")
  // rather than set synchronously at the top of the effect. Setting it
  // there triggered a second render pass on every mount and dep change.
  const requestKey = `${refreshKey}:${limit}`;
  const [data, setData] = useState<{
    key: string;
    items: InsightResponse[];
    refreshing: boolean;
  } | null>(null);

  const loading = data?.key !== requestKey;
  const items = data?.key === requestKey ? data.items : [];
  const refreshing = data?.key === requestKey ? data.refreshing : false;

  useEffect(() => {
    let alive = true;
    let again: ReturnType<typeof setTimeout> | undefined;
    const ask = (asked: number) => {
      getInsightsFeed(limit)
        .then((res) => {
          if (!alive) return;
          const wait = res.refreshing ? ASK_AGAIN_AFTER_MS[asked] : undefined;
          setData({
            key: requestKey,
            items: res.items,
            // Out of tries: stop promising. What is shown stays shown.
            refreshing: wait !== undefined,
          });
          if (wait !== undefined) again = setTimeout(() => ask(asked + 1), wait);
        })
        .catch(() => {
          if (!alive) return;
          // A failed request still settles the card, or it would load
          // forever. A failed *repeat* keeps what is already on screen.
          setData((shown) =>
            shown?.key === requestKey
              ? { ...shown, refreshing: false }
              : { key: requestKey, items: [], refreshing: false },
          );
        });
    };
    ask(0);
    return () => {
      alive = false;
      clearTimeout(again);
    };
  }, [requestKey, limit]);

  // Nothing to show and nothing on its way: hide the section entirely
  // (dashboard stays clean).
  if (!loading && items.length === 0 && !refreshing) return null;

  return (
    <section data-testid="insights-feed" className="ui-panel flex h-full flex-col">
      <header className="ui-panel-header">
        <h2 className="ui-panel-title">Insights</h2>
        {refreshing && (
          <span data-testid="insights-feed-refreshing" className="ui-meta !text-[12px]">
            Refreshing…
          </span>
        )}
      </header>
      {loading ? (
        <p className="ui-meta px-4 py-4">Loading…</p>
      ) : items.length === 0 ? (
        <p data-testid="insights-feed-writing" className="ui-meta px-4 py-4">
          Looking at your spending. Your first insights will be here in a moment.
        </p>
      ) : (
        <ul className="ui-list">
          {items.map((i) => (
            <li key={i.id} data-testid="insight-feed-item" className="ui-row items-start">
              <span className="material-symbols-outlined mt-px text-[18px] text-on-surface-variant" aria-hidden>
                {ICON_FOR_TYPE[i.insight_type] ?? "lightbulb"}
              </span>
              <div className="min-w-0">
                <p className="truncate text-[14px] font-medium">{i.title}</p>
                <p className="ui-meta mt-0.5 leading-relaxed">{i.description}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
