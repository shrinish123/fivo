import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { violations } from "@/test/a11y";

vi.mock("@fivo/api", () => ({ getDailySpend: vi.fn() }));

import { getDailySpend, type DailySpendResponse } from "@fivo/api";

import { DailySpendCard } from "./daily-spend-card";

// Ten days into December: 2,000 a day, nothing on the 4th; November spent
// 2,500 a day. Budget 30,000.
const DEC: DailySpendResponse = {
  month: "2026-12",
  today: "2026-12-10",
  spend: Array.from({ length: 31 }, (_, i) => (i < 10 && i !== 3 ? 2000 : 0)),
  previous_month: "2026-11",
  previous_spend: Array.from({ length: 30 }, () => 2500),
  logged: Array.from({ length: 31 }, (_, i) => i < 10 && i !== 3),
  budget: 30000,
  budget_starts_on: null,
  currency: "INR",
};

function show(data: DailySpendResponse) {
  vi.mocked(getDailySpend).mockResolvedValue(data);
  return render(<DailySpendCard />);
}

describe("DailySpendCard", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shades past days by spend and leaves the rest of the month open", async () => {
    const { container } = show(DEC);
    await screen.findByTestId("month-strip");
    expect(screen.getByTestId("month-day-1").dataset.level).toBe("4");
    expect(screen.getByTestId("month-day-4").dataset.level).toBe("0");
    expect(screen.getByTestId("month-day-25").dataset.level).toBe("0");
    expect(screen.getByTestId("month-day-25").title).toBe("Fri, Dec 25");
    expect(screen.getByTestId("month-day-2").title).toBe("Wed, Dec 2 · ₹2,000 · logged");
    expect(await violations(container)).toEqual([]);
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

  it("shows a day's numbers on hover", async () => {
    show(DEC);
    fireEvent.mouseEnter(await screen.findByTestId("month-day-3"));
    const tip = screen.getByRole("status");
    expect(tip).toHaveTextContent("Thu, Dec 3");
    expect(tip).toHaveTextContent("This month₹6,000");
    expect(tip).toHaveTextContent("Last month₹7,500");
    expect(tip).toHaveTextContent("Logged that day");
  });

  it("leaves last month out when it had no spending", async () => {
    show({ ...DEC, previous_spend: DEC.previous_spend.map(() => 0) });
    await screen.findByTestId("month-strip");
    expect(screen.queryByText("Last month")).not.toBeInTheDocument();
    fireEvent.mouseEnter(screen.getByTestId("month-day-3"));
    expect(screen.getByRole("status")).not.toHaveTextContent("Last month");
  });

  it("lays out the whole chart for a screen reader as a table", async () => {
    show(DEC);
    await screen.findByTestId("month-strip");
    expect(screen.getByRole("table")).toHaveTextContent("Spending by day, December 2026");
    expect(screen.getAllByRole("row")).toHaveLength(11); // header + 10 days
    expect(screen.getByRole("img")).toHaveAccessibleName(
      "Spending this month: ₹18,000 so far, ₹25,000 by this day last month, against a ₹30,000 budget.",
    );
  });
});
