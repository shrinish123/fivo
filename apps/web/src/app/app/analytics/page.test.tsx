import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/components/daily-spend-card", () => ({ DailySpendCard: () => null }));
vi.mock("@fivo/api", () => ({
  ApiError: class ApiError extends Error {
    constructor(
      public status: number,
      public code: string,
      message: string,
    ) {
      super(message);
    }
  },
  getAccountsSummary: vi.fn(),
  getMonthlySummary: vi.fn(),
  getCategoryBreakdown: vi.fn(),
  getSpendingTrend: vi.fn(),
  getBudgetVsActual: vi.fn(),
  listInsights: vi.fn().mockResolvedValue({ items: [] }),
  generateInsights: vi.fn(),
  updateInsightStatus: vi.fn(),
  downloadTransactionsCsv: vi.fn(),
  downloadMonthlySummaryPdf: vi.fn(),
}));

import {
  downloadMonthlySummaryPdf,
  downloadTransactionsCsv,
  getAccountsSummary,
  getBudgetVsActual,
  getCategoryBreakdown,
  getMonthlySummary,
  getSpendingTrend,
} from "@fivo/api";
import AnalyticsPage from "./page";

const mocks = {
  summary: vi.mocked(getAccountsSummary),
  monthly: vi.mocked(getMonthlySummary),
  categories: vi.mocked(getCategoryBreakdown),
  trend: vi.mocked(getSpendingTrend),
  budgets: vi.mocked(getBudgetVsActual),
};

describe("AnalyticsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.summary.mockResolvedValue({
      total_balance: 12345,
      total_accounts: 2,
      currency: "USD",
      accounts: [],
      change_percentage: 4.2,
    } as never);
    mocks.monthly.mockResolvedValue({
      month: "2026-05",
      income: 3000,
      expense: 200,
      net: 2800,
      transaction_count: 6,
    });
    mocks.categories.mockResolvedValue({
      date_from: "2026-05-01",
      date_to: "2026-05-31",
      transaction_type: "expense",
      total: 200,
      items: [
        {
          category_id: "11111111-1111-1111-1111-111111111111",
          category_name: "Groceries",
          amount: 150,
          percentage: 75,
        },
        {
          category_id: "22222222-2222-2222-2222-222222222222",
          category_name: "Coffee",
          amount: 20,
          percentage: 10,
        },
      ],
    });
    mocks.trend.mockResolvedValue({
      months: [
        { month: "2026-03", income: 0, expense: 100, net: -100 },
        { month: "2026-04", income: 0, expense: 250, net: -250 },
        { month: "2026-05", income: 3000, expense: 200, net: 2800 },
      ],
    });
    mocks.budgets.mockResolvedValue({
      month: "2026-05",
      items: [
        {
          budget_id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
          category_id: "22222222-2222-2222-2222-222222222222",
          category_name: "Coffee",
          budgeted: 100,
          actual: 20,
          remaining: 80,
          utilization_pct: 20,
        },
      ],
    });
  });

  it("renders summary, category legend, trend chart, and budgets from APIs", async () => {
    render(<AnalyticsPage />);

    await waitFor(() => {
      expect(mocks.summary).toHaveBeenCalled();
      expect(mocks.monthly).toHaveBeenCalled();
      expect(mocks.categories).toHaveBeenCalled();
      expect(mocks.trend).toHaveBeenCalled();
      expect(mocks.budgets).toHaveBeenCalled();
    });

    const legendRows = await screen.findAllByTestId("category-legend-item");
    expect(legendRows[0]).toHaveTextContent(/Groceries\s*75%/);
    expect(legendRows[1]).toHaveTextContent(/Coffee\s*10%/);
    expect(await screen.findAllByTestId("budget-row")).toHaveLength(1);
    expect(screen.getByText(/Last 3 months/)).toBeInTheDocument();
  });

  it("shows the 'no budgets' empty state when items is empty", async () => {
    mocks.budgets.mockResolvedValueOnce({ month: "2026-05", items: [] });
    render(<AnalyticsPage />);
    expect(
      await screen.findByText(/No active budgets for this month yet/),
    ).toBeInTheDocument();
  });

  it("triggers CSV and PDF downloads when buttons are clicked", async () => {
    const dlCsv = vi.mocked(downloadTransactionsCsv).mockResolvedValueOnce();
    const dlPdf = vi.mocked(downloadMonthlySummaryPdf).mockResolvedValueOnce();
    render(<AnalyticsPage />);

    fireEvent.click(await screen.findByTestId("export-csv"));
    await waitFor(() => expect(dlCsv).toHaveBeenCalled());

    fireEvent.click(screen.getByTestId("export-pdf"));
    await waitFor(() => expect(dlPdf).toHaveBeenCalled());
  });
});
