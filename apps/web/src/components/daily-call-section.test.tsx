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
  updateMe: vi.fn(),
  listVoiceCalls: vi.fn(),
  startVoiceCall: vi.fn(),
}));

const setUserMock = vi.fn();
let userValue: Record<string, unknown> | null = null;

vi.mock("@/components/user-provider", () => ({
  useUser: () => ({ user: userValue, setUser: setUserMock }),
}));

import { listVoiceCalls, startVoiceCall, updateMe } from "@fivo/api";
import { DailyCallSection } from "./daily-call-section";

const mockUpdateMe = vi.mocked(updateMe);
const mockListCalls = vi.mocked(listVoiceCalls);
const mockStartCall = vi.mocked(startVoiceCall);

const baseUser = {
  id: "11111111-1111-1111-1111-111111111111",
  timezone: "Asia/Kolkata",
  phone_number: null,
  call_language: "en",
  daily_call_enabled: false,
  daily_call_time: null,
};

const call = {
  id: "22222222-2222-2222-2222-222222222222",
  session_id: null,
  trigger: "manual" as const,
  kind: "daily" as const,
  call_date: "2026-10-20",
  language: "hi",
  status: "completed",
  duration_seconds: 75,
  cost: 4.2,
  recording_url: null,
  error: null,
  created_at: "2026-10-20T15:30:00Z",
  expense_count: 2,
  expense_total: 164,
};

describe("DailyCallSection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    userValue = baseUser;
    mockListCalls.mockResolvedValue([]);
  });

  it("saves every opt-in: daily days, weekly review, what calls mention", async () => {
    mockUpdateMe.mockResolvedValue({
      ...baseUser,
      phone_number: "+919876543210",
      daily_call_enabled: true,
      weekly_review_enabled: true,
    } as never);
    render(<DailyCallSection />);

    fireEvent.change(screen.getByTestId("daily-call-phone"), {
      target: { value: "+919876543210" },
    });
    fireEvent.change(screen.getByTestId("daily-call-language"), {
      target: { value: "hi" },
    });
    // Daily check-in: on, 21:30, weekdays only (untick Sat + Sun).
    fireEvent.click(screen.getByTestId("daily-call-enabled"));
    fireEvent.change(screen.getByTestId("daily-call-time"), {
      target: { value: "21:30" },
    });
    fireEvent.click(screen.getByTestId("daily-call-day-5"));
    fireEvent.click(screen.getByTestId("daily-call-day-6"));
    // Weekly review: on, Saturday 18:00.
    fireEvent.click(screen.getByTestId("weekly-review-enabled"));
    fireEvent.change(screen.getByTestId("weekly-review-day"), { target: { value: "5" } });
    fireEvent.change(screen.getByTestId("weekly-review-time"), {
      target: { value: "18:00" },
    });
    // Calls skip the budget heads-up; ring again after an hour; streak off
    // (it's on by default).
    fireEvent.click(screen.getByTestId("call-budget-alerts"));
    fireEvent.click(screen.getByTestId("call-retry-enabled"));
    fireEvent.change(screen.getByTestId("call-retry-minutes"), { target: { value: "60" } });
    fireEvent.click(screen.getByTestId("streaks-enabled"));
    // Both off by default: budgets by voice, call stats.
    fireEvent.click(screen.getByTestId("call-budget-edits"));
    fireEvent.click(screen.getByTestId("call-stats-enabled"));
    fireEvent.click(screen.getByTestId("daily-call-save"));

    await waitFor(() =>
      expect(mockUpdateMe).toHaveBeenCalledWith({
        phone_number: "+919876543210",
        call_language: "hi",
        daily_call_enabled: true,
        daily_call_time: "21:30",
        daily_call_days: 0b0011111,
        weekly_review_enabled: true,
        weekly_review_day: 5,
        weekly_review_time: "18:00",
        call_goal_updates: true,
        call_budget_alerts: false,
        streaks_enabled: false,
        call_budget_edits: true,
        call_stats_enabled: true,
        call_retry_enabled: true,
        call_retry_minutes: 60,
      }),
    );
    const status = await screen.findByTestId("daily-call-status");
    expect(status).toHaveTextContent("a check-in on weekdays at 21:30");
    expect(status).toHaveTextContent("a review every Saturday at 18:00");
  });

  it("keeps calls off until there's a phone number", () => {
    render(<DailyCallSection />);
    expect(screen.getByTestId("daily-call-now")).toBeDisabled();
    expect(screen.getByTestId("daily-call-enabled")).toBeDisabled();
    expect(screen.getByTestId("weekly-review-enabled")).toBeDisabled();
    expect(screen.getByTestId("call-retry-enabled")).toBeDisabled();
    // The streak needs no phone.
    expect(screen.getByTestId("streaks-enabled")).not.toBeDisabled();
    expect(screen.getByTestId("daily-call-enabled")).toHaveAttribute("aria-checked", "false");
  });

  it("places a call, and lists no past calls here", async () => {
    userValue = { ...baseUser, phone_number: "+919876543210" };
    mockStartCall.mockResolvedValue({ ...call, status: "dialing" });
    render(<DailyCallSection />);

    fireEvent.click(screen.getByTestId("daily-call-now"));

    expect(await screen.findByTestId("daily-call-status")).toHaveTextContent("Pick up");
    expect(screen.queryByText("Recent calls")).toBeNull();
    expect(mockListCalls).not.toHaveBeenCalled();
  });

  it("lets a demo account choose what calls mention, without phone settings", async () => {
    userValue = { ...baseUser, is_demo: true };
    mockUpdateMe.mockResolvedValue({ ...baseUser, is_demo: true } as never);
    render(<DailyCallSection />);

    expect(screen.getByTestId("daily-call-demo")).toBeInTheDocument();
    expect(screen.queryByTestId("daily-call-phone")).toBeNull();
    expect(screen.queryByTestId("call-retry-enabled")).toBeNull();
    fireEvent.click(screen.getByTestId("call-goal-updates"));
    fireEvent.click(screen.getByTestId("daily-call-save"));
    await waitFor(() =>
      expect(mockUpdateMe).toHaveBeenCalledWith({
        call_goal_updates: false,
        call_budget_alerts: true,
        streaks_enabled: true,
        call_budget_edits: false,
        call_stats_enabled: false,
      }),
    );
  });

  it("surfaces a Bolna dial failure", async () => {
    userValue = { ...baseUser, phone_number: "+919876543210" };
    mockStartCall.mockResolvedValue({
      ...call,
      status: "error",
      error: "Bolna 400: invalid language",
    });
    render(<DailyCallSection />);

    fireEvent.click(screen.getByTestId("daily-call-now"));
    expect(await screen.findByTestId("daily-call-error")).toHaveTextContent(
      "invalid language",
    );
  });
});
