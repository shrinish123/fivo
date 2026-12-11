import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { violations } from "@/test/a11y";

vi.mock("@fivo/api", () => ({ getDailySpend: vi.fn(), ApiError: class ApiError extends Error {} }));

import { getDailySpend, type DailySpendResponse } from "@fivo/api";

import { MonthSummaryCard } from "./month-summary-card";

// The 10th of a 31-day December: 220 spent of a 20,000 budget.
const DEC: DailySpendResponse = {
  month: "2026-12",
  today: "2026-12-10",
  spend: Array.from({ length: 31 }, (_, i) => (i === 2 ? 180 : i === 9 ? 40 : 0)),
  previous_month: "2026-11",
  previous_spend: Array.from({ length: 30 }, () => 0),
  logged: Array.from({ length: 31 }, () => false),
  budget: 20000,
  budget_starts_on: null,
  currency: "INR",
};

const ready = { value: 83272, loading: false };

type Figure = { value: number | null; loading: boolean };

function show(data: DailySpendResponse, balance: Figure = ready, income: Figure = { value: 65000, loading: false }) {
  vi.mocked(getDailySpend).mockResolvedValue(data);
  return render(<MonthSummaryCard refreshKey={0} balance={balance} income={income} />);
}

describe("MonthSummaryCard", () => {
  beforeEach(() => vi.clearAllMocks());

  it("is one number, one bar and one line", async () => {
    const { container } = show(DEC);
    expect(await screen.findByTestId("month-spent")).toHaveTextContent("₹220");
    expect(screen.getByText("spent of ₹20,000")).toBeInTheDocument();
    // 19,780 left over the 22 days from today to the 31st.
    expect(screen.getByTestId("month-left")).toHaveTextContent("₹899 a day for the next 22 days");
    expect(screen.getByText("Balance ₹83,272 · Income ₹65,000")).toBeInTheDocument();
    expect(await violations(container)).toEqual([]);
  });

  it("fills the bar by spend and ticks today's share of the month", async () => {
    show(DEC);
    await screen.findByTestId("month-spent");
    expect(parseFloat(screen.getByTestId("month-bar-fill").style.width)).toBeCloseTo(1.1, 5);
    expect(screen.getByTestId("month-bar-today").style.left).toBe("calc(32.2581% - 1px)"); // day 10 of 31
    expect(screen.getByRole("meter")).toHaveAttribute("aria-valuenow", "220");
  });

  it("over the budget says by how much, with the bar full", async () => {
    show({ ...DEC, budget: 200 });
    expect(await screen.findByTestId("month-left")).toHaveTextContent("₹20 over budget");
    expect(screen.getByTestId("month-bar-fill").style.width).toBe("100%");
  });

  it("on the last day says what's left for today", async () => {
    show({ ...DEC, today: "2026-12-31" });
    expect(await screen.findByTestId("month-left")).toHaveTextContent("₹19,780 left for today");
  });

  it("without a budget, points to the agent", async () => {
    show({ ...DEC, budget: null });
    expect(await screen.findByText(/No monthly budget yet/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ask the agent" }).getAttribute("href")).toMatch(/^\/app\/agent\/?$/);
    expect(screen.queryByRole("meter")).not.toBeInTheDocument();
  });

  it("says when a budget set for later starts", async () => {
    show({ ...DEC, budget: null, budget_starts_on: "2027-01-01" });
    expect(await screen.findByText("Your monthly budget starts on January 1.")).toBeInTheDocument();
  });

  it("says so when the month can't be loaded, and keeps the last figures when a refresh fails", async () => {
    vi.mocked(getDailySpend).mockRejectedValue(new Error("down"));
    const first = render(<MonthSummaryCard refreshKey={0} balance={ready} income={ready} />);
    expect(await screen.findByText("Network error")).toBeInTheDocument();
    first.unmount();

    const view = show(DEC);
    expect(await screen.findByTestId("month-spent")).toHaveTextContent("₹220");
    vi.mocked(getDailySpend).mockRejectedValue(new Error("down"));
    view.rerender(<MonthSummaryCard refreshKey={1} balance={ready} income={ready} />);
    await vi.waitFor(() => expect(getDailySpend).toHaveBeenCalledTimes(3));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByTestId("month-spent")).toHaveTextContent("₹220");
    expect(screen.queryByText("Network error")).not.toBeInTheDocument();
  });

  it("shows a dash for a figure that failed, an ellipsis while loading", async () => {
    show(DEC, { value: null, loading: false }, { value: null, loading: true });
    expect(await screen.findByText("Balance — · Income …")).toBeInTheDocument();
  });
});
