/**
 * The app's chrome under axe: every control has a name, and the name
 * contains the text the control shows (so it can be spoken to click it).
 */
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { violations } from "@/test/a11y";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/app",
}));

vi.mock("./user-provider", () => ({
  useUser: () => ({
    user: {
      first_name: "Shrinish",
      last_name: "Iyer",
      full_name: "Shrinish Iyer",
      tier: "free",
      is_demo: true,
    },
    loading: false,
    logout: vi.fn(),
    setUser: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

vi.mock("./voice-provider", () => ({
  useVoice: () => ({ openVoice: vi.fn(), refreshTick: 0 }),
}));

import { SideNav } from "./side-nav";
import { TopNav } from "./top-nav";

describe("the checker itself", () => {
  it("catches the bugs it is here for", async () => {
    const { container } = render(
      <div>
        {/* The old profile link: named "Open profile", showing a name. */}
        <a href="/app/profile" aria-label="Open profile">
          Shrinish Iyer
        </a>
        {/* An icon button named only by its glyph being hidden. */}
        <button type="button">
          <span aria-hidden>close</span>
        </button>
        {/* The old row menu: plain buttons inside a menu. */}
        <div role="menu">
          <button type="button">Update</button>
        </div>
      </div>,
    );

    const found = (await violations(container)).map((v) => v.split(":")[0]);

    expect(found).toContain("label-content-name-mismatch");
    expect(found).toContain("button-name");
    expect(found).toContain("aria-required-children");
  });
});

describe("app chrome accessibility", () => {
  it("top bar: every control is named by what it shows", async () => {
    const { container, getByTestId } = render(<TopNav onOpenNav={() => {}} />);

    expect(await violations(container)).toEqual([]);
    // The profile link is named by the user's name, which is what it shows.
    expect(getByTestId("topnav-profile").textContent).toContain("Shrinish Iyer");
    expect(getByTestId("topnav-profile").getAttribute("aria-label")).toBeNull();
  });

  it("side navigation: every control is named by what it shows", async () => {
    const { container } = render(<SideNav open onClose={() => {}} />);

    expect(await violations(container)).toEqual([]);
  });
});
