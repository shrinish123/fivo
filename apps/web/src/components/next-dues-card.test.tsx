import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", () => ({
  ApiError: class extends Error {},
  listLoans: vi.fn(),
  payLoan: vi.fn(),
}));
vi.mock("@/components/user-provider", () => ({
  useUser: () => ({ user: { preferred_currency: "INR" } }),
}));

import { listLoans, payLoan, type LoanResponse } from "@fivo/api";

import { dueLabel, NextDuesCard } from "./next-dues-card";

const base: LoanResponse = {
  id: "l1",
  kind: "loan",
  name: "Sahyog group loan",
  lender_name: "Sahyog Microfinance",
  amount_due: 1200,
  min_due: null,
  frequency: "weekly",
  next_due_date: "2026-10-25",
  outstanding: 14400,
  installments_left: 12,
  remind: true,
  is_active: true,
  status: "due_soon",
  days_until_due: 1,
  last_payment: null,
  created_at: "",
  updated_at: "",
};

describe("dueLabel", () => {
  it("says it the way a person would", () => {
    expect(dueLabel({ ...base, status: "overdue", days_until_due: -1 })).toBe("Overdue 1 day");
    expect(dueLabel({ ...base, status: "overdue", days_until_due: -3 })).toBe("Overdue 3 days");
    expect(dueLabel({ ...base, status: "due_today", days_until_due: 0 })).toBe("Due today");
    expect(dueLabel(base)).toBe("Due tomorrow");
    expect(dueLabel({ ...base, days_until_due: 3 })).toBe("Due in 3 days");
    expect(dueLabel({ ...base, status: "closed", is_active: false })).toBe("Paid off");
  });
});

describe("NextDuesCard", () => {
  beforeEach(() => vi.clearAllMocks());

  it("hides when nothing is due soon", async () => {
    vi.mocked(listLoans).mockResolvedValue([{ ...base, status: "upcoming", days_until_due: 9 }]);
    const { container } = render(<NextDuesCard />);
    await waitFor(() => expect(listLoans).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("keeps what's due on screen when a refresh fails", async () => {
    vi.mocked(listLoans).mockResolvedValueOnce([base]).mockRejectedValueOnce(new Error("network"));
    const view = render(<NextDuesCard refreshKey={0} />);
    expect(await screen.findByTestId("next-dues")).toHaveTextContent("Due tomorrow");
    view.rerender(<NextDuesCard refreshKey={1} />);
    await waitFor(() => expect(listLoans).toHaveBeenCalledTimes(2));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByTestId("next-dues")).toHaveTextContent("Due tomorrow");
  });

  it("takes a paid due off at once, even when the re-read after it fails", async () => {
    vi.mocked(listLoans).mockResolvedValueOnce([base]).mockRejectedValue(new Error("network"));
    vi.mocked(payLoan).mockResolvedValue({ ...base, status: "upcoming", days_until_due: 8 });
    render(<NextDuesCard />);
    fireEvent.click(await screen.findByTestId("next-dues-pay"));
    // No row left with a live "Paid" button to click a second time.
    await waitFor(() => expect(screen.queryByTestId("next-dues")).not.toBeInTheDocument());
    expect(payLoan).toHaveBeenCalledTimes(1);
  });

  it("lists what's due and marks it paid", async () => {
    vi.mocked(listLoans).mockResolvedValue([base]);
    vi.mocked(payLoan).mockResolvedValue({ ...base, status: "upcoming", days_until_due: 8 });
    render(<NextDuesCard />);
    expect(await screen.findByTestId("next-dues")).toHaveTextContent("Due tomorrow");
    fireEvent.click(screen.getByTestId("next-dues-pay"));
    await waitFor(() => expect(payLoan).toHaveBeenCalledWith("l1"));
    await waitFor(() => expect(listLoans).toHaveBeenCalledTimes(2));
  });
});
