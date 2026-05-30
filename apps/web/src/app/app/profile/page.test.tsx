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
}));

const setUserMock = vi.fn();
const logoutMock = vi.fn();
let userValue: Record<string, unknown> | null = null;
let loadingValue = false;

vi.mock("@/components/user-provider", () => ({
  useUser: () => ({
    user: userValue,
    loading: loadingValue,
    logout: logoutMock,
    setUser: setUserMock,
    refreshUser: vi.fn(),
  }),
}));

import { updateMe } from "@fivo/api";
import ProfilePage from "./page";

const mockUpdateMe = vi.mocked(updateMe);

function setUser(u: Record<string, unknown> | null) {
  userValue = u;
}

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

describe("ProfilePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setUser(baseUser);
    loadingValue = false;
  });

  it("renders pre-filled values and locks currency", async () => {
    render(<ProfilePage />);
    expect(await screen.findByTestId("profile-email")).toHaveTextContent(
      "shrinish@example.com",
    );
    expect(
      (screen.getByTestId("profile-first-name") as HTMLInputElement).value,
    ).toBe("Shrinish");
    expect(screen.getByTestId("profile-currency-locked")).toHaveTextContent(
      "INR",
    );
    expect(screen.queryByTestId("profile-currency")).toBeNull();
  });

  it("saves name fields but never sends preferred_currency", async () => {
    const updated = { ...baseUser, first_name: "Shrini" };
    mockUpdateMe.mockResolvedValueOnce(updated as never);

    render(<ProfilePage />);
    fireEvent.change(await screen.findByTestId("profile-first-name"), {
      target: { value: "Shrini" },
    });
    fireEvent.click(screen.getByTestId("profile-save"));

    await waitFor(() => {
      expect(mockUpdateMe).toHaveBeenCalledWith({
        first_name: "Shrini",
        last_name: "Iyer",
      });
    });
    expect(mockUpdateMe.mock.calls[0][0]).not.toHaveProperty(
      "preferred_currency",
    );
    expect(setUserMock).toHaveBeenCalledWith(updated);
    expect(await screen.findByTestId("profile-status")).toHaveTextContent(
      /Saved/i,
    );
  });

  it("surfaces an ApiError as the visible error", async () => {
    const { ApiError } = await import("@fivo/api");
    mockUpdateMe.mockRejectedValueOnce(new ApiError(400, "BAD", "Bad name"));
    render(<ProfilePage />);
    fireEvent.click(await screen.findByTestId("profile-save"));
    expect(await screen.findByTestId("profile-error")).toHaveTextContent(
      "Bad name",
    );
  });

  it("shows a loading state when the user is still being fetched", () => {
    loadingValue = true;
    setUser(null);
    render(<ProfilePage />);
    expect(screen.getByText(/Loading/)).toBeInTheDocument();
  });
});
