/**
 * ChartCard smoke tests.
 *
 * The component renders inline charts from tool-result payloads. We
 * cover: category_breakdown rendering category labels + an amount per
 * row, spending_trend rendering chip toggle + month labels, and the
 * empty-data fallback.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/components/user-provider", () => ({
  useUser: () => ({
    user: { preferred_currency: "INR" },
  }),
}));

import { ChartCard } from "./chart-card";

describe("ChartCard", () => {
  it("renders category_breakdown items with labels + amounts", () => {
    render(
      <ChartCard
        toolName="category_breakdown"
        data={{
          items: [
            { category: "Food & Dining", amount: 5400, percentage: 42 },
            { category: "Transport", amount: 2100, percentage: 16 },
            { category: "Subscriptions", amount: 800, percentage: 6 },
          ],
          total: 8300,
          transaction_type: "expense",
        }}
      />,
    );

    expect(screen.getByText(/Spending by category/i)).toBeInTheDocument();
    expect(screen.getByText("Food & Dining")).toBeInTheDocument();
    expect(screen.getByText("Transport")).toBeInTheDocument();
    expect(screen.getByText("Subscriptions")).toBeInTheDocument();
    expect(screen.getByText(/42\.0%/)).toBeInTheDocument();
  });

  it("renders spending_trend with view chips and swaps the title", () => {
    render(
      <ChartCard
        toolName="spending_trend"
        data={{
          points: [
            { month: "2026-04", income: 50000, expense: 30000, net: 20000 },
            { month: "2026-05", income: 50000, expense: 35000, net: 15000 },
            { month: "2026-06", income: 52000, expense: 32000, net: 20000 },
          ],
          count: 3,
        }}
      />,
    );

    // Default view = expense.
    expect(screen.getByText(/Expense trend/i)).toBeInTheDocument();
    // Month axis ticks are mm part of the iso.
    expect(screen.getByText("04")).toBeInTheDocument();
    expect(screen.getByText("05")).toBeInTheDocument();
    expect(screen.getByText("06")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Income" }));
    expect(screen.getByText(/Income trend/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Net" }));
    expect(screen.getByText(/Net trend/i)).toBeInTheDocument();
  });

  it("renders an empty fallback when category items is empty", () => {
    render(
      <ChartCard
        toolName="category_breakdown"
        data={{ items: [], total: 0, transaction_type: "expense" }}
      />,
    );
    expect(screen.getByText(/No expense in this window/i)).toBeInTheDocument();
  });

  it("returns null for unknown tool names", () => {
    const { container } = render(
      <ChartCard toolName="list_transactions" data={{ items: [] }} />,
    );
    expect(container.firstChild).toBeNull();
  });
});
