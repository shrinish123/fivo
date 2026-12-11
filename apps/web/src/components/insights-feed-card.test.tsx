import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", () => ({ getInsightsFeed: vi.fn() }));
vi.mock("./user-provider", () => ({ useUser: () => ({ user: { preferred_currency: "INR" } }) }));

import { getInsightsFeed } from "@fivo/api";

import { InsightsFeedCard, moneyInText } from "./insights-feed-card";

const feed = vi.mocked(getInsightsFeed);
const INSIGHT = {
  id: "00000000-0000-0000-0000-000000000001",
  insight_type: "spending_pattern",
  title: "Housing is most of your spending",
  description: "₹15,000 of ₹23,839 this month.",
};

beforeEach(() => {
  vi.useFakeTimers();
  feed.mockReset();
});
afterEach(() => {
  vi.useRealTimers();
});

/** Let the pending request resolve and React render it. */
const settle = () => act(async () => void (await Promise.resolve()));

describe("InsightsFeedCard", () => {
  it("shows insights as soon as the server has them", async () => {
    feed.mockResolvedValue({ items: [INSIGHT], age_seconds: 10, refreshing: false } as never);

    render(<InsightsFeedCard />);
    await settle();

    expect(screen.getByText(INSIGHT.title)).toBeInTheDocument();
    expect(feed).toHaveBeenCalledTimes(1);
  });

  it("asks again while the server is still writing the first insights", async () => {
    // The feed answers at once; the insights are written in the background.
    feed
      .mockResolvedValueOnce({ items: [], age_seconds: null, refreshing: true } as never)
      .mockResolvedValueOnce({ items: [INSIGHT], age_seconds: 0, refreshing: false } as never);

    render(<InsightsFeedCard />);
    await settle();
    expect(screen.getByTestId("insights-feed-writing")).toBeInTheDocument();

    await act(async () => void (await vi.advanceTimersByTimeAsync(4000)));

    expect(screen.getByText(INSIGHT.title)).toBeInTheDocument();
    expect(feed).toHaveBeenCalledTimes(2);
    // Nothing more is on its way, so it stops asking.
    await act(async () => void (await vi.advanceTimersByTimeAsync(20000)));
    expect(feed).toHaveBeenCalledTimes(2);
  });

  it("stops promising when the insights never come", async () => {
    // The model is slow or down: every answer says "still writing".
    feed.mockResolvedValue({ items: [], age_seconds: null, refreshing: true } as never);

    const { container } = render(<InsightsFeedCard />);
    await settle();
    expect(screen.getByTestId("insights-feed-writing")).toBeInTheDocument();

    await act(async () => void (await vi.advanceTimersByTimeAsync(120000)));

    // It asked for about a minute, then left it for the next visit.
    expect(feed).toHaveBeenCalledTimes(7);
    expect(container.firstChild).toBeNull();
  });

  it("stops asking when it is closed", async () => {
    feed.mockResolvedValue({ items: [], age_seconds: null, refreshing: true } as never);

    const { unmount } = render(<InsightsFeedCard />);
    await settle();
    unmount();
    await act(async () => void (await vi.advanceTimersByTimeAsync(120000)));

    expect(feed).toHaveBeenCalledTimes(1);
  });

  it("keeps the insights on screen when a repeat ask fails", async () => {
    feed
      .mockResolvedValueOnce({ items: [INSIGHT], age_seconds: 900, refreshing: true } as never)
      .mockRejectedValueOnce(new Error("network"));

    render(<InsightsFeedCard />);
    await settle();
    expect(screen.getByTestId("insights-feed-refreshing")).toBeInTheDocument();

    await act(async () => void (await vi.advanceTimersByTimeAsync(4000)));

    expect(screen.getByText(INSIGHT.title)).toBeInTheDocument();
    expect(screen.queryByTestId("insights-feed-refreshing")).toBeNull();
    await act(async () => void (await vi.advanceTimersByTimeAsync(60000)));
    expect(feed).toHaveBeenCalledTimes(2);
  });

  it("keeps the insights up while Home refreshes, and when that refresh fails", async () => {
    const NEWER = { ...INSIGHT, id: "00000000-0000-0000-0000-000000000009", title: "Dining is up this week" };
    let land: (v: unknown) => void = () => {};
    feed
      .mockResolvedValueOnce({ items: [INSIGHT], age_seconds: 10, refreshing: false } as never)
      .mockReturnValueOnce(new Promise((resolve) => (land = resolve)) as never)
      .mockRejectedValueOnce(new Error("network"));

    const view = render(<InsightsFeedCard refreshKey={0} />);
    await settle();
    expect(screen.getByText(INSIGHT.title)).toBeInTheDocument();

    // A refresh is on its way: no "Loading…", the last insights stay.
    view.rerender(<InsightsFeedCard refreshKey={1} />);
    await settle();
    expect(screen.getByText(INSIGHT.title)).toBeInTheDocument();
    expect(screen.queryByText("Loading…")).toBeNull();

    await act(async () => land({ items: [NEWER], age_seconds: 0, refreshing: false }));
    expect(screen.getByText(NEWER.title)).toBeInTheDocument();

    // The next refresh fails: what was showing stays.
    view.rerender(<InsightsFeedCard refreshKey={2} />);
    await settle();
    expect(screen.getByText(NEWER.title)).toBeInTheDocument();
  });

  it("stays on the page through a refresh while the first insights are still being written", async () => {
    feed
      .mockResolvedValueOnce({ items: [], age_seconds: null, refreshing: true } as never)
      .mockReturnValueOnce(new Promise(() => {}) as never);

    const view = render(<InsightsFeedCard refreshKey={0} />);
    await settle();
    expect(screen.getByTestId("insights-feed-writing")).toBeInTheDocument();

    // Home refreshes before they arrive: the card must not come and go.
    view.rerender(<InsightsFeedCard refreshKey={1} />);
    await settle();
    expect(screen.getByTestId("insights-feed")).toBeInTheDocument();
    expect(screen.getByTestId("insights-feed-writing")).toBeInTheDocument();
  });

  it("stays off the page when the very first ask fails", async () => {
    feed.mockRejectedValue(new Error("network"));

    const { container } = render(<InsightsFeedCard />);
    await settle();

    expect(container.firstChild).toBeNull();
  });

  it("stays off the page when there is nothing and nothing is coming", async () => {
    feed.mockResolvedValue({ items: [], age_seconds: null, refreshing: false } as never);

    const { container } = render(<InsightsFeedCard />);
    await settle();

    expect(container.firstChild).toBeNull();
  });
});

