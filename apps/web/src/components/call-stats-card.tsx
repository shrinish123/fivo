"use client";

import { getCallStats, type CallStatsResponse } from "@fivo/api";
import { useEffect, useState } from "react";

import { useUser } from "@/components/user-provider";
import { formatDuration } from "@/lib/calls";

/**
 * The last 30 days of calls in four numbers: picked up, length, items
 * saved per call, days logged. Opt-in: Settings → Call stats.
 */
export function CallStatsCard() {
  const { user } = useUser();
  const enabled = !!user?.call_stats_enabled;
  const [stats, setStats] = useState<CallStatsResponse | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    getCallStats()
      .then((s) => alive && setStats(s))
      .catch(() => alive && setStats(null));
    return () => {
      alive = false;
    };
  }, [enabled]);

  if (!enabled || !stats) return null;
  const { daily = 0, review = 0, reminder = 0 } = stats.by_kind;
  const kinds = [
    daily && `${daily} check-in${daily > 1 ? "s" : ""}`,
    review && `${review} review${review > 1 ? "s" : ""}`,
    reminder && `${reminder} reminder${reminder > 1 ? "s" : ""}`,
  ].filter(Boolean);

  return (
    <section data-testid="call-stats" className="ui-panel mb-6 overflow-hidden">
      <div className="ui-panel-header">
        <h2 className="ui-panel-title">Last {stats.days} days</h2>
        {kinds.length > 0 && <span className="ui-meta ui-num">{kinds.join(" · ")}</span>}
      </div>
      <div className="grid grid-cols-2 gap-px bg-outline-variant sm:grid-cols-4">
        <Stat
          label="Calls picked up"
          value={stats.answer_rate == null ? "—" : `${Math.round(stats.answer_rate * 100)}%`}
          note={`${stats.answered} of ${stats.calls}`}
          testId="call-stats-answer-rate"
        />
        <Stat
          label="Average call"
          value={stats.avg_seconds == null ? "—" : formatDuration(stats.avg_seconds)}
        />
        <Stat
          label="Saved per call"
          value={stats.items_per_call == null ? "—" : String(stats.items_per_call)}
          note={`${stats.items_logged} item${stats.items_logged === 1 ? "" : "s"} in all`}
        />
        <Stat
          label="Days logged"
          value={String(stats.days_logged)}
          note={`of ${stats.days}`}
        />
      </div>
    </section>
  );
}

function Stat({
  label,
  value,
  note,
  testId,
}: {
  label: string;
  value: string;
  note?: string;
  testId?: string;
}) {
  return (
    <div className="bg-surface-container px-4 py-3">
      <p className="ui-meta">{label}</p>
      <p data-testid={testId} className="ui-num text-[20px] font-semibold text-on-surface">
        {value}
      </p>
      {note && <p className="ui-meta ui-num">{note}</p>}
    </div>
  );
}
