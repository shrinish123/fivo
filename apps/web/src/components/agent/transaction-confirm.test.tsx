/**
 * TransactionConfirm card tests.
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

import { commitAgentProposal } from "@fivo/api";

import { TransactionConfirm } from "./transaction-confirm";

const mockedCommit = vi.mocked(commitAgentProposal);

const PROPOSAL: ProposalCard = {
  proposalId: "00000000-0000-0000-0000-000000000aaa",
  kind: "transaction",
  status: "proposed",
  payload: {
    merchant_name: "Vinod's Wedding Gift",
    amount: "6000.00",
    transaction_type: "expense",
    category_id: null,
    category_name: "Gifts",
    account_id: "00000000-0000-0000-0000-000000000bbb",
    account_name: "Main",
    occurred_at: "2026-06-14T12:00:00+00:00",
    description: null,
    payment_method: "card",
  },
};

beforeEach(() => {
  mockedCommit.mockReset();
});
afterEach(() => {
  vi.clearAllMocks();
});

describe("TransactionConfirm", () => {
  it("renders merchant + amount + type pre-filled", () => {
    render(<TransactionConfirm proposal={PROPOSAL} />);
    expect(screen.getByText(/Review/)).toBeInTheDocument();
    expect(
      (screen.getByDisplayValue("Vinod's Wedding Gift") as HTMLInputElement)
        .value,
    ).toBe("Vinod's Wedding Gift");
    expect((screen.getByDisplayValue("6000.00") as HTMLInputElement).value).toBe(
      "6000.00",
    );
  });

  it("Save → commitAgentProposal called with current field values", () => {
    render(<TransactionConfirm proposal={PROPOSAL} />);
    fireEvent.change(screen.getByDisplayValue("6000.00"), {
      target: { value: "6500.00" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    expect(mockedCommit).toHaveBeenCalledWith(
      PROPOSAL.proposalId,
      expect.objectContaining({
        merchant_name: "Vinod's Wedding Gift",
        amount: "6500.00",
        transaction_type: "expense",
        payment_method: "card",
      }),
    );
  });

  it("Saved banner when status=committed", () => {
    render(
      <TransactionConfirm
        proposal={{ ...PROPOSAL, status: "committed" }}
      />,
    );
    expect(screen.getByText(/Saved:/i)).toBeInTheDocument();
    expect(screen.getByText(/Vinod/)).toBeInTheDocument();
  });

  it("Cancelled banner when status=cancelled", () => {
    render(
      <TransactionConfirm
        proposal={{ ...PROPOSAL, status: "cancelled" }}
      />,
    );
    expect(screen.getByText(/Transaction cancelled/i)).toBeInTheDocument();
  });
});

const UPDATE_PROPOSAL: ProposalCard = {
  proposalId: "00000000-0000-0000-0000-000000000ccc",
  kind: "transaction",
  status: "proposed",
  payload: {
    op: "update",
    transaction_id: "00000000-0000-0000-0000-0000000000dd",
    merchant_name: "Apple Store",
    amount: "750.00",
    transaction_type: "expense",
    category_id: null,
    category_name: null,
    payment_method: "card",
    description: null,
    changed_fields: ["amount"],
    previous: {
      merchant_name: "Apple Store",
      amount: "500.00",
      transaction_type: "expense",
      payment_method: "card",
      description: null,
    },
  },
};

describe("TransactionConfirm (op=update)", () => {
  it("shows the pre-edit value as a hint on the changed field", () => {
    render(<TransactionConfirm proposal={UPDATE_PROPOSAL} />);
    expect(screen.getByText(/Edit transaction/i)).toBeInTheDocument();
    expect(screen.getByText(/was 500\.00/i)).toBeInTheDocument();
  });

  it("omits the date field — an edit can't move occurred_at", () => {
    const { container } = render(
      <TransactionConfirm proposal={UPDATE_PROPOSAL} />,
    );
    expect(container.querySelector('input[type="date"]')).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /save changes/i }));
    const edits = mockedCommit.mock.calls[0][1] as Record<string, unknown>;
    expect(edits).not.toHaveProperty("occurred_at");
    expect(edits.amount).toBe("750.00");
  });
});

const DELETE_PROPOSAL: ProposalCard = {
  proposalId: "00000000-0000-0000-0000-000000000eee",
  kind: "transaction",
  status: "proposed",
  payload: {
    op: "delete",
    transaction_id: "00000000-0000-0000-0000-0000000000ff",
    merchant_name: "Duplicate Coffee",
    amount: "200.00",
    transaction_type: "expense",
    occurred_at: "2026-06-14T12:00:00+00:00",
  },
};

describe("TransactionConfirm (op=delete)", () => {
  it("renders read-only details, not an editable form", () => {
    const { container } = render(
      <TransactionConfirm proposal={DELETE_PROPOSAL} />,
    );
    expect(screen.getByText(/Delete transaction/i)).toBeInTheDocument();
    expect(screen.getByText("Duplicate Coffee")).toBeInTheDocument();
    expect(container.querySelectorAll("input")).toHaveLength(0);
  });

  it("Delete → commits with no edits", () => {
    render(<TransactionConfirm proposal={DELETE_PROPOSAL} />);
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    expect(mockedCommit).toHaveBeenCalledWith(
      DELETE_PROPOSAL.proposalId,
      undefined,
    );
  });

  it("Deleted banner when status=committed", () => {
    render(
      <TransactionConfirm
        proposal={{ ...DELETE_PROPOSAL, status: "committed" }}
      />,
    );
    expect(screen.getByText(/Deleted:/i)).toBeInTheDocument();
  });
});
