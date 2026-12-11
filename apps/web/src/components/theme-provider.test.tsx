import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import { ThemeProvider, useTheme } from "./theme-provider";

function Probe() {
  const { look, setLook, theme, setTheme } = useTheme();
  return (
    <div>
      <p data-testid="look">{look}</p>
      <p data-testid="mode">{theme}</p>
      <button onClick={() => setLook("tide")}>tide</button>
      <button onClick={() => setLook("classic")}>classic</button>
      <button onClick={() => setTheme("light")}>light</button>
    </div>
  );
}

const root = document.documentElement;

describe("ThemeProvider", () => {
  beforeEach(() => {
    localStorage.clear();
    root.className = "dark";
    root.removeAttribute("data-look");
  });

  it("starts on Ember when nothing is saved", () => {
    render(<ThemeProvider><Probe /></ThemeProvider>);
    expect(screen.getByTestId("look")).toHaveTextContent("ember");
  });

  it("reads the saved theme, and the default for one that no longer exists", () => {
    localStorage.setItem("fivo:look", "noir");
    const first = render(<ThemeProvider><Probe /></ThemeProvider>);
    expect(screen.getByTestId("look")).toHaveTextContent("noir");
    first.unmount();

    localStorage.setItem("fivo:look", "pop");
    render(<ThemeProvider><Probe /></ThemeProvider>);
    expect(screen.getByTestId("look")).toHaveTextContent("ember");
  });

  it("puts the saved theme and mode back on <html> if they were reset", () => {
    localStorage.setItem("fivo:look", "tide");
    localStorage.setItem("fivo:theme", "light");
    // What React leaves after re-rendering <html> on the client.
    root.className = "dark";
    root.setAttribute("data-look", "ember");
    render(<ThemeProvider><Probe /></ThemeProvider>);
    expect(root.getAttribute("data-look")).toBe("tide");
    expect(root.classList.contains("light")).toBe(true);
    expect(root.classList.contains("dark")).toBe(false);
  });

  it("picking a theme saves it and puts it on <html>", () => {
    render(<ThemeProvider><Probe /></ThemeProvider>);
    fireEvent.click(screen.getByText("tide"));
    expect(screen.getByTestId("look")).toHaveTextContent("tide");
    expect(localStorage.getItem("fivo:look")).toBe("tide");
    expect(root.getAttribute("data-look")).toBe("tide");

    fireEvent.click(screen.getByText("classic"));
    expect(localStorage.getItem("fivo:look")).toBe("classic");
    expect(root.hasAttribute("data-look")).toBe(false);
  });

  it("the theme and the mode are separate choices", () => {
    render(<ThemeProvider><Probe /></ThemeProvider>);
    fireEvent.click(screen.getByText("tide"));
    fireEvent.click(screen.getByText("light"));
    expect(root.getAttribute("data-look")).toBe("tide");
    expect(root.classList.contains("light")).toBe(true);
    expect(localStorage.getItem("fivo:theme")).toBe("light");
    expect(localStorage.getItem("fivo:look")).toBe("tide");
  });
});
