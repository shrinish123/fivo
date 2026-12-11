import { readFileSync } from "node:fs";
import path from "node:path";

import { beforeEach, describe, expect, it } from "vitest";

import { applyLook, DEFAULT_LOOK, LOOK_IDS, LOOKS, parseLook } from "./looks";
import { themeBootstrap } from "./theme-bootstrap";

const css = readFileSync(path.resolve(__dirname, "../app/themes.css"), "utf8");

/** The declarations of `html[data-look="<id>"].<mode> { … }` in themes.css. */
function tokens(id: string, mode: "light" | "dark"): Record<string, string> {
  const block = new RegExp(`html\\[data-look="${id}"\\]\\.${mode} \\{([^}]*)\\}`).exec(css);
  if (!block) throw new Error(`themes.css has no ${mode} side for ${id}`);
  return Object.fromEntries(
    [...block[1].matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]),
  );
}

describe("themes", () => {
  it("are the eight in Settings, Ember first and the default", () => {
    expect(LOOK_IDS).toEqual(["ember", "fresh", "noir", "graphite", "aside", "tide", "clear", "classic"]);
    expect(DEFAULT_LOOK).toBe("ember");
  });

  it.each(LOOK_IDS.filter((id) => id !== "classic"))("%s has a dark and a light side, and its card matches them", (id) => {
    const look = LOOKS.find((l) => l.id === id)!;
    for (const mode of ["light", "dark"] as const) {
      const t = tokens(id, mode);
      expect(look.swatch[mode].page).toBe(t["--color-background"]);
      expect(look.swatch[mode].panel).toBe(t["--color-surface-container"]);
      expect(look.swatch[mode].accent).toBe(t["--color-voice"]);
    }
  });

  it("classic sets nothing: it is globals.css as it stands", () => {
    expect(css).not.toMatch(/data-look="classic"/);
  });

  it("a saved value that isn't a theme reads as the default", () => {
    expect(parseLook("tide")).toBe("tide");
    expect(parseLook("classic")).toBe("classic");
    expect(parseLook(null)).toBe("ember");
    expect(parseLook("shaam")).toBe("ember");
    expect(parseLook("")).toBe("ember");
  });

  it("goes on <html> as data-look; classic is the absence of one", () => {
    const root = document.createElement("html");
    applyLook("noir", root);
    expect(root.getAttribute("data-look")).toBe("noir");
    applyLook("classic", root);
    expect(root.hasAttribute("data-look")).toBe(false);
  });
});

describe("the first-paint script", () => {
  const root = document.documentElement;
  const run = () => new Function(themeBootstrap)();

  beforeEach(() => {
    localStorage.clear();
    root.className = "dark";
    // What the server renders.
    root.setAttribute("data-look", DEFAULT_LOOK);
  });

  it("a first visit gets Ember, dark", () => {
    run();
    expect(root.getAttribute("data-look")).toBe("ember");
    expect(root.classList.contains("dark")).toBe(true);
  });

  it("puts the saved theme and mode on <html>", () => {
    localStorage.setItem("fivo:look", "graphite");
    localStorage.setItem("fivo:theme", "light");
    run();
    expect(root.getAttribute("data-look")).toBe("graphite");
    expect(root.classList.contains("light")).toBe(true);
    expect(root.classList.contains("dark")).toBe(false);
  });

  it("classic takes the server's data-look off", () => {
    localStorage.setItem("fivo:look", "classic");
    run();
    expect(root.hasAttribute("data-look")).toBe(false);
  });

  it("a saved theme that no longer exists falls back to Ember", () => {
    localStorage.setItem("fivo:look", "sky");
    run();
    expect(root.getAttribute("data-look")).toBe("ember");
  });
});
