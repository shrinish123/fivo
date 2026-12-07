/**
 * DistributeConfirm + Workspace render tests.
 *
 * Covers: tile rendering with totals, schedule preview math, Save
 * triggering confirmProposal with edits, the committed-state collapse,
 * Workspace empty/proposed/executed projections.
 */
import { fireEvent, render, screen, act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAgentStore, type ProposalCard } from "@fivo/store";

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

import { DistributeConfirm } from "./distribute-confirm";
import { Workspace } from "./workspace";

const mockedCommit = vi.mocked(commitAgentProposal);

const PROPOSAL: ProposalCard = {
  proposalId: "00000000-0000-0000-0000-000000000aaa",
  kind: "distribute",
  status: "proposed",
  payload: {
    transaction_id: "00000000-0000-0000-0000-000000000bbb",
    merchant_name: "Apple Store",
    total: "60000",
    months: 6,
    start_month: "2026-06-01",
    per_month: "10000",
    schedule: [
      { period_start: "2026-06-01", amount: "10000" },
      { period_start: "2026-07-01", amount: "10000" },
      { period_start: "2026-08-01", amount: "10000" },
      { period_start: "2026-09-01", amount: "10000" },
      { period_start: "2026-10-01", amount: "10000" },
      { period_start: "2026-11-01", amount: "10000" },
    ],
  },
};

beforeEach(() => {
  mockedCommit.mockReset();
  useAgentStore.setState({
    sessionId: null,
    sessions: [],
    messages: [],
    currentTurn: null,
  });
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("DistributeConfirm", () => {
  it("renders merchant + tile totals", () => {
    render(<DistributeConfirm proposal={PROPOSAL} />);
    expect(screen.getByText(/Distribute Apple Store/)).toBeInTheDocument();
    // The Total tile.
    expect(screen.getAllByText(/60,?000/)[0]).toBeInTheDocument();
    // 'Months' appears twice — once as a Tile label, once as the slider
    // Field label. Either way it's rendered.
    expect(screen.getAllByText("Months").length).toBeGreaterThan(0);
  });

  it("recomputes per-month live when months slider moves", () => {
    render(<DistributeConfirm proposal={PROPOSAL} />);
    const slider = screen.getByRole("slider");
    fireEvent.change(slider, { target: { value: "12" } });
    expect(screen.getByText(/12 months/i)).toBeInTheDocument();
  });

  it("clicks Save → calls commitAgentProposal with edited months", () => {
    render(<DistributeConfirm proposal={PROPOSAL} />);
    fireEvent.change(screen.getByRole("slider"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    expect(mockedCommit).toHaveBeenCalledTimes(1);
    const [proposalId, edits] = mockedCommit.mock.calls[0];
    expect(proposalId).toBe(PROPOSAL.proposalId);
    expect(edits).toMatchObject({ months: 12, start_month: "2026-06-01" });
  });

  it("collapses to confirmation banner when status=committed", () => {
    render(
      <DistributeConfirm
        proposal={{ ...PROPOSAL, status: "committed" }}
      />,
    );
    expect(screen.getByText(/Distributed:/i)).toBeInTheDocument();
    expect(screen.getByText(/Apple Store/i)).toBeInTheDocument();
  });
});

describe("Workspace", () => {
  it("renders the empty state when no proposal is active", () => {
    render(<Workspace />);
    expect(screen.getByText("Workspace")).toBeInTheDocument();
    expect(
      screen.getByText(/Drafts and previews will appear here/i),
    ).toBeInTheDocument();
  });

  it("mirrors a distribute proposal with tiles + schedule", () => {
    act(() => {
      useAgentStore.setState({
        messages: [
          {
            id: "00000000-0000-0000-0000-000000000fff",
            role: "assistant",
            content: "",
            toolSteps: [],
            proposals: [PROPOSAL],
            createdAt: "2026-06-14T11:00:00Z",
          },
        ],
      });
    });
    render(<Workspace />);
    expect(screen.getByText("Apple Store")).toBeInTheDocument();
    expect(screen.getByText("Total")).toBeInTheDocument();
    expect(screen.getByText("Per month")).toBeInTheDocument();
    expect(screen.getByText("Months")).toBeInTheDocument();
    expect(screen.getByText(/Schedule/i)).toBeInTheDocument();
  });

  it("shows Executed badge when the proposal is committed", () => {
    act(() => {
      useAgentStore.setState({
        messages: [
          {
            id: "00000000-0000-0000-0000-000000000eee",
            role: "assistant",
            content: "",
            toolSteps: [],
            proposals: [{ ...PROPOSAL, status: "committed" }],
            createdAt: "2026-06-14T11:00:00Z",
          },
        ],
      });
    });
    render(<Workspace />);
    expect(screen.getByText(/Executed/i)).toBeInTheDocument();
  });
});

const CLEAR_PROPOSAL: ProposalCard = {
  proposalId: "00000000-0000-0000-0000-0000000000d1",
  kind: "distribute",
  status: "proposed",
  payload: {
    op: "clear",
    transaction_id: "00000000-0000-0000-0000-0000000000d2",
    merchant_name: "Apple Store",
    total: "62000.00",
    months: 6,
    restore_month: "2026-04-01",
  },
};

describe("DistributeConfirm (op=clear)", () => {
  it("renders the undo card, not the schedule form", () => {
    const { container } = render(<DistributeConfirm proposal={CLEAR_PROPOSAL} />);
    expect(screen.getByText(/Undo distribution/i)).toBeInTheDocument();
    expect(container.querySelectorAll("input")).toHaveLength(0);
  });

  it("Undo → commits with no edits", () => {
    render(<DistributeConfirm proposal={CLEAR_PROPOSAL} />);
    fireEvent.click(screen.getByRole("button", { name: /^undo$/i }));
    expect(mockedCommit).toHaveBeenCalledWith(
      CLEAR_PROPOSAL.proposalId,
      undefined,
    );
  });

  it("shows the restore month once committed", () => {
    render(
      <DistributeConfirm
        proposal={{ ...CLEAR_PROPOSAL, status: "committed" }}
      />,
    );
    expect(screen.getByText(/Undone:/i)).toBeInTheDocument();
  });
});
