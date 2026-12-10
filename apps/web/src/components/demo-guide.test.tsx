import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("./user-provider", () => ({ useUser: () => ({ user: { is_demo: true } }) }));

import { DemoGuide } from "./demo-guide";

describe("DemoGuide", () => {
  it("is one line of links into the demo, and a way to sign up", () => {
    render(<DemoGuide />);
    const links = screen.getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")?.replace(/\/$/, "")]);
    expect(links).toEqual([
      ["callStart a call", "/talk"],
      ["event_repeatWeekly review", "/talk?kind=review"],
      ["historyPast calls", "/app/calls"],
      ["auto_awesomeAsk the agent", "/app/agent"],
      ["Create your account", "/signup"],
    ]);
  });
});
