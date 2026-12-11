import { act, fireEvent, render, screen } from "@testing-library/react";
import { useCallback, useState } from "react";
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

// The evening call: started at 8:40 pm and ran two minutes.
const SETTLED = {
  id: "call-1",
  kind: "daily",
  trigger: "scheduled",
  call_date: "2026-12-10",
  status: "completed",
  created_at: "2026-12-10T15:10:00Z",
  duration_seconds: 120,
  expense_count: 3,
} as VoiceCallResponse;

const AFTERNOON = "2026-12-10T10:30:00Z"; // 4 pm in India
const NIGHT = "2026-12-10T16:30:00Z"; // 10 pm in India
const LATE = "2026-12-10T18:00:00Z"; // 11:30 pm in India, past the two hours Fivo keeps ringing

/** Home, as far as the card is concerned: a refresh key the card can ask to bump. */
function Host() {
  const [key, setKey] = useState(0);
  const refreshAll = useCallback(() => setKey((k) => k + 1), []);
  return <TodayCard refreshKey={key} onStale={refreshAll} />;
}

function show(
  nowUtc: string,
  { calls = [], spends = [CHAI, LUNCH], data = DEC, bare = false }: { calls?: VoiceCallResponse[]; spends?: TransactionResponse[]; data?: DailySpendResponse; bare?: boolean } = {},
) {
  vi.setSystemTime(new Date(nowUtc));
  vi.mocked(getDailySpend).mockResolvedValue(data);
  vi.mocked(listTransactions).mockResolvedValue({
    groups: spends.length ? [{ date: "2026-12-10", label: "Today", transactions: spends }] : [],
    pagination: {},
  } as never);
  vi.mocked(getStreak).mockResolvedValue(STREAK);
  vi.mocked(listVoiceCalls).mockResolvedValue(calls);
  return render(bare ? <TodayCard refreshKey={0} /> : <Host />);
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
      status: "completed",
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

  it("leaves out a purchase spread over months: today counts only its share", async () => {
    const laptop = spend("l", "Laptop", 60000, "2026-12-10T06:00:00Z", { distribution: { months: 12 } } as never);
    show(AFTERNOON, { spends: [CHAI, laptop] });
    expect(await screen.findByRole("button", { name: "Chai ₹25 at 9 am" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Laptop/ })).not.toBeInTheDocument();
    expect(screen.getByTestId("tonight-summary")).toHaveTextContent("1 spend today, by time of day.");
  });

  it("keeps a label inside the strip, and drops one that would run into a bigger one's", async () => {
    const late = spend("s", "Swiggy Instamart", 1240, "2026-12-10T17:10:00Z"); // 10:40 pm
    const lunch = spend("n", "Lunch", 150, "2026-12-10T08:00:00Z"); // 1:30 pm
    const coffee = spend("k", "Coffee", 90, "2026-12-10T08:30:00Z"); // 2 pm, half an hour on
    show(LATE, { spends: [late, lunch, coffee] });
    await screen.findByRole("button", { name: "Swiggy Instamart ₹1,240 at 10:40 pm" });
    const labels = screen.getAllByTestId("tonight-label");
    expect(labels.map((l) => l.textContent)).toEqual(["Lunch ₹150", "Swiggy Instamart ₹1,240"]);
    // Lunch sits centred on its dot; the late one is pushed left, back inside the strip.
    expect(labels[0].style.transform).toContain("calc(-50% + 0px)");
    expect(labels[1].style.transform).toMatch(/calc\(-50% \+ -\d+px\)/);
    // Coffee still has its dot and its name for assistive tech.
    const coffeeDot = screen.getByRole("button", { name: "Coffee ₹90 at 2 pm" });

    // Hovering it shows its label, and lunch's steps aside instead of printing under it.
    fireEvent.mouseEnter(coffeeDot);
    expect(screen.getAllByTestId("tonight-label").map((l) => l.textContent)).toEqual([
      "Coffee ₹90",
      "Swiggy Instamart ₹1,240",
    ]);
    fireEvent.mouseLeave(coffeeDot);
    expect(screen.getAllByTestId("tonight-label").map((l) => l.textContent)).toEqual([
      "Lunch ₹150",
      "Swiggy Instamart ₹1,240",
    ]);
  });

  it("past midnight, moves to the new day as a whole", async () => {
    vi.useRealTimers();
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    show("2026-12-10T18:29:30Z"); // 11:59:30 pm on the 10th in India
    expect(await screen.findByTestId("today-spent")).toHaveTextContent("₹65");
    const before = {
      daily: vi.mocked(getDailySpend).mock.calls.length,
      streak: vi.mocked(getStreak).mock.calls.length,
      calls: vi.mocked(listVoiceCalls).mock.calls.length,
    };
    // The 11th: nothing spent yet.
    vi.mocked(getDailySpend).mockResolvedValue({ ...DEC, today: "2026-12-11" });
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    expect(await screen.findByText("₹0")).toBeInTheDocument();
    expect(vi.mocked(getDailySpend).mock.calls.length).toBeGreaterThan(before.daily);
    expect(vi.mocked(getStreak).mock.calls.length).toBeGreaterThan(before.streak);
    expect(vi.mocked(listVoiceCalls).mock.calls.length).toBeGreaterThan(before.calls);
    expect(listTransactions).toHaveBeenLastCalledWith(expect.objectContaining({ date_from: "2026-12-11" }));
  });

  it("if the new day's figures can't be fetched, stays wholly on yesterday and asks again", async () => {
    vi.useRealTimers();
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    show("2026-12-10T18:29:30Z"); // 11:59:30 pm on the 10th in India
    expect(await screen.findByRole("button", { name: "Chai ₹25 at 9 am" })).toBeInTheDocument();

    // Midnight passes with the network down.
    vi.mocked(getDailySpend).mockRejectedValue(new Error("down"));
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    // Headline and strip are both still the 10th: no empty strip under yesterday's total.
    expect(screen.getByTestId("today-spent")).toHaveTextContent("₹65");
    expect(screen.getByRole("button", { name: "Chai ₹25 at 9 am" })).toBeInTheDocument();
    expect(listTransactions).toHaveBeenLastCalledWith(expect.objectContaining({ date_from: "2026-12-10" }));

    // The network is back: the next try brings the 11th.
    vi.mocked(getDailySpend).mockResolvedValue({ ...DEC, today: "2026-12-11" });
    vi.mocked(listTransactions).mockResolvedValue({ groups: [], pagination: {} } as never);
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    expect(await screen.findByText("₹0")).toBeInTheDocument();
    expect(listTransactions).toHaveBeenLastCalledWith(expect.objectContaining({ date_from: "2026-12-11" }));
  });

  it("asks nothing while the tab is hidden, and catches up when it comes back", async () => {
    vi.useRealTimers();
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    const ringing = { ...SETTLED, status: "in-progress", duration_seconds: null } as VoiceCallResponse;
    show(NIGHT, { calls: [ringing] });
    expect(await screen.findByText("Fivo is calling now")).toBeInTheDocument();
    const asked = vi.mocked(listVoiceCalls).mock.calls.length;

    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    expect(vi.mocked(listVoiceCalls).mock.calls.length).toBe(asked);

    visibility.mockReturnValue("visible");
    vi.mocked(listVoiceCalls).mockResolvedValue([SETTLED]);
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(await screen.findByText("Settled at 8:42 pm · 3 logged on the call")).toBeInTheDocument();
    visibility.mockRestore();
  });

  it("on the 1st, says how much of today is a share of purchases spread over months", async () => {
    // Nothing spent yet on 1 December; a laptop bought in November is spread over the year.
    const first = { ...DEC, today: "2026-12-01", spend: Array.from({ length: 31 }, (_, i) => (i === 0 ? 5000 : 0)) };
    show("2026-12-01T03:00:00Z", { data: first, spends: [] });
    expect(await screen.findByTestId("today-spent")).toHaveTextContent("₹5,000");
    expect(await screen.findByTestId("today-spread")).toHaveTextContent(
      "Today includes ₹5,000 for purchases spread over months",
    );
  });

  it("keeps that line through a refresh, and doesn't recount it from a failed one", async () => {
    const first = { ...DEC, today: "2026-12-01", spend: Array.from({ length: 31 }, (_, i) => (i === 0 ? 5000 : 0)) };
    const view = show("2026-12-01T03:00:00Z", { data: first, spends: [], bare: true });
    expect(await screen.findByTestId("today-spread")).toHaveTextContent("₹5,000");

    // A refresh: a ₹250 spend is in the headline, but the list request fails.
    vi.mocked(getDailySpend).mockResolvedValue({ ...first, spend: first.spend.map((v, i) => (i === 0 ? 5250 : v)) });
    vi.mocked(listTransactions).mockRejectedValue(new Error("down"));
    view.rerender(<TodayCard refreshKey={1} />);
    expect(screen.getByTestId("today-spread")).toHaveTextContent("₹5,000"); // still there while it loads
    expect(await screen.findByText("₹5,250")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 20));
    // Not "₹5,250": the ₹250 lunch is not a spread purchase.
    expect(screen.getByTestId("today-spread")).toHaveTextContent("₹5,000");
  });

  it("doesn't call a mid-month spend a spread purchase when the list fails to refresh", async () => {
    const view = show(AFTERNOON, { bare: true }); // the 10th
    await screen.findByRole("button", { name: "Chai ₹25 at 9 am" });
    vi.mocked(getDailySpend).mockResolvedValue({ ...DEC, spend: DEC.spend.map((v, i) => (i === 9 ? 315 : v)) });
    vi.mocked(listTransactions).mockRejectedValue(new Error("down"));
    view.rerender(<TodayCard refreshKey={1} />);
    expect(await screen.findByText("₹315")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByTestId("today-spread")).not.toBeInTheDocument();
  });

  it("doesn't call the spends past the list's 100 rows a spread purchase", async () => {
    const first = { ...DEC, today: "2026-12-01", spend: Array.from({ length: 31 }, (_, i) => (i === 0 ? 13000 : 0)) };
    vi.setSystemTime(new Date("2026-12-01T03:00:00Z"));
    vi.mocked(getDailySpend).mockResolvedValue(first);
    // 130 spends today; the list holds the first page only.
    vi.mocked(listTransactions).mockResolvedValue({
      groups: [{ date: "2026-12-01", label: "Today", transactions: [spend("p", "Tea", 100, "2026-12-01T02:00:00Z")] }],
      pagination: { page: 1, per_page: 100, total_items: 130, total_pages: 2 },
    } as never);
    vi.mocked(getStreak).mockResolvedValue(STREAK);
    vi.mocked(listVoiceCalls).mockResolvedValue([]);
    render(<TodayCard refreshKey={0} />);
    expect(await screen.findByRole("button", { name: "Tea ₹100 at 7:30 am" })).toBeInTheDocument();
    expect(screen.queryByTestId("today-spread")).not.toBeInTheDocument();
  });

  it("at the turn of the month, doesn't read the last day's list as the 1st's", async () => {
    vi.useRealTimers();
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    const nov: DailySpendResponse = {
      ...DEC,
      month: "2026-11",
      today: "2026-11-30",
      spend: Array.from({ length: 30 }, (_, i) => (i === 29 ? 65 : 0)),
    };
    const tea = spend("t", "Tea", 65, "2026-11-30T04:00:00Z");
    show("2026-11-30T18:29:30Z", { data: nov, spends: [tea] }); // 11:59:30 pm on 30 November
    expect(await screen.findByRole("button", { name: "Tea ₹65 at 9:30 am" })).toBeInTheDocument();

    // 1 December: a ₹5,000 spread share and a ₹250 lunch are in the headline;
    // the new day's list can't be fetched.
    vi.mocked(getDailySpend).mockResolvedValue({
      ...DEC,
      today: "2026-12-01",
      spend: Array.from({ length: 31 }, (_, i) => (i === 0 ? 5250 : 0)),
    });
    vi.mocked(listTransactions).mockRejectedValue(new Error("down"));
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    expect(await screen.findByText("₹5,250")).toBeInTheDocument();
    await act(async () => {
      await Promise.resolve();
    });
    // Nothing is claimed from yesterday's list: no line, and no dots from the 30th.
    expect(screen.queryByTestId("today-spread")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Tea/ })).not.toBeInTheDocument();
  });

  it("says nothing about spread purchases on an ordinary day", async () => {
    show(AFTERNOON); // chai 25 + lunch 40 = the 65 in the headline
    await screen.findByRole("button", { name: "Chai ₹25 at 9 am" });
    expect(screen.queryByTestId("today-spread")).not.toBeInTheDocument();
  });

  it("draws spends saved in the same minute as one mark that names them all", async () => {
    // Said to the agent in one sentence at 7:05 pm.
    const auto = spend("x", "Auto", 80, "2026-12-10T13:35:00Z");
    const dinner = spend("y", "Dinner", 150, "2026-12-10T13:35:20Z");
    show(NIGHT, { spends: [CHAI, auto, dinner] });
    expect(
      await screen.findByRole("button", { name: "2 spends, ₹230, at 7:05 pm: Auto ₹80, Dinner ₹150" }),
    ).toBeInTheDocument();
    expect(screen.getAllByTestId("tonight-spend")).toHaveLength(2);
    expect(screen.getAllByTestId("tonight-label").map((l) => l.textContent)).toEqual(["Chai ₹25", "2 spends ₹230"]);
    expect(screen.getByTestId("tonight-summary")).toHaveTextContent("3 spends today, by time of day.");
  });

  it("moves with the clock without a reload", async () => {
    // The intervals too, this time (a second useFakeTimers alone changes nothing).
    vi.useRealTimers();
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    show("2026-12-10T14:59:00Z"); // 8:29 pm in India
    expect(await screen.findByText("Fivo calls at 8:30 pm")).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(2 * 60_000);
    });
    expect(screen.getByTestId("tonight-status")).toHaveTextContent("Tonight's call hasn't happened yet");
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
    const view = show(AFTERNOON, { bare: true });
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

    it("past the two hours Fivo keeps ringing, stops promising a call", async () => {
      const { container } = show(LATE);
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Tonight's call didn't happen");
      expect(container.querySelector(".voice-pulse")).toBeNull();
    });

    it("says a call Fivo placed was missed, without ringing on", async () => {
      const missed = { ...SETTLED, id: "call-2", status: "no-answer", trigger: "scheduled", duration_seconds: null, expense_count: 0 } as VoiceCallResponse;
      const { container } = show(NIGHT, { calls: [missed] });
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Missed tonight's call");
      expect(screen.getByTestId("tonight-call").dataset.call).toBe("missed");
      expect(container.querySelector(".voice-pulse")).toBeNull();
    });

    it("a failed 'Call me now' is not a missed evening call", async () => {
      const manual = { ...SETTLED, id: "call-3", status: "failed", trigger: "manual", duration_seconds: null } as VoiceCallResponse;
      show(AFTERNOON, { calls: [manual] });
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Fivo calls at 8:30 pm");
    });

    it("says so while the call is ringing or on the line", async () => {
      const ringing = { ...SETTLED, id: "call-4", status: "in-progress", trigger: "scheduled", duration_seconds: null } as VoiceCallResponse;
      const { container } = show(NIGHT, { calls: [ringing] });
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Fivo is calling now");
      expect(container.querySelector(".voice-pulse")).not.toBeNull();
    });

    it("says nothing about a call until today's calls are known, or when they can't be read", async () => {
      vi.setSystemTime(new Date(LATE));
      vi.mocked(getDailySpend).mockResolvedValue(DEC);
      vi.mocked(listTransactions).mockResolvedValue({ groups: [], pagination: {} } as never);
      vi.mocked(getStreak).mockResolvedValue(STREAK);
      let fail: (e: Error) => void = () => {};
      vi.mocked(listVoiceCalls).mockReturnValue(new Promise((_, reject) => (fail = reject)));
      const { container } = render(<TodayCard refreshKey={0} />);
      // The spend figure is up; the calls request is still out.
      expect(await screen.findByTestId("today-spent")).toHaveTextContent("₹65");
      expect(screen.getByTestId("tonight-status")).toHaveTextContent("");
      expect(screen.queryByTestId("tonight-call")).not.toBeInTheDocument();

      await act(async () => fail(new Error("down")));
      expect(screen.getByTestId("tonight-status")).toHaveTextContent("Couldn't check tonight's call");
      expect(screen.queryByTestId("tonight-call")).not.toBeInTheDocument();
      expect(container.querySelector(".voice-pulse")).toBeNull();
    });

    it("a browser call in the morning doesn't settle the day: the evening call is still due", async () => {
      const morning = { ...SETTLED, id: "call-0", trigger: "web", created_at: "2026-12-10T04:30:00Z", expense_count: 1 } as VoiceCallResponse;
      const said = spend("m", "Breakfast", 60, "2026-12-10T04:31:00Z", { voice_call_id: "call-0" });
      show(AFTERNOON, { calls: [morning], spends: [said, LUNCH] });
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Fivo calls at 8:30 pm");
      expect(screen.getByTestId("tonight-call").dataset.call).toBe("due");
      // What was said on it is still named, off the line.
      expect(await screen.findByTestId("tonight-on-call")).toHaveTextContent("Logged on the call: Breakfast ₹60");
      expect(screen.getAllByTestId("tonight-spend")).toHaveLength(1);
    });

    it("a browser call that never connected is not Fivo calling", async () => {
      const stuck = { ...SETTLED, id: "call-w", trigger: "web", status: "pending", duration_seconds: null } as VoiceCallResponse;
      const { container } = show(AFTERNOON, { calls: [stuck] });
      expect(await screen.findByText("Fivo calls at 8:30 pm")).toBeInTheDocument();
      expect(screen.queryByText("Fivo is calling now")).not.toBeInTheDocument();
      expect(container.querySelector(".voice-pulse")).not.toBeNull(); // the due call's own ring
    });

    it("watches a browser call that just ended until it is reported finished, then settles", async () => {
      vi.useRealTimers();
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      user = { ...USER, is_demo: true, daily_call_enabled: false, daily_call_time: null };
      // Started two minutes ago in the browser; the server hasn't heard that it ended.
      const open = { ...SETTLED, id: "call-w", trigger: "web", status: "in-progress", created_at: "2026-12-10T16:28:00Z", duration_seconds: null } as VoiceCallResponse;
      show(NIGHT, { calls: [open] });
      expect(await screen.findByText("Fivo would call at 8:30 pm · off in the demo")).toBeInTheDocument();

      vi.mocked(listVoiceCalls).mockResolvedValue([{ ...open, status: "completed", duration_seconds: 120, expense_count: 2 }]);
      await act(async () => {
        vi.advanceTimersByTime(15_000);
      });
      expect(await screen.findByText("Settled at 10 pm · 2 logged on the call")).toBeInTheDocument();
    });

    it("stops watching a browser call that never connected", async () => {
      vi.useRealTimers();
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      // Still "pending" 25 minutes after it was started.
      const stuck = { ...SETTLED, id: "call-w", trigger: "web", status: "pending", created_at: "2026-12-10T10:05:00Z", duration_seconds: null } as VoiceCallResponse;
      user = { ...USER, daily_call_enabled: false };
      show(AFTERNOON, { calls: [stuck] });
      expect(await screen.findByText("No call today")).toBeInTheDocument();
      const asked = vi.mocked(listVoiceCalls).mock.calls.length;
      await act(async () => {
        vi.advanceTimersByTime(60_000);
      });
      expect(vi.mocked(listVoiceCalls).mock.calls.length).toBe(asked);
    });

    it("the evening call ringing outranks an earlier finished call", async () => {
      const morning = { ...SETTLED, id: "call-0", trigger: "web", created_at: "2026-12-10T04:30:00Z" } as VoiceCallResponse;
      const ringing = { ...SETTLED, id: "call-4", status: "ringing", duration_seconds: null } as VoiceCallResponse;
      show(NIGHT, { calls: [morning, ringing] });
      expect(await screen.findByTestId("tonight-status")).toHaveTextContent("Fivo is calling now");
    });

    it("names the spends of every finished call today, not only the newest", async () => {
      const again = { ...SETTLED, id: "call-9", trigger: "manual", created_at: "2026-12-10T16:00:00Z", duration_seconds: 60, expense_count: 1 } as VoiceCallResponse;
      const said = [
        spend("c", "Auto", 80, "2026-12-10T15:11:00Z", { voice_call_id: "call-1" }),
        spend("d", "Dinner", 150, "2026-12-10T15:11:30Z", { voice_call_id: "call-1" }),
        spend("e", "Paan", 20, "2026-12-10T16:00:30Z", { voice_call_id: "call-9" }),
      ];
      show(NIGHT, { calls: [SETTLED, again], spends: said });
      expect(await screen.findByTestId("tonight-on-call")).toHaveTextContent(
        "Logged on the call: Auto ₹80, Dinner ₹150, Paan ₹20",
      );
      expect(screen.queryByTestId("tonight-spend")).not.toBeInTheDocument();
      // The newest finished call is the one the status names.
      expect(screen.getByTestId("tonight-status")).toHaveTextContent("Settled at 9:31 pm · 1 logged on the call");
    });

    it("keeps asking while a call is on, and settles without a reload", async () => {
      // The intervals too, this time (a second useFakeTimers alone changes nothing).
      vi.useRealTimers();
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      const ringing = { ...SETTLED, status: "in-progress", duration_seconds: null } as VoiceCallResponse;
      show(NIGHT, { calls: [ringing] });
      expect(await screen.findByText("Fivo is calling now")).toBeInTheDocument();

      vi.mocked(listVoiceCalls).mockResolvedValue([SETTLED]);
      await act(async () => {
        vi.advanceTimersByTime(15_000);
      });
      expect(await screen.findByText("Settled at 8:42 pm · 3 logged on the call")).toBeInTheDocument();
      // The streak is asked again too: the call is what makes today count.
      expect(vi.mocked(getStreak).mock.calls.length).toBeGreaterThan(1);
    });

    it("after a missed call, keeps looking while Fivo may ring again", async () => {
      vi.useRealTimers();
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      user = { ...USER, call_retry_enabled: true, call_retry_minutes: 30 };
      const missed = { ...SETTLED, id: "call-2", status: "no-answer", duration_seconds: null, expense_count: 0 } as VoiceCallResponse;
      show("2026-12-10T15:20:00Z", { calls: [missed] }); // 8:50 pm, ten minutes after the miss
      expect(await screen.findByText("Missed tonight's call")).toBeInTheDocument();

      // The retry rings and is answered.
      const retry = { ...SETTLED, id: "call-3", trigger: "retry", created_at: "2026-12-10T15:30:00Z", expense_count: 2 } as VoiceCallResponse;
      vi.mocked(listVoiceCalls).mockResolvedValue([retry, missed]);
      await act(async () => {
        vi.advanceTimersByTime(60_000);
      });
      expect(await screen.findByText("Settled at 9:02 pm · 2 logged on the call")).toBeInTheDocument();
    });

    it.each([
      ["ringing again is off", { call_retry_enabled: false }, "no-answer", "2026-12-10T15:20:00Z"],
      ["the call failed in a way Fivo doesn't retry", { call_retry_enabled: true }, "error", "2026-12-10T15:20:00Z"],
      ["daily calls were turned off after the miss", { call_retry_enabled: true, daily_call_enabled: false }, "no-answer", "2026-12-10T15:20:00Z"],
      // 30 minutes chosen (plus the margin for when the scheduler counts from), and it is now 50 minutes after the miss.
      ["the minutes for ringing again have passed", { call_retry_enabled: true, call_retry_minutes: 30 }, "no-answer", "2026-12-10T16:00:00Z"],
    ])("after a missed call, stops asking when %s", async (_why, settings, status, nowUtc) => {
      vi.useRealTimers();
      vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
      user = { ...USER, ...settings };
      const missed = { ...SETTLED, id: "call-2", status, duration_seconds: null } as VoiceCallResponse;
      show(nowUtc, { calls: [missed] });
      expect(await screen.findByText("Missed tonight's call")).toBeInTheDocument();
      const asked = vi.mocked(listVoiceCalls).mock.calls.length;
      await act(async () => {
        vi.advanceTimersByTime(3 * 60_000);
      });
      expect(vi.mocked(listVoiceCalls).mock.calls.length).toBe(asked);
    });

    it("names what was said on the call under the strip, not on the day's line", async () => {
      // Saved during the call, so stamped with the call's minutes, not the day's.
      const said = [
        spend("c", "Auto", 80, "2026-12-10T15:11:00Z", { voice_call_id: "call-1" }),
        spend("d", "Dinner", 150, "2026-12-10T15:11:30Z", { voice_call_id: "call-1" }),
      ];
      const { container } = show(NIGHT, { calls: [SETTLED], spends: [CHAI, ...said] });
      expect(await screen.findByTestId("tonight-on-call")).toHaveTextContent("Logged on the call: Auto ₹80, Dinner ₹150");
      // Only chai, which has its own time, is on the line.
      expect(screen.getAllByTestId("tonight-spend")).toHaveLength(1);
      expect(screen.getByRole("button", { name: "Chai ₹25 at 9 am" })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Auto|Dinner/ })).not.toBeInTheDocument();
      expect(screen.getByTestId("tonight-summary")).toHaveTextContent("1 spend today, by time of day.");
      expect(await violations(container)).toEqual([]);
    });

    it("past four on the call, counts the rest", async () => {
      const said = ["Auto", "Dinner", "Chai", "Milk", "Paan", "Bus"].map((m, i) =>
        spend(`s${i}`, m, 10 + i, "2026-12-10T15:11:00Z", { voice_call_id: "call-1" }),
      );
      show(NIGHT, { calls: [SETTLED], spends: said });
      expect(await screen.findByTestId("tonight-on-call")).toHaveTextContent(
        "Logged on the call: Auto ₹10, Dinner ₹11, Chai ₹12, Milk ₹13 and 2 more",
      );
      expect(screen.queryByTestId("tonight-summary")).not.toBeInTheDocument();
    });

    it("a spend from a call that carries its own time of day stays at that time", async () => {
      const lunch = spend("e", "Lunch", 150, "2026-12-10T08:00:00Z", { voice_call_id: "call-1" });
      show(NIGHT, { calls: [SETTLED], spends: [lunch] });
      expect(await screen.findByRole("button", { name: "Lunch ₹150 at 1:30 pm" })).toBeInTheDocument();
      expect(screen.queryByTestId("tonight-on-call")).not.toBeInTheDocument();
    });
  });
});
