"use client";

import { getInsightsFeed, type InsightResponse } from "@fivo/api";
import { useEffect, useState } from "react";

import { useUser } from "./user-provider";

const ICON_FOR_TYPE: Record<string, string> = {
  spending_pattern: "trending_up",
  savings_opportunity: "savings",
  subscription_optimization: "subscriptions",
  budget_alert: "warning",
  trend_analysis: "insights",
  yield_opportunity: "monitoring",
};

/** How an insight reads at a glance: good news, something to watch, or
 *  plain information. It sets the colour of the icon tile and the figure. */
type Tone = "good" | "watch" | "info";

const TONE_COLOR: Record<Tone, string> = {
  good: "var(--color-primary)",
  watch: "var(--color-chart-spend)",
  info: "var(--color-on-surface-variant)",
};

function toneOf(i: InsightResponse): Tone {
  if (i.insight_type === "savings_opportunity" || i.insight_type === "yield_opportunity") return "good";
  // A budget alert about money left unused is good news, not a warning.
  if (i.insight_type === "budget_alert") return i.action_type === "reallocate" ? "good" : "watch";
  if (i.insight_type === "trend_analysis") return "info";
  return "watch";
}

function iconOf(i: InsightResponse, tone: Tone): string {
  if (i.insight_type === "budget_alert" && tone === "good") return "check_circle";
  return ICON_FOR_TYPE[i.insight_type] ?? "lightbulb";
}

const SYMBOL: Record<string, string> = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };

/** Amounts the way the rest of the app writes them: the writer of these
 *  says "INR 15000" or "INR15,000"; the page says "₹15,000". */
export function moneyInText(text: string): string {
  return text.replace(/\b(INR|USD|EUR|GBP|Rs\.?)\s?(\d[\d,]*(?:\.\d+)?)/g, (_, code: string, num: string) => {
    const symbol = SYMBOL[code.toUpperCase()] ?? "₹";
    const n = Number(num.replace(/,/g, ""));
    return Number.isFinite(n)
      ? `${symbol}${n.toLocaleString("en-US", n % 1 ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : {})}`
      : `${symbol}${num}`;
  });
}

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
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "INR";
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
            <InsightRow key={i.id} insight={i} currency={currency} />
          ))}
        </ul>
      )}
    </section>
  );
}

/** One insight: a tinted icon tile for its tone, the title with its key
 *  amount beside it, a bar when it is a share of spending, and the detail
 *  in two lines at most. Colour goes on the tile, the figure's backing and
 *  the bar; the words stay in the text colours. */
function InsightRow({ insight: i, currency }: { insight: InsightResponse; currency: string }) {
  const tone = toneOf(i);
  const color = TONE_COLOR[tone];
  const amount =
    i.impact_value != null && i.impact_value > 0
      ? `${SYMBOL[currency] ?? `${currency} `}${Math.round(i.impact_value).toLocaleString("en-US")}`
      : null;
  const share =
    i.insight_type === "spending_pattern" && i.impact_percentage != null && i.impact_percentage > 0 && i.impact_percentage <= 100
      ? i.impact_percentage
      : null;

  return (
    <li data-testid="insight-feed-item" data-tone={tone} className="flex items-start gap-3 px-4 py-3">
      <span
        className="grid size-9 shrink-0 place-items-center rounded-lg"
        style={{ background: `color-mix(in srgb, ${color} 16%, transparent)`, color }}
        aria-hidden
      >
        <span className="material-symbols-outlined text-[19px]">{iconOf(i, tone)}</span>
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-3">
          <p className="min-w-0 text-[14px] font-medium leading-snug text-on-surface">{i.title}</p>
          {amount && (
            <span
              data-testid="insight-amount"
              className="ui-num shrink-0 rounded-md px-1.5 py-0.5 text-[13px] font-semibold text-on-surface"
              style={{ background: `color-mix(in srgb, ${color} 14%, transparent)` }}
            >
              {amount}
            </span>
          )}
        </div>
        {share != null && (
          <div className="mt-2 flex items-center gap-2" data-testid="insight-share">
            <div className="h-1.5 flex-1 rounded-full bg-surface-container-high">
              <div className="h-full rounded-full" style={{ width: `${share}%`, background: color }} />
            </div>
            <span className="ui-meta ui-num shrink-0">
              {Math.round(share)}% of spending
            </span>
          </div>
        )}
        <p className="ui-meta mt-1 line-clamp-2 leading-relaxed">{moneyInText(i.description)}</p>
      </div>
    </li>
  );
}
