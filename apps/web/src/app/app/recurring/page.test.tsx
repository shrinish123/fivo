import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", () => ({
  ApiError: class ApiError extends Error {},
  createRecurring: vi.fn(),
  deleteRecurring: vi.fn(),
  getAccountsSummary: vi.fn(),
  listCategories: vi.fn(),
  listRecurring: vi.fn(),
  runDueRecurring: vi.fn(),
  updateRecurring: vi.fn(),
}));
vi.mock("@/components/voice-provider", () => ({
  useVoice: () => ({ refreshTick: 0, openVoice: vi.fn() }),
}));

import {
  createRecurring,
  deleteRecurring,
  getAccountsSummary,
  listCategories,
  listRecurring,
  runDueRecurring,
  updateRecurring,
} from "@fivo/api";

import RecurringPage from "./page";

const FOOD = { id: "00000000-0000-0000-0000-0000000000c1", name: "Food & Dining" };
const SUBSCRIPTIONS = { id: "00000000-0000-0000-0000-0000000000c2", name: "Subscriptions" };
const NETFLIX = {
  id: "00000000-0000-0000-0000-000000000001",
  user_id: "00000000-0000-0000-0000-0000000000aa",
  account_id: "00000000-0000-0000-0000-0000000000bb",
  category: SUBSCRIPTIONS,
  merchant_name: "Netflix",
  amount: 649,
  transaction_type: "expense",
  payment_method: "card",
  description: "Premium plan",
  frequency: "monthly",
  interval: 1,
  start_date: "2026-11-05",
  end_date: null,
  next_run_date: "2027-01-05",
  last_run_date: "2026-12-05",
  is_active: true,
  created_at: "2026-11-05T10:00:00+00:00",
  updated_at: "2026-12-05T10:00:00+00:00",
};

const field = (label: string) =>
  screen.getByText(label, { selector: "span" }).parentElement!.querySelector("input, select") as
    | HTMLInputElement
    | HTMLSelectElement;

