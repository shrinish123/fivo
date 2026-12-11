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
  listAccounts: vi.fn(),
  listVoiceCalls: vi.fn().mockResolvedValue([]),
  startVoiceCall: vi.fn(),
  listSharing: vi.fn().mockResolvedValue([]),
  setSharing: vi.fn(),
}));

const setUserMock = vi.fn();
const logoutMock = vi.fn();
let userValue: Record<string, unknown> | null = null;

vi.mock("@/components/user-provider", () => ({
  useUser: () => ({
    user: userValue,
    loading: false,
    logout: logoutMock,
    setUser: setUserMock,
    refreshUser: vi.fn(),
  }),
}));

import { listAccounts, updateMe } from "@fivo/api";

import { ThemeProvider } from "@/components/theme-provider";

import SettingsPage from "./page";

const mockUpdateMe = vi.mocked(updateMe);
const mockListAccounts = vi.mocked(listAccounts);

const baseUser = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "shrinish@example.com",
  first_name: "Shrinish",
  last_name: "Iyer",
  full_name: "Shrinish Iyer",
  tier: "free",
  preferred_currency: "INR",
  timezone: "Asia/Kolkata",
  avatar_url: null,
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

describe("SettingsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    userValue = baseUser;
    mockListAccounts.mockResolvedValue([
      {
        id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        user_id: baseUser.id,
        name: "Cash",
        account_type: "wallet",
        bank_name: null,
        mask_last4: null,
        currency: "INR",
        balance: "1000",
        is_primary: true,
        is_active: true,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      },
    ] as never);
  });

  it("renders preferences pre-filled and locks currency", async () => {
    render(<SettingsPage />);
    expect(
      await screen.findByTestId("settings-currency-locked"),
    ).toHaveTextContent("INR");
    expect(
      (screen.getByTestId("settings-timezone")) as HTMLSelectElement,
    ).toHaveValue("Asia/Kolkata");
    // No editable currency control
    expect(screen.queryByTestId("settings-currency")).toBeNull();
  });

  it("saves only timezone — never sends preferred_currency", async () => {
    const updated = { ...baseUser, timezone: "UTC" };
    mockUpdateMe.mockResolvedValueOnce(updated as never);

    render(<SettingsPage />);
    fireEvent.change(await screen.findByTestId("settings-timezone"), {
      target: { value: "UTC" },
    });
    fireEvent.click(screen.getByTestId("settings-save"));

    await waitFor(() => {
      expect(mockUpdateMe).toHaveBeenCalledWith({ timezone: "UTC" });
    });
    expect(mockUpdateMe.mock.calls[0][0]).not.toHaveProperty(
      "preferred_currency",
    );
    expect(setUserMock).toHaveBeenCalledWith(updated);
    expect(await screen.findByTestId("settings-status")).toHaveTextContent(
      /saved/i,
    );
  });

  it("renders the user's accounts", async () => {
    render(<SettingsPage />);
    const rows = await screen.findAllByTestId("account-row");
    expect(rows).toHaveLength(1);
    expect(rows[0]).toHaveTextContent("Cash");
    expect(rows[0]).toHaveTextContent("Primary");
  });

  it("offers the eight themes and saves the one picked, apart from the mode", async () => {
    localStorage.clear();
    document.documentElement.removeAttribute("data-look");
    render(
      <ThemeProvider>
        <SettingsPage />
      </ThemeProvider>,
    );
    const themes = screen.getByRole("group", { name: "Theme" });
    expect(themes.querySelectorAll("button")).toHaveLength(8);
    // Nothing saved: Ember, the default, is the one selected.
    expect(screen.getByTestId("settings-look-ember")).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(screen.getByTestId("settings-look-graphite"));
    expect(screen.getByTestId("settings-look-graphite")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("settings-look-ember")).toHaveAttribute("aria-pressed", "false");
    expect(localStorage.getItem("fivo:look")).toBe("graphite");
    expect(document.documentElement.getAttribute("data-look")).toBe("graphite");

    fireEvent.click(screen.getByTestId("settings-theme-light"));
    expect(localStorage.getItem("fivo:theme")).toBe("light");
    expect(localStorage.getItem("fivo:look")).toBe("graphite");
    expect(screen.getByRole("group", { name: "Mode" }).querySelectorAll("button")).toHaveLength(3);
  });

  it("signs the user out when the sign-out button is clicked", async () => {
    render(<SettingsPage />);
    fireEvent.click(await screen.findByTestId("settings-logout"));
    expect(logoutMock).toHaveBeenCalledOnce();
  });
});
