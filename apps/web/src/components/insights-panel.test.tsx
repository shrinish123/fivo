import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", () => ({
  ApiError: class ApiError extends Error {
    constructor(
      public status: number,
      public code: string,
      message: string,
    ) {
      super(message);
    }
  },
  listInsights: vi.fn(),
  generateInsights: vi.fn(),
  updateInsightStatus: vi.fn(),
}));

import {
  generateInsights,
  listInsights,
  updateInsightStatus,
} from "@fivo/api";
import { InsightsPanel } from "./insights-panel";

const m = {
  list: vi.mocked(listInsights),
  generate: vi.mocked(generateInsights),
  update: vi.mocked(updateInsightStatus),
};

function makeInsight(id: string, title: string, impact = 100) {
  return {
    id,
    insight_type: "spending_pattern",
    title,
    description: "Stop spending so much on coffee.",
    impact_value: impact,
    impact_percentage: 12,
    category: "Coffee",
    action_type: "reduce_spending",
    status: "active" as const,
    data: null,
    created_at: "2026-05-21T10:00:00Z",
  };
}

describe("InsightsPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders the empty state when there are no active insights", async () => {
    m.list.mockResolvedValueOnce({ items: [] });
    render(<InsightsPanel currency="USD" />);
    expect(await screen.findByTestId("insights-empty")).toBeInTheDocument();
  });

  it("renders insights returned by listInsights", async () => {
    m.list.mockResolvedValueOnce({
      items: [
        makeInsight("11111111-1111-1111-1111-111111111111", "Top spend: Coffee"),
        makeInsight(
          "22222222-2222-2222-2222-222222222222",
          "Spending exceeds income",
          400,
        ),
      ],
    });
    render(<InsightsPanel currency="USD" />);
    const cards = await screen.findAllByTestId("insight-card");
    expect(cards).toHaveLength(2);
    expect(screen.getByText(/Top spend: Coffee/)).toBeInTheDocument();
  });

  it("replaces the list when Generate succeeds", async () => {
    m.list.mockResolvedValueOnce({ items: [] });
    m.generate.mockResolvedValueOnce({
      generated: 1,
      items: [
        makeInsight("33333333-3333-3333-3333-333333333333", "Generated tip"),
      ],
    });

    render(<InsightsPanel currency="USD" />);
    fireEvent.click(await screen.findByTestId("insights-generate"));

    expect(await screen.findByText(/Generated tip/)).toBeInTheDocument();
    expect(m.generate).toHaveBeenCalledOnce();
  });

  it("removes a card optimistically on dismiss", async () => {
    const a = makeInsight("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "First");
    const b = makeInsight("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "Second");
    m.list.mockResolvedValueOnce({ items: [a, b] });
    m.update.mockResolvedValueOnce({ ...a, status: "dismissed" });

    render(<InsightsPanel currency="USD" />);
    const cards = await screen.findAllByTestId("insight-card");
    expect(cards).toHaveLength(2);

    const dismissButtons = screen.getAllByTestId("insight-dismiss");
    fireEvent.click(dismissButtons[0]);

    await waitFor(() => {
      expect(screen.getAllByTestId("insight-card")).toHaveLength(1);
    });
    expect(m.update).toHaveBeenCalledWith(a.id, "dismissed");
  });
});
