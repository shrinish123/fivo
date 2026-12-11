import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { violations } from "@/test/a11y";

vi.mock("@fivo/api", () => ({
  getDailySpend: vi.fn(),
  listTransactions: vi.fn(),
  getStreak: vi.fn(),
  listVoiceCalls: vi.fn(),
  ApiError: class ApiError extends Error {},
}));

// A real account with an evening call every day at 8:30 pm.
const USER = {
  timezone: "Asia/Kolkata",
  preferred_currency: "INR",
  is_demo: false,
  daily_call_enabled: true,
  daily_call_time: "20:30:00",
  daily_call_days: 127,
  streaks_enabled: true,
};
let user: Record<string, unknown> = USER;
vi.mock("@/components/user-provider", () => ({ useUser: () => ({ user }) }));

import {
  getDailySpend,
  getStreak,
  listTransactions,
  listVoiceCalls,
  type DailySpendResponse,
  type StreakResponse,
  type TransactionResponse,
  type VoiceCallResponse,
} from "@fivo/api";

import { TodayCard } from "./today-card";

// Thursday the 10th of a 31-day December: 65 today, 245 this month, of 20,000.
const DEC: DailySpendResponse = {
  month: "2026-12",
  today: "2026-12-10",
  spend: Array.from({ length: 31 }, (_, i) => (i === 2 ? 180 : i === 9 ? 65 : 0)),
  previous_month: "2026-11",
  previous_spend: Array.from({ length: 30 }, () => 0),
  logged: Array.from({ length: 31 }, () => false),
  budget: 20000,
  budget_starts_on: null,
  currency: "INR",
};

const spend = (id: string, merchant: string, amount: number, at: string, more: Partial<TransactionResponse> = {}) =>
  ({ id, merchant_name: merchant, amount, occurred_at: at, transaction_type: "expense", ...more }) as TransactionResponse;

// In India: chai at 9 am, lunch at 1:30 pm.
const CHAI = spend("a", "Chai", 25, "2026-12-10T03:30:00Z");
const LUNCH = spend("b", "Lunch", 40, "2026-12-10T08:00:00Z");

const STREAK: StreakResponse = {
  current: 4,
  best: 9,
  today_done: false,
  days: ["04", "05", "06", "07", "08", "09", "10"].map((d, i) => ({
    date: `2026-12-${d}`,
    status: i === 6 ? "today" : i > 2 ? "done" : "missed",
  })),
};

// A daily call that started at 8:40 pm and ran two minutes.
const SETTLED = {
  id: "call-1",
  kind: "daily",
  call_date: "2026-12-10",
  status: "completed",
  created_at: "2026-12-10T15:10:00Z",
  duration_seconds: 120,
  expense_count: 3,
} as VoiceCallResponse;

const AFTERNOON = "2026-12-10T10:30:00Z"; // 4 pm in India
const NIGHT = "2026-12-10T16:30:00Z"; // 10 pm in India

function show(
  nowUtc: string,
  { calls = [], spends = [CHAI, LUNCH], data = DEC }: { calls?: VoiceCallResponse[]; spends?: TransactionResponse[]; data?: DailySpendResponse } = {},
) {
  vi.setSystemTime(new Date(nowUtc));
  vi.mocked(getDailySpend).mockResolvedValue(data);
  vi.mocked(listTransactions).mockResolvedValue({
    groups: spends.length ? [{ date: "2026-12-10", label: "Today", transactions: spends }] : [],
    pagination: {},
  } as never);
  vi.mocked(getStreak).mockResolvedValue(STREAK);
  vi.mocked(listVoiceCalls).mockResolvedValue(calls);
  return render(<TodayCard refreshKey={0} />);
}

