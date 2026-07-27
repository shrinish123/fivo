import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn() }),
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
  isAuthenticated: () => false,
}));

import { signup } from "@fivo/api";
import SignupPage from "./page";

const mockSignup = vi.mocked(signup);

describe("SignupPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockSignup.mockResolvedValue({} as never);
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
        preferred_currency: "USD",
      });
    });
  });
});
