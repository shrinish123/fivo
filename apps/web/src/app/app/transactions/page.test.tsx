import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
vi.mock("@/lib/format", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/format")>();
  return { ...real, pickIcon: vi.fn(real.pickIcon) };
});
vi.mock("@/components/voice-provider", () => ({
  useVoice: () => ({ refreshTick: 0, openVoice: vi.fn() }),
}));
vi.mock("@/components/user-provider", () => ({
  useUser: () => ({ user: { timezone: "Asia/Kolkata" } }),
}));

import { getAccountsSummary, listCategories, listTransactions } from "@fivo/api";
import { useSearchStore } from "@fivo/store";
import { pickIcon } from "@/lib/format";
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

describe("TransactionsPage search", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getAccountsSummary).mockResolvedValue({ currency: "INR" } as never);
    vi.mocked(listCategories).mockResolvedValue([] as never);
    vi.mocked(listTransactions).mockResolvedValue({
      groups: [{ date: "2026-12-08", label: "Today", transactions: [TX] }],
      pagination: { page: 1, per_page: 50, total_items: 1, total_pages: 1 },
    } as never);
    useSearchStore.setState({ query: "" });
  });

  it("lists what the top bar's search box asks for", async () => {
    // Typed in the top bar on another page, then Enter.
    useSearchStore.setState({ query: "Swiggy" });

    render(<TransactionsPage />);

    await waitFor(() =>
      expect(listTransactions).toHaveBeenCalledWith(expect.objectContaining({ q: "Swiggy" })),
    );
  });

  it("searches again as the top bar's text changes, once it settles", async () => {
    render(<TransactionsPage />);
    await screen.findByTestId(`tx-menu-${TX.id}`);
    vi.mocked(listTransactions).mockClear();

    for (const query of ["C", "Ch", "Cha", "Chaayos"]) useSearchStore.setState({ query });

    await waitFor(() =>
      expect(listTransactions).toHaveBeenCalledWith(expect.objectContaining({ q: "Chaayos" })),
    );
    // One request for the word, not one per letter.
    expect(listTransactions).toHaveBeenCalledTimes(1);
  });

  it("shows a search that is on, and lets it be cleared, whatever is open", async () => {
    // On a phone the top bar's box is hidden and the Filters panel may be
    // closed: the list must still say why it is short.
    useSearchStore.setState({ query: "Swiggy" });
    render(<TransactionsPage />);

    expect((await screen.findByTestId("tx-search-chip")).textContent).toContain("Swiggy");
    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));

    expect(useSearchStore.getState().query).toBe("");
    expect(screen.queryByTestId("tx-search-chip")).toBeNull();
  });

  it("clears the search with the other filters", async () => {
    useSearchStore.setState({ query: "Swiggy" });
    render(<TransactionsPage />);
    fireEvent.click(await screen.findByRole("button", { name: /filters/i }));

    fireEvent.click(screen.getByTestId("tx-filter-clear"));

    expect(useSearchStore.getState().query).toBe("");
  });
});

describe("TransactionsPage rows while typing a search", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useSearchStore.getState().setQuery("");
    vi.mocked(getAccountsSummary).mockResolvedValue({ currency: "INR" } as never);
    vi.mocked(listCategories).mockResolvedValue([] as never);
    vi.mocked(listTransactions).mockResolvedValue({
      groups: [
        { date: "2026-12-08", label: "Today", transactions: [TX] },
        {
          date: "2026-12-07",
          label: "Yesterday",
          transactions: [{ ...TX, id: "00000000-0000-0000-0000-000000000002" }],
        },
      ],
      pagination: { page: 1, per_page: 50, total_items: 2, total_pages: 1 },
    } as never);
  });

  it("doesn't redraw the rows on each keystroke before the search settles", async () => {
    render(<TransactionsPage />);
    await screen.findByTestId(`tx-menu-${TX.id}`);
    const drawn = vi.mocked(pickIcon).mock.calls.length;
    expect(drawn).toBeGreaterThan(0);

    for (const text of ["s", "sw", "swi", "swig"]) {
      act(() => useSearchStore.getState().setQuery(text));
    }

    expect(vi.mocked(pickIcon).mock.calls.length).toBe(drawn);
  });
});
