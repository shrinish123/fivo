import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ReplyText } from "./reply-text";

describe("ReplyText", () => {
  it("sets **bold** runs in bold and never shows the markers", () => {
    const { container } = render(
      <ReplyText text="You spent **₹23,839** this month, mostly on **Housing**." />,
    );
    expect(container.textContent).toBe("You spent ₹23,839 this month, mostly on Housing.");
    expect(screen.getByText("₹23,839").tagName).toBe("STRONG");
    expect(screen.getByText("Housing").tagName).toBe("STRONG");
  });

  it("draws '- item' lines as a list, with bold inside items", () => {
    const { container } = render(
      <ReplyText text={"Your top categories:\n\n- **Housing**: ₹15,000\n- Food & Dining: ₹3,241"} />,
    );
    const items = container.querySelectorAll("li");
    expect(Array.from(items).map((li) => li.textContent)).toEqual([
      "Housing: ₹15,000",
      "Food & Dining: ₹3,241",
    ]);
    expect(screen.getByText("Housing").tagName).toBe("STRONG");
    expect(container.textContent).not.toContain("*");
  });

  it("hides a bold marker that has not been closed yet", () => {
    // Mid-stream: the closing ** has not arrived.
    const { container } = render(<ReplyText text="Biggest is **Hous" streaming />);
    expect(container.textContent).toBe("Biggest is Hous");
  });

  it("shows a heading without its # marks", () => {
    const { container } = render(<ReplyText text={"## This month\nAll good."} />);
    expect(container.textContent).toBe("This monthAll good.");
    expect(screen.getByText("This month").className).toContain("font-semibold");
  });

  it("leaves a lone asterisk in a sentence alone", () => {
    const { container } = render(<ReplyText text="Rates are 5% * 12 months." />);
    expect(container.textContent).toBe("Rates are 5% * 12 months.");
  });
});
