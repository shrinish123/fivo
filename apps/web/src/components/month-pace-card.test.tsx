import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { violations } from "@/test/a11y";

vi.mock("@fivo/api", () => ({ getDailySpend: vi.fn() }));

import { getDailySpend, type DailySpendResponse } from "@fivo/api";

import { MonthPaceCard } from "./month-pace-card";

// Ten days into December: 2,000 a day, nothing on the 4th; November spent
// 2,500 a day. Budget 30,000, so today's pace is 30,000 x 10/31 = 9,677.
const DEC: DailySpendResponse = {
  month: "2026-12",
  today: "2026-12-10",
  spend: Array.from({ length: 31 }, (_, i) => (i < 10 && i !== 3 ? 2000 : 0)),
  previous_month: "2026-11",
  previous_spend: Array.from({ length: 30 }, () => 2500),
  logged: Array.from({ length: 31 }, (_, i) => i < 10 && i !== 3),
  budget: 30000,
};

function show(data: DailySpendResponse) {
  vi.mocked(getDailySpend).mockResolvedValue(data);
  return render(
    <MonthPaceCard refreshKey={0} currency="INR" balance={83272} accounts={1} income={65000} />,
  );
}

describe("MonthPaceCard", () => {
  beforeEach(() => vi.clearAllMocks());

  it("says what's spent, what's left and the pace, in words", async () => {
    const { container } = show(DEC);
    expect(await screen.findByTestId("month-spent")).toHaveTextContent("₹18,000");
    expect(screen.getByText("₹12,000 left of ₹30,000")).toBeInTheDocument();
    // 18,000 spent against a pace of 9,677: 8,323 above, 21 days to go.
    expect(screen.getByText("₹8,323 above your budget's pace · 21 days to go")).toBeInTheDocument();
    expect(screen.getByTestId("month-vs-last")).toHaveTextContent(
      "₹7,000 less than by this day last month",
    );
    expect(screen.getByText("₹83,272")).toBeInTheDocument();
    expect(await violations(container)).toEqual([]);
  });

  it("shades past days by spend and leaves the rest of the month open", async () => {
    show(DEC);
    await screen.findByTestId("month-strip");
    expect(screen.getByTestId("month-day-1").dataset.level).toBe("4");
    expect(screen.getByTestId("month-day-4").dataset.level).toBe("0");
    expect(screen.getByTestId("month-day-25").dataset.level).toBe("0");
    expect(screen.getByTestId("month-day-25").title).toBe("Fri, Dec 25");
    expect(screen.getByTestId("month-day-2").title).toBe("Wed, Dec 2 · ₹2,000 · logged");
  });

  it("shows a day's numbers on hover", async () => {
    show(DEC);
    fireEvent.mouseEnter(await screen.findByTestId("month-day-3"));
    const tip = screen.getByRole("status");
    expect(tip).toHaveTextContent("Thu, Dec 3");
    expect(tip).toHaveTextContent("This month₹6,000");
    expect(tip).toHaveTextContent("Last month₹7,500");
    expect(tip).toHaveTextContent("Logged that day");
  });

  it("shades on a square-root scale, so one big day doesn't wash out the rest", async () => {
    const spend = [...DEC.spend];
    spend[0] = 15000; // rent
    spend[1] = 500;
    show({ ...DEC, spend });
    await screen.findByTestId("month-strip");
    expect(screen.getByTestId("month-day-1").dataset.level).toBe("4");
    expect(screen.getByTestId("month-day-2").dataset.level).toBe("1");
    expect(screen.getByTestId("month-day-3").dataset.level).toBe("2");
  });

  it("leaves last month out when it had no spending", async () => {
    show({ ...DEC, previous_spend: DEC.previous_spend.map(() => 0) });
    await screen.findByTestId("month-spent");
    expect(screen.queryByText("Last month")).not.toBeInTheDocument();
    expect(screen.queryByTestId("month-vs-last")).not.toBeInTheDocument();
    fireEvent.mouseEnter(screen.getByTestId("month-day-3"));
    expect(screen.getByRole("status")).not.toHaveTextContent("Last month");
  });

  it("without a budget, invites one and still compares with last month", async () => {
    show({ ...DEC, budget: null });
    expect(await screen.findByText(/No monthly budget yet/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Set one" }).getAttribute("href")).toMatch(/^\/app\/settings\/?$/);
    expect(screen.queryByText(/budget's pace/)).not.toBeInTheDocument();
    expect(screen.getByTestId("month-vs-last")).toBeInTheDocument();
  });

  it("over the budget says by how much", async () => {
    show({ ...DEC, budget: 15000 });
    expect(await screen.findByText("₹3,000 over your ₹15,000 budget")).toBeInTheDocument();
  });

  it("lays out the whole chart for a screen reader as a table", async () => {
    show(DEC);
    await screen.findByTestId("month-spent");
    const table = screen.getByRole("table");
    expect(table).toHaveTextContent("Spending by day, December 2026");
    expect(screen.getAllByRole("row")).toHaveLength(11); // header + 10 days
    expect(screen.getByRole("img")).toHaveAccessibleName(
      "Spending this month: ₹18,000 so far, ₹25,000 by this day last month, against a ₹30,000 budget.",
    );
  });
});
