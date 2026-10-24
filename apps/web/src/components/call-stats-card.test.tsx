import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mockGetStats = vi.fn();
let userValue: Record<string, unknown> | null = null;

vi.mock("@fivo/api", () => ({ getCallStats: () => mockGetStats() }));
vi.mock("@/components/user-provider", () => ({ useUser: () => ({ user: userValue }) }));

import { CallStatsCard } from "./call-stats-card";

const stats = {
  days: 30,
  calls: 6,
  answered: 5,
  answer_rate: 0.83,
  avg_seconds: 63,
  items_logged: 9,
  items_per_call: 1.8,
  days_logged: 12,
  by_kind: { daily: 3, review: 1, reminder: 1 },
};

describe("CallStatsCard", () => {
  beforeEach(() => {
    mockGetStats.mockReset().mockResolvedValue(stats);
  });

  it("stays hidden, and fetches nothing, until Settings turns it on", () => {
    userValue = { call_stats_enabled: false };
    render(<CallStatsCard />);
    expect(screen.queryByTestId("call-stats")).toBeNull();
    expect(mockGetStats).not.toHaveBeenCalled();
  });

  it("shows the last 30 days when on", async () => {
    userValue = { call_stats_enabled: true };
    render(<CallStatsCard />);
    expect(await screen.findByTestId("call-stats-answer-rate")).toHaveTextContent("83%");
    expect(screen.getByText("5 of 6")).toBeInTheDocument();
    expect(screen.getByText("1m 3s")).toBeInTheDocument();
    expect(screen.getByText("3 check-ins · 1 review · 1 reminder")).toBeInTheDocument();
  });
});
