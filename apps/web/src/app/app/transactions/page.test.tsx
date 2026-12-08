import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { violations } from "@/test/a11y";

vi.mock("@fivo/api", () => ({
  ApiError: class ApiError extends Error {},
  clearTransactionDistribution: vi.fn(),
  deleteTransaction: vi.fn(),
  downloadTransactionsCsv: vi.fn(),
  getAccountsSummary: vi.fn(),
  listCategories: vi.fn(),
  listTransactions: vi.fn(),
  setTransactionDistribution: vi.fn(),
  updateTransaction: vi.fn(),
}));

vi.mock("@/components/insights-feed-card", () => ({ InsightsFeedCard: () => null }));
vi.mock("@/components/voice-provider", () => ({
  useVoice: () => ({ refreshTick: 0, openVoice: vi.fn() }),
}));
vi.mock("@/components/user-provider", () => ({
  useUser: () => ({ user: { timezone: "Asia/Kolkata" } }),
}));

import { getAccountsSummary, listCategories, listTransactions } from "@fivo/api";
import TransactionsPage from "./page";

const TX = {
  id: "00000000-0000-0000-0000-000000000001",
  user_id: "00000000-0000-0000-0000-0000000000aa",
  account_id: "00000000-0000-0000-0000-0000000000bb",
  category: null,
  merchant_name: "Chaayos",
  amount: 180,
  transaction_type: "expense",
  payment_method: "upi",
  description: null,
  status: "completed",
  notes: null,
  tags: null,
  receipt_url: null,
  occurred_at: "2026-12-08T10:00:00+00:00",
  created_at: "2026-12-08T10:00:00+00:00",
  updated_at: "2026-12-08T10:00:00+00:00",
};

describe("TransactionsPage row menu", () => {
  beforeEach(() => {
    vi.mocked(getAccountsSummary).mockResolvedValue({ currency: "INR" } as never);
    vi.mocked(listCategories).mockResolvedValue([] as never);
    vi.mocked(listTransactions).mockResolvedValue({
      groups: [{ date: "2026-12-08", label: "Today", transactions: [TX] }],
      pagination: { page: 1, per_page: 50, total_items: 1, total_pages: 1 },
    } as never);
  });

  it("is a menu of menu items, opened by a button that says so", async () => {
    const { container } = render(<TransactionsPage />);
    const trigger = await screen.findByTestId(`tx-menu-${TX.id}`);

    expect(trigger.getAttribute("aria-haspopup")).toBe("menu");
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(trigger);

    await screen.findByRole("menu");
    await waitFor(() => expect(trigger.getAttribute("aria-expanded")).toBe("true"));
    // Named by their words alone: the icon beside each is decoration.
    expect(screen.getByRole("menuitem", { name: "Update" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Delete" })).toBeInTheDocument();
    expect(screen.getAllByRole("menuitem")).toHaveLength(2);
    expect(await violations(container)).toEqual([]);
  });
});
