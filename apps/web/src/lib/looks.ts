/**
 * The themes a person can pick in Settings. A theme ("look" in code, so it
 * isn't confused with the light / dark / system mode that `Theme` already
 * names) sets colours, fonts and the shape of panels and buttons; each has a
 * dark and a light side. The CSS is app/themes.css.
 *
 * `swatch` is what the Settings card draws. `page`, `panel` and `accent`
 * repeat the theme's --color-background, --color-surface-container and
 * --color-voice; looks.test.ts fails if they drift from themes.css.
 */

export interface LookSwatch {
  page: string;
  panel: string;
  /** Home's Today card: a colour or a gradient. */
  hero: string;
  accent: string;
}

export interface LookOption {
  id: string;
  label: string;
  description: string;
  swatch: { light: LookSwatch; dark: LookSwatch };
}

export const LOOKS = [
  {
    id: "ember",
    label: "Ember",
    description: "Warm paper, an orange card",
    swatch: {
      light: { page: "#F4F1EC", panel: "#FFFFFF", hero: "linear-gradient(150deg, #9A2C14, #B8401E)", accent: "#C8401B" },
      dark: { page: "#141110", panel: "#1D1916", hero: "linear-gradient(150deg, #6E2410, #B8401E)", accent: "#F0703F" },
    },
  },
  {
    id: "fresh",
    label: "Fresh",
    description: "Forest green and lime",
    swatch: {
      light: { page: "#F2F4EF", panel: "#FFFFFF", hero: "#9FE870", accent: "#163300" },
      dark: { page: "#0D1707", panel: "#142010", hero: "#9FE870", accent: "#9FE870" },
    },
  },
  {
    id: "noir",
    label: "Noir",
    description: "Black, a serif, copper",
    swatch: {
      light: { page: "#F1EDE6", panel: "#FBF9F5", hero: "radial-gradient(60% 130% at 100% 40%, rgba(232, 178, 122, 0.5), transparent 70%), #0E0E0E", accent: "#14110D" },
      dark: { page: "#000000", panel: "#0E0E0E", hero: "radial-gradient(60% 130% at 100% 40%, rgba(232, 178, 122, 0.5), transparent 70%), #0E0E0E", accent: "#E8B27A" },
    },
  },
  {
    id: "graphite",
    label: "Graphite",
    description: "Cool grey, fine lines, indigo",
    swatch: {
      light: { page: "#FBFBFC", panel: "#FFFFFF", hero: "#FFFFFF", accent: "#5E6AD2" },
      dark: { page: "#08090A", panel: "#0F1011", hero: "#0F1011", accent: "#5E6AD2" },
    },
  },
  {
    id: "aside",
    label: "Aside",
    description: "Sage paper, serif figures",
    swatch: {
      light: { page: "#EEF1E6", panel: "#FBFCF7", hero: "radial-gradient(90% 120% at 0% 0%, #E4F2C4, transparent 60%), #FBFCF7", accent: "#1F3B24" },
      dark: { page: "#111A13", panel: "#18231A", hero: "radial-gradient(90% 120% at 0% 0%, #26391F, transparent 60%), #18231A", accent: "#C5E07A" },
    },
  },
  {
    id: "tide",
    label: "Tide",
    description: "Deep navy and cyan",
    swatch: {
      light: { page: "#EEF3F6", panel: "#FFFFFF", hero: "linear-gradient(160deg, #DDF2F7, #FFFFFF 60%)", accent: "#0B6E84" },
      dark: { page: "#0B1620", panel: "#12212D", hero: "linear-gradient(160deg, #163447, #12212D 60%)", accent: "#5ED0E6" },
    },
  },
  {
    id: "clear",
    label: "Clear",
    description: "Airy, one bright blue",
    swatch: {
      light: { page: "#F1F5FC", panel: "#FFFFFF", hero: "#FFFFFF", accent: "#2563EB" },
      dark: { page: "#0D1424", panel: "#151E33", hero: "#151E33", accent: "#6E9BFF" },
    },
  },
  {
    // Fivo before themes: globals.css with nothing on top.
    id: "classic",
    label: "Classic",
    description: "Charcoal and green",
    swatch: {
      light: { page: "#F4F3EF", panel: "#FFFFFF", hero: "#FFFFFF", accent: "#047857" },
      dark: { page: "#0F0F0E", panel: "#191918", hero: "#191918", accent: "#34D399" },
    },
  },
] as const satisfies readonly LookOption[];

export type Look = (typeof LOOKS)[number]["id"];

export const DEFAULT_LOOK: Look = "ember";
export const LOOK_STORAGE_KEY = "fivo:look";
export const LOOK_IDS: readonly Look[] = LOOKS.map((l) => l.id);

/** A stored value, or the default when it's missing or no longer a theme. */
export function parseLook(value: string | null | undefined): Look {
  return (LOOK_IDS as readonly string[]).includes(value ?? "") ? (value as Look) : DEFAULT_LOOK;
}

/** Puts a theme on <html>. Classic is the absence of one. */
export function applyLook(look: Look, root: HTMLElement = document.documentElement) {
  if (look === "classic") root.removeAttribute("data-look");
  else root.setAttribute("data-look", look);
}
