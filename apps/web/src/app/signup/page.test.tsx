import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
}));

// The real demo flag (it lives in localStorage); only the reset is watched.
const clearAccountState = vi.fn();
vi.mock("@/lib/account-state", async (original) => ({
  ...(await original<typeof import("@/lib/account-state")>()),
  clearAccountState: () => clearAccountState(),
}));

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
  signup: vi.fn(),
  isAuthenticated: () => signedIn,
}));

// Whether a session (a real account's, or the demo's) is already open.
let signedIn = false;

import { signup } from "@fivo/api";

import { markDemoSession } from "@/lib/account-state";
import SignupPage from "./page";

const mockSignup = vi.mocked(signup);

describe("SignupPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockSignup.mockResolvedValue({} as never);
    signedIn = false;
    window.localStorage.clear();
  });

  it("sends someone already signed in back to the app", async () => {
    signedIn = true;
    render(<SignupPage />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/app"));
  });

  it("lets a demo visitor through to make a real account", async () => {
    // "Create your account" on the demo card: signed in, but to a sample account.
    signedIn = true;
    markDemoSession();
    render(<SignupPage />);

    expect(await screen.findByText(/the demo's sample data stays in the demo/i)).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });

  it("drops the previous account's state once the new one is made", async () => {
    render(<SignupPage />);
    fireEvent.change(screen.getByLabelText(/first name/i), { target: { value: "S" } });
    fireEvent.change(screen.getByLabelText(/last name/i), { target: { value: "I" } });
    fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "u@example.com" } });
    const password = screen.getByLabelText(/password/i, { selector: "input" });
    fireEvent.change(password, { target: { value: "Sup3rSecret!" } });
    fireEvent.submit(password.closest("form")!);

    await waitFor(() => expect(clearAccountState).toHaveBeenCalled());
    expect(replace).toHaveBeenCalledWith("/app");
  });

  it("submits the form when Enter is pressed in any field", async () => {
    render(<SignupPage />);
    fireEvent.change(screen.getByLabelText(/first name/i), {
      target: { value: "S" },
    });
    fireEvent.change(screen.getByLabelText(/last name/i), {
      target: { value: "I" },
    });
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: "u@example.com" },
    });
    const password = screen.getByLabelText(/password/i, { selector: "input" }) as HTMLInputElement;
    fireEvent.change(password, { target: { value: "Sup3rSecret!" } });

    fireEvent.submit(password.closest("form")!);

    await waitFor(() => {
      expect(mockSignup).toHaveBeenCalledWith({
        email: "u@example.com",
        password: "Sup3rSecret!",
        first_name: "S",
        last_name: "I",
      });
    });
  });
});
