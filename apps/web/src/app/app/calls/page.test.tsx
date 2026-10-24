import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", () => ({
  ApiError: class ApiError extends Error {},
  listVoiceCalls: vi.fn(),
  getVoiceCall: vi.fn(),
}));

let searchId: string | null = null;
const replaceMock = vi.fn();
vi.mock("next/navigation", () => ({
  useSearchParams: () => ({ get: () => searchId }),
  useRouter: () => ({ replace: replaceMock }),
}));

vi.mock("@/components/user-provider", () => ({
  useUser: () => ({ user: { preferred_currency: "INR" } }),
}));

import { getVoiceCall, listVoiceCalls } from "@fivo/api";
import CallsPage from "./page";

const mockList = vi.mocked(listVoiceCalls);
const mockGet = vi.mocked(getVoiceCall);

const base = {
  session_id: null,
  trigger: "manual" as const,
  kind: "daily" as const,
  call_date: "2026-10-21",
  language: "en",
  status: "completed",
  duration_seconds: 43,
  cost: 6,
  recording_url: "https://example.com/r.mp3",
  error: null,
  created_at: "2026-10-20T22:56:00Z",
  expense_count: 2,
  expense_total: 164,
};
const latest = { ...base, id: "11111111-1111-1111-1111-111111111111" };
const older = {
  ...base,
  id: "22222222-2222-2222-2222-222222222222",
  created_at: "2026-10-19T22:56:00Z",
  expense_count: 0,
  expense_total: 0,
};

describe("CallsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    searchId = null;
    mockList.mockResolvedValue([latest, older]);
    mockGet.mockImplementation(async (id: string) => ({
      ...(id === latest.id ? latest : older),
      transcript: [
        { role: "assistant", text: "What did you spend on today?" },
        { role: "user", text: "Metro 64 and ice cream 100" },
      ],
      transactions:
        id === latest.id
          ? [
              {
                id: "33333333-3333-3333-3333-333333333333",
                merchant_name: "Metro",
                amount: 64,
                transaction_type: "expense",
                category: "Transport",
                occurred_at: "2026-10-20T22:57:00Z",
              },
            ]
          : [],
    }));
  });

  it("opens the newest call by default with transcript, saved expenses and recording", async () => {
    render(<CallsPage />);
    const detail = await screen.findByTestId("call-detail");
    expect(await within(detail).findByTestId("call-transcript")).toHaveTextContent(
      "Metro 64 and ice cream 100",
    );
    expect(within(detail).getByTestId("call-transactions")).toHaveTextContent("Metro");
    expect(within(detail).getByTestId("call-recording")).toHaveAttribute(
      "src",
      "https://example.com/r.mp3",
    );
    expect(mockGet).toHaveBeenCalledWith(latest.id);
    expect(screen.getAllByTestId("call-row")[0]).toHaveTextContent("2 saved");
  });

  it("opens the call named in ?id=", async () => {
    searchId = older.id;
    render(<CallsPage />);
    expect(
      await screen.findByText("Nothing was saved on this call."),
    ).toBeInTheDocument();
    expect(mockGet).toHaveBeenCalledWith(older.id);
  });
});
