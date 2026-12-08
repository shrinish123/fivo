import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", () => ({
  ApiError: class ApiError extends Error {},
  createLoan: vi.fn(),
  deleteLoan: vi.fn(),
  listLoans: vi.fn(),
  payLoan: vi.fn(),
  updateLoan: vi.fn(),
}));
vi.mock("@/components/voice-provider", () => ({
  useVoice: () => ({ refreshTick: 0, openVoice: vi.fn() }),
}));
vi.mock("@/components/user-provider", () => ({
  useUser: () => ({ user: { preferred_currency: "INR", timezone: "Asia/Kolkata" } }),
}));

import { createLoan, listLoans, updateLoan } from "@fivo/api";

import LoansPage from "./page";

const BIKE = {
  id: "00000000-0000-0000-0000-000000000001",
  kind: "loan",
  name: "Bike loan",
  lender_name: "Shakti Finance",
  amount_due: 1200,
  min_due: null,
  frequency: "monthly",
  next_due_date: "2026-12-20",
  outstanding: 14400,
  installments_left: 12,
  remind: true,
  is_active: true,
  status: "upcoming",
  days_until_due: 12,
  last_payment: null,
  promise: null,
  created_at: "2026-11-01T10:00:00+00:00",
  updated_at: "2026-11-01T10:00:00+00:00",
};
const CARD = {
  ...BIKE,
  id: "00000000-0000-0000-0000-000000000002",
  kind: "credit_card",
  name: "Platinum card",
  lender_name: "Shakti Bank",
  amount_due: 8400,
  min_due: 420,
  outstanding: null,
  installments_left: null,
  remind: false,
};

describe("LoansPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listLoans).mockResolvedValue([BIKE, CARD] as never);
    vi.mocked(updateLoan).mockResolvedValue(BIKE as never);
  });

  it("opens a saved loan in the form, filled in", async () => {
    render(<LoansPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Bike loan" }));

    expect(screen.getByRole("heading", { name: "Edit Bike loan" })).toBeInTheDocument();
    expect((screen.getByTestId("loan-name") as HTMLInputElement).value).toBe("Bike loan");
    expect((screen.getByTestId("loan-lender") as HTMLInputElement).value).toBe("Shakti Finance");
    expect((screen.getByTestId("loan-amount") as HTMLInputElement).value).toBe("1200");
    expect((screen.getByTestId("loan-due-date") as HTMLInputElement).value).toBe("2026-12-20");
    expect((screen.getByTestId("loan-remind") as HTMLInputElement).checked).toBe(true);
    // A loan stays a loan: no switch to "Credit card" while editing.
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });

  it("saves the changes to that loan, and adds no new one", async () => {
    render(<LoansPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Bike loan" }));
    fireEvent.change(screen.getByTestId("loan-amount"), { target: { value: "1350" } });
    fireEvent.change(screen.getByTestId("loan-due-date"), { target: { value: "2026-12-25" } });

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    // Only what was changed is sent.
    await waitFor(() =>
      expect(updateLoan).toHaveBeenCalledWith(BIKE.id, {
        amount_due: 1350,
        next_due_date: "2026-12-25",
      }),
    );
    expect(createLoan).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByTestId("loan-form")).toBeNull());
  });

  it("edits a card with a card's fields", async () => {
    render(<LoansPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Platinum card" }));

    expect((screen.getByTestId("loan-min-due") as HTMLInputElement).value).toBe("420");
    expect(screen.queryByTestId("loan-frequency")).toBeNull();
    fireEvent.change(screen.getByTestId("loan-min-due"), { target: { value: "500" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(updateLoan).toHaveBeenCalledWith(CARD.id, { min_due: 500 }));
  });

  it("does not send back the due date it opened with", async () => {
    // A rename must not touch the due date, the amount owed or the EMIs
    // left: a payment recorded while the form was open (on a call, say)
    // would be undone.
    render(<LoansPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Bike loan" }));
    fireEvent.change(screen.getByTestId("loan-name"), { target: { value: "Scooter loan" } });

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(updateLoan).toHaveBeenCalledWith(BIKE.id, { name: "Scooter loan" }));
  });

  it("leaves the loan being edited alone until the form is closed", async () => {
    render(<LoansPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Bike loan" }));
    const rows = screen.getAllByTestId("loan-row");

    // The bike loan's own buttons wait; the card's still work.
    expect(within(rows[0]).getByTestId("loan-pay")).toBeDisabled();
    expect(within(rows[0]).getByRole("button", { name: "Delete Bike loan" })).toBeDisabled();
    expect(within(rows[1]).getByTestId("loan-pay")).toBeEnabled();
  });

  it("goes back to an empty add form after an edit is cancelled", async () => {
    render(<LoansPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Bike loan" }));
    fireEvent.click(within(screen.getByTestId("loan-form")).getByRole("button", { name: "Cancel" }));

    fireEvent.click(screen.getByTestId("loan-add"));

    expect(screen.getByRole("heading", { name: "Add a loan or credit card" })).toBeInTheDocument();
    expect((screen.getByTestId("loan-name") as HTMLInputElement).value).toBe("");
    expect(screen.getByRole("radiogroup")).toBeInTheDocument();
  });
});