describe("TodayCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    user = USER;
    // Only the clock is faked: promises and timers run as usual.
    vi.useFakeTimers({ toFake: ["Date"] });
  });
  afterEach(() => vi.useRealTimers());

  it("leads with today's spend, what's left per day, and the streak", async () => {
    const { container } = show(AFTERNOON);
    expect(await screen.findByTestId("today-spent")).toHaveTextContent("₹65");
    // 19,755 left over the 22 days from today to the 31st.
    expect(screen.getByText("₹898 a day left for the next 22 days")).toBeInTheDocument();
    expect(await screen.findByText("days logged in a row")).toBeInTheDocument();
    expect(await violations(container)).toEqual([]);
  });

  it("asks for today's expenses by date, not a slice of the recent list", async () => {
    show(AFTERNOON);
    await screen.findByTestId("today-spent");
    expect(listTransactions).toHaveBeenCalledWith({
      date_from: "2026-12-10",
      date_to: "2026-12-10",
      transaction_type: "expense",
      per_page: 100,
      group_by: "date",
    });
  });

  it("drops each spend on the day at its time", async () => {
    show(AFTERNOON);
    expect(await screen.findByRole("button", { name: "Chai ₹25 at 9 am" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Lunch ₹40 at 1:30 pm" })).toBeInTheDocument();
    expect(screen.getByTestId("tonight-summary")).toHaveTextContent("2 spends today, by time of day.");
  });

  it("says the daily-spend request failed, in place of a skeleton that never ends", async () => {
    vi.setSystemTime(new Date(AFTERNOON));
    vi.mocked(getDailySpend).mockRejectedValue(new Error("down"));
    vi.mocked(listTransactions).mockResolvedValue({ groups: [], pagination: {} } as never);
    vi.mocked(getStreak).mockResolvedValue(STREAK);
    vi.mocked(listVoiceCalls).mockResolvedValue([]);
    render(<TodayCard refreshKey={0} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Network error");
    expect(screen.queryByTestId("today-spent")).not.toBeInTheDocument();
  });

  it("keeps the last figures when a refresh fails", async () => {
    const view = show(AFTERNOON);
    expect(await screen.findByTestId("today-spent")).toHaveTextContent("₹65");
    vi.mocked(getDailySpend).mockRejectedValue(new Error("down"));
    view.rerender(<TodayCard refreshKey={1} />);
    await vi.waitFor(() => expect(getDailySpend).toHaveBeenCalledTimes(2));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByTestId("today-spent")).toHaveTextContent("₹65");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("without a budget, leaves the per-day line out", async () => {
    show(AFTERNOON, { data: { ...DEC, budget: null } });
    expect(await screen.findByTestId("today-spent")).toHaveTextContent("₹65");
    expect(screen.queryByText(/a day left/)).not.toBeInTheDocument();
  });

  it("doesn't crash on a timezone the browser doesn't know", async () => {
    user = { ...USER, timezone: "Mars/Olympus_Mons" };
    show(AFTERNOON);
    expect(await screen.findByTestId("today-spent")).toHaveTextContent("₹65");
    expect(screen.getByTestId("tonight-status")).toBeInTheDocument();
  });

  describe("the streak", () => {
    it("tells a logged day from today by shape, not only colour", async () => {
      show(AFTERNOON);
      const dots = (await screen.findByTestId("today-streak")).querySelectorAll("[data-status]");
      expect(dots).toHaveLength(7);
      const done = dots[5] as HTMLElement;
      const today = dots[6] as HTMLElement;
      expect(done.dataset.status).toBe("done");
      expect(done.style.background).toContain("--color-budget-ok");
      // Today, not logged yet: a ring, no fill.
      expect(today.dataset.status).toBe("today");
      expect(today.style.background).toBe("");
      expect(today.style.boxShadow).toContain("inset");
    });

    it("is hidden, and not asked for, when Settings has it off", async () => {
      user = { ...USER, streaks_enabled: false };
      show(AFTERNOON);
      await screen.findByTestId("today-spent");
      await screen.findByRole("button", { name: "Chai ₹25 at 9 am" });
      expect(screen.queryByTestId("today-streak")).not.toBeInTheDocument();
      expect(getStreak).not.toHaveBeenCalled();
    });
  });

  describe("tonight's call", () => {
    it("before it, says when Fivo calls and rings the node", async () => {
      const { container } = show(AFTERNOON);
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Fivo calls at 8:30 pm");
      expect(screen.getByTestId("tonight-call").dataset.call).toBe("due");
      expect(container.querySelector(".voice-pulse")).not.toBeNull();
    });

    it("past its time with no call, says it hasn't happened", async () => {
      show(NIGHT);
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Tonight's call hasn't happened yet");
    });

    it("after it, says when it settled the day, with a tick and no ring", async () => {
      const { container } = show(NIGHT, { calls: [SETTLED] });
      await screen.findByRole("button", { name: "Chai ₹25 at 9 am" });
      expect(screen.getByTestId("tonight-status")).toHaveTextContent("Settled at 8:42 pm · 3 logged on the call");
      const node = screen.getByTestId("tonight-call");
      expect(node.dataset.call).toBe("settled");
      expect(node).toHaveTextContent("check");
      expect(container.querySelector(".voice-pulse")).toBeNull();
    });

    it("promises no call when daily calls are off", async () => {
      user = { ...USER, daily_call_enabled: false };
      show(AFTERNOON);
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("No call today");
      expect(screen.queryByTestId("tonight-call")).not.toBeInTheDocument();
      // The day's spends are still there.
      expect(await screen.findByRole("button", { name: "Chai ₹25 at 9 am" })).toBeInTheDocument();
    });

    it("promises no call on a day that isn't a call day", async () => {
      // Weekdays only (bits 0-4); the 12th is a Saturday.
      user = { ...USER, daily_call_days: 0b0011111 };
      show("2026-12-12T10:30:00Z", { data: { ...DEC, today: "2026-12-12" }, spends: [] });
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("No call today");
      expect(screen.queryByTestId("tonight-call")).not.toBeInTheDocument();
    });

    it("on a call day of a weekdays-only plan, the call is due", async () => {
      user = { ...USER, daily_call_days: 0b0011111 };
      show(AFTERNOON); // a Thursday
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Fivo calls at 8:30 pm");
    });

    it("in the demo, shows where the call would be without promising one", async () => {
      user = { ...USER, is_demo: true, daily_call_enabled: false, daily_call_time: null };
      const { container } = show(NIGHT);
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent(
        "Fivo would call at 8:30 pm · off in the demo",
      );
      expect(screen.getByTestId("tonight-call").dataset.call).toBe("demo");
      expect(container.querySelector(".voice-pulse")).toBeNull();
    });

    it("puts what was said on the call beside its node, not in a pile under it", async () => {
      // Saved during the call, so stamped with the call's minutes, not the day's.
      const said = [
        spend("c", "Auto", 80, "2026-12-10T15:11:00Z", { voice_call_id: "call-1" }),
        spend("d", "Dinner", 150, "2026-12-10T15:11:30Z", { voice_call_id: "call-1" }),
      ];
      const { container } = show(NIGHT, { calls: [SETTLED], spends: [CHAI, ...said] });
      expect(await screen.findByRole("button", { name: "Auto ₹80, logged on the call" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Dinner ₹150, logged on the call" })).toBeInTheDocument();
      expect(screen.getAllByTestId("tonight-spend-on-call")).toHaveLength(2);
      // Chai keeps its own time.
      expect(screen.getAllByTestId("tonight-spend")).toHaveLength(1);
      expect(screen.getByRole("button", { name: "Chai ₹25 at 9 am" })).toBeInTheDocument();
      expect(screen.getByTestId("tonight-summary")).toHaveTextContent("3 spends today, by time of day.");
      expect(await violations(container)).toEqual([]);
    });

    it("a spend from a call that carries its own time of day stays at that time", async () => {
      const lunch = spend("e", "Lunch", 150, "2026-12-10T08:00:00Z", { voice_call_id: "call-1" });
      show(NIGHT, { calls: [SETTLED], spends: [lunch] });
      expect(await screen.findByRole("button", { name: "Lunch ₹150 at 1:30 pm" })).toBeInTheDocument();
      expect(screen.queryByTestId("tonight-spend-on-call")).not.toBeInTheDocument();
    });
  });
});
