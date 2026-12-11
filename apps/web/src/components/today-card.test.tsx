import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { violations } from "@/test/a11y";

vi.mock("@fivo/api", () => ({
  getDailySpend: vi.fn(),
  getRecentTransactions: vi.fn(),
  getStreak: vi.fn(),
  listVoiceCalls: vi.fn(),
}));
vi.mock("@/components/user-provider", () => ({
  useUser: () => ({
    user: { timezone: "Asia/Kolkata", preferred_currency: "INR", daily_call_time: "20:30" },
  }),
}));

import {
  getDailySpend,
  getRecentTransactions,
  getStreak,
  listVoiceCalls,
  type DailySpendResponse,
  type StreakResponse,
  type TransactionResponse,
  type VoiceCallResponse,
} from "@fivo/api";

import { TodayCard } from "./today-card";

// The 10th of a 31-day December: 65 today, 245 this month, of 20,000.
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

const spend = (id: string, merchant: string, amount: number, at: string, type = "expense") =>
  ({ id, merchant_name: merchant, amount, occurred_at: at, transaction_type: type }) as TransactionResponse;

// In India: chai at 9 am, lunch at 1:30 pm; yesterday's and income don't count.
const TODAYS = [
  spend("a", "Chai", 25, "2026-12-10T03:30:00Z"),
  spend("b", "Lunch", 40, "2026-12-10T08:00:00Z"),
  spend("c", "Dinner", 300, "2026-12-09T15:00:00Z"),
  spend("d", "Salary", 65000, "2026-12-10T04:00:00Z", "income"),
];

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

function show(nowUtc: string, calls: VoiceCallResponse[] = [], data: DailySpendResponse = DEC) {
  vi.setSystemTime(new Date(nowUtc));
  vi.mocked(getDailySpend).mockResolvedValue(data);
  vi.mocked(getRecentTransactions).mockResolvedValue(TODAYS);
  vi.mocked(getStreak).mockResolvedValue(STREAK);
  vi.mocked(listVoiceCalls).mockResolvedValue(calls);
  return render(<TodayCard refreshKey={0} />);
}

describe("TodayCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // Only the clock is faked: promises and timers run as usual.
    vi.useFakeTimers({ toFake: ["Date"] });
  });
  afterEach(() => vi.useRealTimers());

  it("leads with today's spend, what's left per day, and the streak", async () => {
    const { container } = show("2026-12-10T10:30:00Z"); // 4 pm in India
    expect(await screen.findByTestId("today-spent")).toHaveTextContent("₹65");
    // 19,755 left over the 22 days from today to the 31st.
    expect(screen.getByText("₹898 a day left for the next 22 days")).toBeInTheDocument();
    expect(await screen.findByText("days logged in a row")).toBeInTheDocument();
    expect(await violations(container)).toEqual([]);
  });

  it("drops today's spends on the day at their time, and nothing else", async () => {
    show("2026-12-10T10:30:00Z");
    expect(await screen.findByRole("button", { name: "Chai ₹25 at 9 am" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Lunch ₹40 at 1:30 pm" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Dinner|Salary/ })).not.toBeInTheDocument();
    expect(screen.getByTestId("tonight-summary")).toHaveTextContent("2 spends today, by time of day.");
  });

  it("before the call, says when Fivo calls and rings the call's node", async () => {
    const { container } = show("2026-12-10T10:30:00Z");
    expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Fivo calls at 8:30 pm");
    expect(container.querySelector(".voice-pulse")).not.toBeNull();
  });

  it("past the call time with no call, says it hasn't happened", async () => {
    show("2026-12-10T16:30:00Z"); // 10 pm in India
    expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Tonight's call hasn't happened yet");
  });

  it("after the call, says when it settled the day and stops ringing", async () => {
    const { container } = show("2026-12-10T16:30:00Z", [SETTLED]);
    await screen.findByRole("button", { name: "Chai ₹25 at 9 am" });
    expect(screen.getByTestId("tonight-status")).toHaveTextContent("Settled at 8:42 pm · 3 logged on the call");
    expect(container.querySelector(".voice-pulse")).toBeNull();
  });

  it("without a budget, leaves the per-day line out", async () => {
    show("2026-12-10T10:30:00Z", [], { ...DEC, budget: null });
    expect(await screen.findByTestId("today-spent")).toHaveTextContent("₹65");
    expect(screen.queryByText(/a day left/)).not.toBeInTheDocument();
  });
});
