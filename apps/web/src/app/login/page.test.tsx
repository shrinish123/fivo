import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const routerReplace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: routerReplace }),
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
  login: vi.fn(),
  isAuthenticated: () => signedIn,
}));

// Whether a session (a real account's, or the demo's) is already open.
let signedIn = false;

import { login } from "@fivo/api";

import { markDemoSession } from "@/lib/account-state";
import LoginPage from "./page";

const mockLogin = vi.mocked(login);

describe("LoginPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockLogin.mockResolvedValue({} as never);
    signedIn = false;
    window.localStorage.clear();
  });

  it("sends someone already signed in on to the app", async () => {
    signedIn = true;
    render(<LoginPage />);
    await waitFor(() => expect(routerReplace).toHaveBeenCalledWith("/app"));
  });

  it("lets a demo visitor sign in to their own account", async () => {
    // Signed in, but to the sample account: "Sign in" must not bounce back.
    signedIn = true;
    markDemoSession();
    render(<LoginPage />);

    expect(await screen.findByLabelText(/email/i)).toBeInTheDocument();
    expect(routerReplace).not.toHaveBeenCalled();
  });

  it("submits when the user clicks the Sign in button", async () => {
    render(<LoginPage />);
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: "u@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/password/i, { selector: "input" }), {
      target: { value: "Sup3rSecret!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => {
      expect(mockLogin).toHaveBeenCalledWith({
        email: "u@example.com",
        password: "Sup3rSecret!",
      });
    });
  });

  it("submits when the user presses Enter in the password field", async () => {
    render(<LoginPage />);
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: "u@example.com" },
    });
    const password = screen.getByLabelText(/password/i, { selector: "input" }) as HTMLInputElement;
    fireEvent.change(password, { target: { value: "Sup3rSecret!" } });

    // Native form submit via Enter — emit a `submit` event on the form
    const form = password.closest("form")!;
    fireEvent.submit(form);

    await waitFor(() => {
      expect(mockLogin).toHaveBeenCalledWith({
        email: "u@example.com",
        password: "Sup3rSecret!",
      });
    });
  });
});
