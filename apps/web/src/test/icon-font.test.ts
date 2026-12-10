// The icon font is cut down to the icons listed in
// src/app/fonts/material-symbols.txt. An icon missing from it renders as its
// name spelled out, so every icon the code can show must be on the list.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..");
const LISTED = new Set(
  readFileSync(join(SRC, "app/fonts/material-symbols.txt"), "utf8").split(/\s+/).filter(Boolean),
);

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}

/** The string values an icon expression can produce: not the operands of
 *  a comparison (`kind === "income" ? …`) or a call's arguments. */
const outcomes = (expr: string) =>
  [
    ...expr
      .replace(/(===|!==|==|!=)\s*["'`][^"'`]*["'`]/g, "")
      .replace(/\w+\([^()]*\)/g, "")
      .matchAll(/["'`]([a-z][a-z0-9_]*)["'`]/g),
  ].map((m) => m[1]);

/** Icon names the code can put in a Material Symbols span. */
function iconsUsed(): Map<string, string> {
  const found = new Map<string, string>();
  const add = (name: string, file: string) => found.set(name, file.replace(SRC, "src"));
  for (const file of sources(SRC)) {
    const text = readFileSync(file, "utf8");
    // The landing page draws its own SVG icons (app/_landing-icons.tsx).
    if (text.includes("_landing-icons")) continue;
    // <span className="material-symbols-outlined …">name</span> or {expr}
    for (const m of text.matchAll(/material-symbols-outlined[^>]*>\s*([a-z0-9_]+|\{[\s\S]*?\})\s*</g)) {
      if (m[1].startsWith("{")) outcomes(m[1]).forEach((n) => add(n, file));
      else add(m[1], file);
    }
    // icon: "name", icon="name", icon={live ? "mic" : "mic_off"}
    for (const m of text.matchAll(/\bicon\s*[:=]\s*(\{[^}\n]*\}|[^,\n]+)/g)) {
      outcomes(m[1]).forEach((n) => add(n, file));
    }
    // ICON_FOR_TYPE = { kind: "name", … } and other icon lookup tables
    for (const m of text.matchAll(/\b[A-Z_]*ICON[A-Z_]*\b[^=\n]*=\s*\{([\s\S]*?)\};/g)) {
      for (const v of m[1].matchAll(/:\s*["']([a-z0-9_]+)["']/g)) add(v[1], file);
    }
    // function pickIcon(...) { … return "name"; }
    for (const m of text.matchAll(/function \w*Icon\w*\([\s\S]*?\n\}/g)) {
      for (const v of m[0].matchAll(/return\s+["']([a-z0-9_]+)["']/g)) add(v[1], file);
    }
  }
  return found;
}

describe("icon font", () => {
  it("has every icon the app can show", () => {
    const used = iconsUsed();
    expect(used.size).toBeGreaterThan(40);
    const missing = [...used].filter(([name]) => !LISTED.has(name)).map(([n, f]) => `${n} (${f})`);
    expect(
      missing,
      "Add these to src/app/fonts/material-symbols.txt, then run `node scripts/update-icon-font.mjs`",
    ).toEqual([]);
  });
});
