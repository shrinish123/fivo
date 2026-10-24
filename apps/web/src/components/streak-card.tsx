"use client";

import { getStreak, type StreakResponse } from "@fivo/api";
import { useEffect, useState } from "react";

import { useUser } from "@/components/user-provider";

const DAY_STYLE: Record<StreakResponse["days"][number]["status"], string> = {
  done: "bg-primary border-primary",
  missed: "border-outline-variant",
  off: "border-dashed border-outline-variant opacity-50",
  today: "border-primary",
  before: "border-transparent bg-surface-container-high opacity-40",
};

const DAY_LABEL: Record<StreakResponse["days"][number]["status"], string> = {
  done: "logged",
  missed: "missed",
  off: "not a call day",
  today: "today, not logged yet",
  before: "before you joined",
};

/**
 * Days in a row with something logged, and the last two weeks as dots.
 * On by default; hidden when Settings → Streak is off.
 */
export function StreakCard({ refreshKey = 0 }: { refreshKey?: number }) {
  const { user } = useUser();
  const enabled = user ? (user.streaks_enabled ?? true) : false;
  const [streak, setStreak] = useState<StreakResponse | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    getStreak()
      .then((s) => alive && setStreak(s))
      .catch(() => alive && setStreak(null));
    return () => {
      alive = false;
    };
  }, [enabled, refreshKey]);

  if (!enabled || !streak) return null;
  const { current, best, today_done } = streak;

  return (
    <section data-testid="streak" className="ui-panel">
      <div className="ui-panel-header">
        <h2 className="ui-panel-title">Streak</h2>
        <span className="ui-chip ui-num">Best {best}</span>
      </div>
      <div className="flex flex-col gap-3 px-4 py-4">
        <p className="text-[14px] text-on-surface">
          <span data-testid="streak-current" className="ui-num text-[22px] font-semibold">
            {current}
          </span>{" "}
          day{current === 1 ? "" : "s"} in a row
        </p>
        <ol className="flex gap-1" aria-label="Last 14 days">
          {streak.days.map((d) => (
            <li
              key={d.date}
              title={`${d.date}: ${DAY_LABEL[d.status]}`}
              aria-label={`${d.date}: ${DAY_LABEL[d.status]}`}
              data-status={d.status}
              className={`h-3 min-w-0 flex-1 rounded-sm border ${DAY_STYLE[d.status]}`}
            />
          ))}
        </ol>
        <p className="ui-meta">
          {today_done
            ? "Today's logged. See you tomorrow."
            : current > 0
              ? "Log something today, or take today's call, to keep it going."
              : "Log something today to start one."}
        </p>
      </div>
    </section>
  );
}
