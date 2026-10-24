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

  it("saves phone, language, time and the daily toggle", async () => {
    mockUpdateMe.mockResolvedValue({
      ...baseUser,
      phone_number: "+919876543210",
      call_language: "hi",
      daily_call_enabled: true,
      daily_call_time: "21:30:00",
    } as never);
    render(<DailyCallSection />);

    fireEvent.change(screen.getByTestId("daily-call-phone"), {
      target: { value: "+919876543210" },
    });
    fireEvent.change(screen.getByTestId("daily-call-language"), {
      target: { value: "hi" },
    });
    fireEvent.change(screen.getByTestId("daily-call-time"), {
      target: { value: "21:30" },
    });
    fireEvent.click(screen.getByTestId("daily-call-enabled"));
    fireEvent.click(screen.getByTestId("daily-call-save"));

    await waitFor(() =>
      expect(mockUpdateMe).toHaveBeenCalledWith({
        phone_number: "+919876543210",
        call_language: "hi",
        daily_call_time: "21:30",
        daily_call_enabled: true,
      }),
    );
    expect(await screen.findByTestId("daily-call-status")).toHaveTextContent(
      "every day at 21:30",
    );
  });

  it("disables 'Call me now' until a phone number is saved", () => {
    render(<DailyCallSection />);
    expect(screen.getByTestId("daily-call-now")).toBeDisabled();
    expect(screen.getByTestId("daily-call-enabled")).toBeDisabled();
  });

  it("places a call and shows recent calls", async () => {
    userValue = { ...baseUser, phone_number: "+919876543210" };
    mockStartCall.mockResolvedValue({ ...call, status: "dialing" });
    mockListCalls.mockResolvedValueOnce([]).mockResolvedValueOnce([call]);
    render(<DailyCallSection />);

    fireEvent.click(screen.getByTestId("daily-call-now"));

    expect(await screen.findByTestId("daily-call-status")).toHaveTextContent(
      "pick up",
    );
    const row = await screen.findByTestId("daily-call-row");
    expect(row).toHaveTextContent("Completed · 1m 15s");
    expect(row).toHaveTextContent("2 saved");
    expect(row.getAttribute("href")).toContain(`/app/calls`);
    expect(row.getAttribute("href")).toContain(`?id=${call.id}`);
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
