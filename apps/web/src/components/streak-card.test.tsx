import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", () => ({ getStreak: vi.fn() }));

let userValue: Record<string, unknown> | null = null;
vi.mock("@/components/user-provider", () => ({
  useUser: () => ({ user: userValue }),
}));

import { getStreak } from "@fivo/api";

import { StreakCard } from "./streak-card";

const mockGetStreak = vi.mocked(getStreak);

const days = Array.from({ length: 14 }, (_, i) => ({
  date: `2026-10-${String(11 + i).padStart(2, "0")}`,
  status: (i === 13 ? "today" : i === 5 ? "missed" : i === 6 ? "off" : "done") as
    | "done"
    | "missed"
    | "off"
    | "today",
}));

describe("StreakCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGetStreak.mockResolvedValue({ current: 6, best: 9, today_done: false, days });
  });

  it("stays hidden and fetches nothing when the streak is turned off", () => {
    userValue = { streaks_enabled: false };
    const { container } = render(<StreakCard />);
    expect(container).toBeEmptyDOMElement();
    expect(mockGetStreak).not.toHaveBeenCalled();
  });

  it("shows the run, the best, and two weeks of days (on by default)", async () => {
    userValue = {};
    render(<StreakCard />);
    expect(await screen.findByTestId("streak-current")).toHaveTextContent("6");
    const card = screen.getByTestId("streak");
    expect(card).toHaveTextContent("Best 9");
    expect(card).toHaveTextContent("to keep it going");
    await waitFor(() => expect(card.querySelectorAll("li")).toHaveLength(14));
    expect(card.querySelectorAll('li[data-status="off"]')).toHaveLength(1);
  });
});
