/**
 * BudgetConfirm card tests.
 *
 * `budget` was a declared proposal kind with no card and no commit branch
 * for a while — these lock in that the round trip actually works.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ProposalCard } from "@fivo/store";

vi.mock("@fivo/api", () => ({
  streamAgentTurn: vi.fn(),
  listAgentSessions: vi.fn(async () => []),
  listAgentMessages: vi.fn(),
  commitAgentProposal: vi.fn(),
  cancelAgentProposal: vi.fn(),
}));

import { cancelAgentProposal, commitAgentProposal } from "@fivo/api";

import { BudgetConfirm } from "./budget-confirm";

const mockedCommit = vi.mocked(commitAgentProposal);
const mockedCancel = vi.mocked(cancelAgentProposal);

const PROPOSAL: ProposalCard = {
  proposalId: "00000000-0000-0000-0000-0000000000b1",
  kind: "budget",
  status: "proposed",
  payload: {
    op: "create",
    category_id: "00000000-0000-0000-0000-0000000000c1",
    category_name: "Food",
    amount: "8000.00",
    period: "monthly",
    start_date: "2026-07-01",
  },
};

beforeEach(() => {
  mockedCommit.mockReset();
  mockedCancel.mockReset();
});
afterEach(() => {
  vi.clearAllMocks();
});

describe("BudgetConfirm", () => {
  it("renders the category and pre-fills amount + period", () => {
    render(<BudgetConfirm proposal={PROPOSAL} />);
    expect(screen.getByText(/Budget · Food/)).toBeInTheDocument();
    expect(
      (screen.getByDisplayValue("8000.00") as HTMLInputElement).value,
    ).toBe("8000.00");
    expect(
      (screen.getByDisplayValue("Monthly") as HTMLSelectElement).value,
    ).toBe("monthly");
  });

  it("Save → commits the edited amount and period", () => {
    render(<BudgetConfirm proposal={PROPOSAL} />);
    fireEvent.change(screen.getByDisplayValue("8000.00"), {
      target: { value: "9500.00" },
    });
    fireEvent.change(screen.getByDisplayValue("Monthly"), {
      target: { value: "quarterly" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    expect(mockedCommit).toHaveBeenCalledWith(PROPOSAL.proposalId, {
      amount: "9500.00",
      period: "quarterly",
      start_date: "2026-07-01",
    });
  });

  it("Cancel → cancels the proposal", () => {
    render(<BudgetConfirm proposal={PROPOSAL} />);
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(mockedCancel).toHaveBeenCalledWith(PROPOSAL.proposalId);
  });

  it("shows a success crumb when committed", () => {
    render(<BudgetConfirm proposal={{ ...PROPOSAL, status: "committed" }} />);
    expect(screen.getByText(/Budget set:/i)).toBeInTheDocument();
    expect(screen.getByText("Food")).toBeInTheDocument();
  });

  describe("a change to a budget that exists", () => {
    const CHANGE: ProposalCard = {
      ...PROPOSAL,
      payload: {
        ...PROPOSAL.payload,
        op: "update",
        amount: "9000.00",
        previous_amount: "8000.00",
      },
    };

    it("shows the amount now and edits only the new amount", () => {
      render(<BudgetConfirm proposal={CHANGE} />);
      expect(screen.getByText(/Change budget · Food/)).toBeInTheDocument();
      expect(screen.getByText(/8,000 per month/)).toBeInTheDocument();
      expect(screen.queryByDisplayValue("Monthly")).not.toBeInTheDocument();
      expect(screen.queryByDisplayValue("2026-07-01")).not.toBeInTheDocument();
    });

    it("Save → sends the amount alone", () => {
      render(<BudgetConfirm proposal={CHANGE} />);
      fireEvent.change(screen.getByDisplayValue("9000.00"), {
        target: { value: "9500.00" },
      });
      fireEvent.click(screen.getByRole("button", { name: /save/i }));
      expect(mockedCommit).toHaveBeenCalledWith(CHANGE.proposalId, {
        amount: "9500.00",
      });
    });

    it("says it was changed once saved", () => {
      render(<BudgetConfirm proposal={{ ...CHANGE, status: "committed" }} />);
      expect(screen.getByText(/Budget changed:/i)).toBeInTheDocument();
    });
  });
});
