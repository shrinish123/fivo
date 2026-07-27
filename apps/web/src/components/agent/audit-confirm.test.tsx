/**
 * AuditConfirm batch card tests.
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
  useUser: () => ({ user: { preferred_currency: "INR" } }),
}));

import { commitAgentProposal } from "@fivo/api";

import { AuditConfirm } from "./audit-confirm";

const mockedCommit = vi.mocked(commitAgentProposal);

const PROPOSAL: ProposalCard = {
  proposalId: "00000000-0000-0000-0000-000000000aaa",
  kind: "audit",
  status: "proposed",
  payload: {
    action: "pause",
    items: [
      {
        id: "rule-1",
        merchant: "Netflix",
        amount: "200",
        frequency: "monthly",
        interval: 1,
        is_active: true,
      },
      {
        id: "rule-2",
        merchant: "Spotify",
        amount: "150",
        frequency: "monthly",
        interval: 1,
        is_active: true,
      },
      {
        id: "rule-3",
        merchant: "Gym",
        amount: "1500",
        frequency: "monthly",
        interval: 1,
        is_active: true,
      },
    ],
    recurring_ids: ["rule-1", "rule-2", "rule-3"],
  },
};

beforeEach(() => {
  mockedCommit.mockReset();
});
afterEach(() => {
  vi.clearAllMocks();
});

describe("AuditConfirm", () => {
  it("renders all items pre-checked", () => {
    render(<AuditConfirm proposal={PROPOSAL} />);
    expect(screen.getByText(/Pause 3 recurring rules/i)).toBeInTheDocument();
    const checkboxes = screen.getAllByRole("checkbox");
    expect(checkboxes).toHaveLength(3);
    expect(checkboxes.every((c) => (c as HTMLInputElement).checked)).toBe(true);
    expect(screen.getByText(/3 of 3 selected/i)).toBeInTheDocument();
  });

  it("toggles items off when checkbox clicked", () => {
    render(<AuditConfirm proposal={PROPOSAL} />);
    const netflix = screen.getByRole("checkbox", {
      name: /Pause Netflix/i,
    }) as HTMLInputElement;
    fireEvent.click(netflix);
    expect(netflix.checked).toBe(false);
    expect(screen.getByText(/2 of 3 selected/i)).toBeInTheDocument();
  });

  it("Save sends only the still-selected ids", () => {
    render(<AuditConfirm proposal={PROPOSAL} />);
    fireEvent.click(
      screen.getByRole("checkbox", { name: /Pause Spotify/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: /Pause 2/i }));
    expect(mockedCommit).toHaveBeenCalledWith(
      PROPOSAL.proposalId,
      { recurring_ids: ["rule-1", "rule-3"] },
    );
  });

  it("disables Save when nothing is selected", () => {
    render(<AuditConfirm proposal={PROPOSAL} />);
    for (const cb of screen.getAllByRole("checkbox")) {
      fireEvent.click(cb);
    }
    const save = screen.getByRole("button", { name: /Pause 0/i });
    expect((save as HTMLButtonElement).disabled).toBe(true);
  });

  it("collapses to confirmation banner on committed status", () => {
    render(
      <AuditConfirm
        proposal={{
          ...PROPOSAL,
          status: "committed",
        }}
      />,
    );
    expect(screen.getByText(/Paused/)).toBeInTheDocument();
  });
});
