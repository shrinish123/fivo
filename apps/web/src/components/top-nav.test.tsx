import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const logoutMock = vi.fn();
vi.mock("./user-provider", () => ({
  useUser: () => ({
    user: {
      first_name: "Shrinish",
      last_name: "Iyer",
      full_name: "Shrinish Iyer",
      tier: "free",
    },
    loading: false,
    logout: logoutMock,
    setUser: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

import { TopNav } from "./top-nav";

describe("TopNav", () => {
  it("renders Profile and Settings as real navigable links", () => {
    render(<TopNav onOpenNav={() => {}} />);

    const profile = screen.getByTestId("topnav-profile");
    expect(profile).toBeInTheDocument();
    expect(profile.tagName).toBe("A");
    expect(profile.getAttribute("href")).toBe("/app/profile");

    const settings = screen.getByTestId("topnav-settings");
    expect(settings.tagName).toBe("A");
    expect(settings.getAttribute("href")).toBe("/app/settings");
  });

  it("opens a notifications popover on click and shows a placeholder message", () => {
    render(<TopNav onOpenNav={() => {}} />);
    expect(screen.queryByTestId("notifications-popover")).toBeNull();
    fireEvent.click(screen.getByTestId("topnav-notifications"));
    expect(screen.getByTestId("notifications-popover")).toBeInTheDocument();
    expect(
      screen.getByTestId("notifications-popover"),
    ).toHaveTextContent(/all caught up/i);
  });

  it("opens the nav drawer from the menu button", () => {
    const onOpenNav = vi.fn();
    render(<TopNav onOpenNav={onOpenNav} />);
    fireEvent.click(screen.getByTestId("topnav-menu"));
    expect(onOpenNav).toHaveBeenCalledOnce();
  });

  it("calls logout when the logout button is clicked", () => {
    render(<TopNav onOpenNav={() => {}} />);
    fireEvent.click(screen.getByTestId("topnav-logout"));
    expect(logoutMock).toHaveBeenCalledOnce();
  });
});