describe("InsightsFeedCard rows", () => {
  it("shows the tone and the amount at a glance", async () => {
    feed.mockResolvedValue({
      items: [
        {
          ...INSIGHT,
          title: "Housing dominates expenses",
          description: "Housing accounts for INR 15000 (63% of total spending).",
          impact_value: 15000,
          impact_percentage: 63,
          action_type: "reduce_spending",
        },
        {
          ...INSIGHT,
          id: "00000000-0000-0000-0000-000000000002",
          insight_type: "budget_alert",
          title: "Food & Dining budget underused",
          description: "Only INR3241 spent versus INR6,000.",
          impact_value: 2759,
          // One of the four actions the writer offers (insight_service.py).
          action_type: "rebalance",
        },
        {
          ...INSIGHT,
          id: "00000000-0000-0000-0000-000000000003",
          insight_type: "savings_opportunity",
          title: "Cook twice a week",
          description: "Could save INR 1,200, about a fifth of dining.",
          impact_value: 1200,
          action_type: null,
        },
      ],
      age_seconds: 10,
      refreshing: false,
    } as never);
    render(<InsightsFeedCard />);
    await settle();

    const [housing, food, saving] = screen.getAllByTestId("insight-feed-item");
    expect(housing.dataset.tone).toBe("watch");
    // A budget alert is something to watch whatever its action: nothing the
    // writer sends says "this one is good news".
    expect(food.dataset.tone).toBe("watch");
    expect(saving.dataset.tone).toBe("good");
    // Good news wears the colour every theme keeps for "going well", not
    // primary, which is plain ink in Ember.
    expect(saving.querySelector("[aria-hidden]")!.getAttribute("style")).toContain("--color-budget-ok");
    expect(saving).toHaveTextContent("Could save ₹1,200, about a fifth of dining.");
    expect(screen.getAllByTestId("insight-amount").map((e) => e.textContent)).toEqual(["₹15,000", "₹2,759", "₹1,200"]);
    // No share bar: the writer's percentage doesn't always match its own sentence.
    expect(screen.queryByTestId("insight-share")).not.toBeInTheDocument();
    expect(housing).toHaveTextContent("Housing accounts for ₹15,000 (63% of total spending).");
    expect(food).toHaveTextContent("Only ₹3,241 spent versus ₹6,000.");
  });
});

describe("moneyInText", () => {
  it("writes amounts the way the app does", () => {
    expect(moneyInText("INR 15000 and INR1,272.50, USD 40")).toBe("₹15,000 and ₹1,272.50, $40");
    expect(moneyInText("63% of INR23728")).toBe("63% of ₹23,728");
    expect(moneyInText("no money here")).toBe("no money here");
  });

  it("leaves the comma after an amount where it was", () => {
    expect(moneyInText("You spent INR 15,000, up from INR 9000, last month")).toBe(
      "You spent ₹15,000, up from ₹9,000, last month",
    );
    expect(moneyInText("INR 1,50,000.")).toBe("₹150,000.");
  });
});
