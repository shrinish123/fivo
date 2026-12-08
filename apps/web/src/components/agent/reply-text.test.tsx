import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { withoutHalfMarkers } from "@fivo/store";

import { ReplyText } from "./reply-text";

const shown = (text: string, streaming = false) =>
  render(<ReplyText text={text} streaming={streaming} />).container.textContent;

describe("ReplyText", () => {
  it("sets **bold** runs in bold and doesn't show the markers", () => {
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

  it.each([
    "Paid from account ****1234.",
    "Cards ****1234 and ****5678 are both active.",
    "That is 1.08**5, about 1.47.",
    "Rates are 5% * 12 months.",
    "Use ** to mark bold.",
  ])("shows asterisks that are not bold markers as written: %s", (text) => {
    const { container } = render(<ReplyText text={text} />);
    expect(container.textContent).toBe(text);
    expect(container.querySelector("strong")).toBeNull();
  });

  it("shows a '## heading' without its marks, and leaves a lone # alone", () => {
    const { container } = render(<ReplyText text={"## This month\nAll good."} />);
    expect(container.textContent).toBe("This monthAll good.");
    expect(screen.getByText("This month").className).toContain("font-semibold");

    expect(shown("# of payments left: 3")).toBe("# of payments left: 3");
  });

  it("never flashes half a marker while the reply streams", () => {
    // The pieces a bold word arrives in, one delta at a time.
    const arriving = [
      "Biggest is *",
      "Biggest is **",
      "Biggest is **Hous",
      "Biggest is **Housing*",
      "Biggest is **Housing**",
      "Biggest is **Housing** at",
    ];
    expect(arriving.map((text) => shown(text, true))).toEqual([
      "Biggest is",
      "Biggest is",
      "Biggest is Hous",
      "Biggest is Housing",
      "Biggest is Housing",
      "Biggest is Housing at",
    ]);
  });

  it("keeps real asterisks while streaming too", () => {
    expect(shown("Paid from account ****1234", true)).toBe("Paid from account ****1234");
    expect(withoutHalfMarkers("Done.\nCards ****1234 and **")).toBe("Done.\nCards ****1234 and ");
  });
});