describe("RecurringPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getAccountsSummary).mockResolvedValue({ currency: "INR" } as never);
    vi.mocked(listCategories).mockResolvedValue([FOOD, SUBSCRIPTIONS] as never);
    vi.mocked(listRecurring).mockResolvedValue([NETFLIX] as never);
    vi.mocked(updateRecurring).mockResolvedValue(NETFLIX as never);
    vi.mocked(createRecurring).mockResolvedValue(NETFLIX as never);
  });

  it("opens a saved rule in the form, filled in", async () => {
    render(<RecurringPage />);
    fireEvent.click(await screen.findByTestId("recurring-edit"));

    expect(screen.getByRole("heading", { name: "Edit Netflix" })).toBeInTheDocument();
    expect(field("Merchant").value).toBe("Netflix");
    expect(field("Amount").value).toBe("649");
    expect(field("Type").value).toBe("expense");
    // Its dates are its history: shown, not edited.
    expect(screen.getByTestId("recurring-edit-note").textContent).toContain("2027-01-05");
    expect(screen.queryByText("Start date")).toBeNull();
  });

  it("saves the changes to that rule, and makes no new one", async () => {
    render(<RecurringPage />);
    fireEvent.click(await screen.findByTestId("recurring-edit"));
    fireEvent.change(field("Amount"), { target: { value: "799" } });
    fireEvent.change(field("Merchant"), { target: { value: "Netflix India" } });

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    // Only what was changed is sent.
    await waitFor(() =>
      expect(updateRecurring).toHaveBeenCalledWith(NETFLIX.id, {
        merchant_name: "Netflix India",
        amount: 799,
      }),
    );
    expect(createRecurring).not.toHaveBeenCalled();
    // The form closes and the list is read again.
    await waitFor(() => expect(screen.queryByTestId("recurring-form")).toBeNull());
    expect(listRecurring).toHaveBeenCalledTimes(2);
  });

  it("sends nothing when nothing was changed", async () => {
    render(<RecurringPage />);
    fireEvent.click(await screen.findByTestId("recurring-edit"));

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(screen.queryByTestId("recurring-form")).toBeNull());
    expect(updateRecurring).not.toHaveBeenCalled();
  });

  it("leaves the rule being edited alone until the form is closed", async () => {
    // Pausing or deleting it under an open form would leave the form
    // pointing at something else.
    render(<RecurringPage />);
    fireEvent.click(await screen.findByTestId("recurring-edit"));

    expect(screen.getByRole("button", { name: "Pause" })).toBeDisabled();
    expect(screen.getByTestId("recurring-delete")).toBeDisabled();

    fireEvent.click(within(screen.getByTestId("recurring-form")).getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Pause" })).toBeEnabled();
  });

  it("goes back to an empty new-rule form after an edit is cancelled", async () => {
    render(<RecurringPage />);
    fireEvent.click(await screen.findByTestId("recurring-edit"));
    fireEvent.click(within(screen.getByTestId("recurring-form")).getByRole("button", { name: "Cancel" }));

    fireEvent.click(screen.getByTestId("recurring-add"));

    expect(screen.getByRole("heading", { name: "New recurring rule" })).toBeInTheDocument();
    expect(field("Merchant").value).toBe("");
    expect(screen.getByText("Start date")).toBeInTheDocument();
  });

  it("still creates a rule from the new-rule form", async () => {
    render(<RecurringPage />);
    await screen.findByTestId("recurring-edit");
    fireEvent.click(screen.getByTestId("recurring-add"));
    fireEvent.change(field("Merchant"), { target: { value: "Gym" } });
    fireEvent.change(field("Amount"), { target: { value: "1500" } });

    fireEvent.click(screen.getByRole("button", { name: "Save rule" }));

    await waitFor(() =>
      expect(createRecurring).toHaveBeenCalledWith(
        expect.objectContaining({ merchant_name: "Gym", amount: 1500, payment_method: "card" }),
      ),
    );
    expect(updateRecurring).not.toHaveBeenCalled();
  });

  it("says what Run due now did", async () => {
    // It used to finish without a word, so it looked like nothing happened.
    vi.mocked(runDueRecurring)
      .mockResolvedValueOnce({ message: "Materialized 0 transaction(s)", created: 0 })
      .mockResolvedValueOnce({ message: "Materialized 2 transaction(s)", created: 2 });
    render(<RecurringPage />);
    await screen.findByTestId("recurring-edit");

    fireEvent.click(screen.getByTestId("recurring-run-due"));
    expect((await screen.findByTestId("recurring-notice")).textContent).toContain(
      "Nothing is due yet",
    );

    fireEvent.click(screen.getByTestId("recurring-run-due"));
    await waitFor(() =>
      expect(screen.getByTestId("recurring-notice").textContent).toBe(
        "Added 2 transactions that were due.",
      ),
    );
  });

  it("asks before deleting, in the row, with no browser dialog", async () => {
    const dialog = vi.spyOn(window, "confirm");
    vi.mocked(deleteRecurring).mockResolvedValue(undefined as never);
    render(<RecurringPage />);

    fireEvent.click(await screen.findByTestId("recurring-delete"));
    expect(deleteRecurring).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Keep" }));
    expect(screen.queryByTestId("recurring-delete-confirm")).toBeNull();

    fireEvent.click(screen.getByTestId("recurring-delete"));
    // A double click is one delete, not a delete and a "not found".
    fireEvent.click(screen.getByTestId("recurring-delete-confirm"));
    fireEvent.click(screen.getByTestId("recurring-delete-confirm"));

    await waitFor(() => expect(deleteRecurring).toHaveBeenCalledWith(NETFLIX.id));
    expect(deleteRecurring).toHaveBeenCalledTimes(1);
    expect((await screen.findByTestId("recurring-notice")).textContent).toBe(
      "Deleted the rule for Netflix.",
    );
    expect(dialog).not.toHaveBeenCalled();
  });

  it("says so when an action fails", async () => {
    vi.mocked(updateRecurring).mockRejectedValueOnce(new Error("network"));
    render(<RecurringPage />);
    await screen.findByTestId("recurring-edit");

    fireEvent.click(screen.getByRole("button", { name: "Pause" }));

    expect((await screen.findByTestId("recurring-notice")).textContent).toBe(
      "Couldn't change that rule.",
    );
  });
});
