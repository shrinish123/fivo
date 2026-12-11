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

vi.mock("@/components/user-provider", () => ({
  useUser: () => ({ user: { preferred_currency: "INR", timezone: "Asia/Kolkata" } }),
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

  // 19:30 UTC on 8 Dec is 1 am on 9 Dec for this user (Asia/Kolkata).
  const LATE_NIGHT: ProposalCard = {
    ...PROPOSAL,
    payload: { ...PROPOSAL.payload, occurred_at: "2026-12-08T19:30:00+00:00" },
  };

  it("shows the draft's date on the user's own calendar", () => {
    render(<TransactionConfirm proposal={LATE_NIGHT} />);
    expect(screen.getByDisplayValue("2026-12-09")).toBeInTheDocument();
  });

  it("saves the draft's own moment when the date is left alone", () => {
    render(<TransactionConfirm proposal={LATE_NIGHT} />);
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    expect(mockedCommit).toHaveBeenCalledWith(
      LATE_NIGHT.proposalId,
      expect.objectContaining({ occurred_at: "2026-12-08T19:30:00+00:00" }),
    );
  });

  it("saves a picked date as midday on that day where the user is", () => {
    render(<TransactionConfirm proposal={LATE_NIGHT} />);
    fireEvent.change(screen.getByDisplayValue("2026-12-09"), {
      target: { value: "2026-12-05" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    expect(mockedCommit).toHaveBeenCalledWith(
      LATE_NIGHT.proposalId,
      // 12:00 on 5 Dec in India.
      expect.objectContaining({ occurred_at: "2026-12-05T06:30:00.000Z" }),
    );
  });

  it("says how a purchase drafted with a spread will be counted, and follows the amount", () => {
    const spread: ProposalCard = {
      ...PROPOSAL,
      payload: {
        ...PROPOSAL.payload,
        merchant_name: "Bike service",
        amount: "2138.00",
        distribution: { months: 6, start_month: "2026-06-01" },
      },
    };
    render(<TransactionConfirm proposal={spread} />);
    expect(screen.getByTestId("txn-spread")).toHaveTextContent(
      "Counted over 6 months, Jun to Nov 2026: ₹356.33 a month",
    );
    fireEvent.change(screen.getByDisplayValue("2138.00"), { target: { value: "2400" } });
    expect(screen.getByTestId("txn-spread")).toHaveTextContent("₹400.00 a month");
  });

  it("names both years when a spread runs past December", () => {
    const spread: ProposalCard = {
      ...PROPOSAL,
      payload: { ...PROPOSAL.payload, amount: "60000.00", distribution: { months: 12, start_month: "2026-12-01" } },
    };
    render(<TransactionConfirm proposal={spread} />);
    expect(screen.getByTestId("txn-spread")).toHaveTextContent(
      "Counted over 12 months, Dec 2026 to Nov 2027: ₹5,000.00 a month",
    );
  });

  it("a spread with no month named starts in the month of the date on the card", () => {
    const spread: ProposalCard = {
      ...PROPOSAL,
      payload: {
        ...PROPOSAL.payload,
        amount: "60000.00",
        occurred_at: "2026-12-12T08:00:00+00:00",
        distribution: { months: 6, start_month: "2026-12-01", follows_date: true },
      },
    };
    const { container } = render(<TransactionConfirm proposal={spread} />);
    expect(screen.getByTestId("txn-spread")).toHaveTextContent("Dec 2026 to May 2027");
    fireEvent.change(container.querySelector('input[type="date"]')!, { target: { value: "2026-11-28" } });
    expect(screen.getByTestId("txn-spread")).toHaveTextContent("Nov 2026 to Apr 2027");
  });

  it("a spread from a named month stays there when the date changes", () => {
    const spread: ProposalCard = {
      ...PROPOSAL,
      payload: {
        ...PROPOSAL.payload,
        occurred_at: "2026-12-12T08:00:00+00:00",
        distribution: { months: 6, start_month: "2026-06-01", follows_date: false },
      },
    };
    const { container } = render(<TransactionConfirm proposal={spread} />);
    fireEvent.change(container.querySelector('input[type="date"]')!, { target: { value: "2026-11-28" } });
    expect(screen.getByTestId("txn-spread")).toHaveTextContent("Jun to Nov 2026");
  });

  it("stops promising a spread once the type is income", () => {
    const spread: ProposalCard = {
      ...PROPOSAL,
      payload: { ...PROPOSAL.payload, distribution: { months: 6, start_month: "2026-06-01" } },
    };
    render(<TransactionConfirm proposal={spread} />);
    expect(screen.getByTestId("txn-spread")).toBeInTheDocument();
    fireEvent.change(screen.getByDisplayValue("Expense"), { target: { value: "income" } });
    expect(screen.queryByTestId("txn-spread")).not.toBeInTheDocument();
  });

  it("an ordinary draft says nothing about a spread", () => {
    render(<TransactionConfirm proposal={PROPOSAL} />);
    expect(screen.queryByTestId("txn-spread")).not.toBeInTheDocument();
  });

  it("a saved spread draft says so in its one line", () => {
    const saved: ProposalCard = {
      ...PROPOSAL,
      status: "committed",
      payload: { ...PROPOSAL.payload, distribution: { months: 6, start_month: "2026-06-01" } },
    };
    render(<TransactionConfirm proposal={saved} />);
    expect(screen.getByText(/spread over 6 months/)).toBeInTheDocument();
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
