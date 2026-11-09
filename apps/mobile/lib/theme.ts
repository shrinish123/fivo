// Design tokens for the mobile app, matching the web app: warm
// near-black / off-white neutrals with a single emerald accent. Both palettes are
// exported as plain objects of the same shape so components can swap
// at runtime via the ThemeProvider context.
//
// Why not `as const`: we need both palettes to be the same TypeScript
// type so a single ColorPalette type can describe either. `as const`
// would freeze the literal types and force the two palettes apart.

import { Platform, type TextStyle } from "react-native";

export interface ColorPalette {
  // Surfaces
  background: string;
  surface: string;
  surfaceContainerLowest: string;
  surfaceContainerLow: string;
  surfaceContainer: string;
  surfaceContainerHigh: string;
  surfaceContainerHighest: string;
  surfaceBright: string;

  // Brand
  primary: string;
  primaryContainer: string;
  onPrimary: string;
  onPrimaryContainer: string;

  // Secondary / tertiary
  secondary: string;
  secondaryContainer: string;
  tertiary: string;
  tertiaryContainer: string;

  // Text
  onBackground: string;
  onSurface: string;
  onSurfaceVariant: string;
  // Placeholders and faint meta: keeps 4.5:1, unlike outline (a border).
  onSurfaceMuted: string;

  // Borders / outlines
  outline: string;
  outlineVariant: string;

  // Status
  error: string;
  errorContainer: string;
  onError: string;
}

export const darkColors: ColorPalette = {
  background: "#0f0f0e",
  surface: "#0f0f0e",
  surfaceContainerLowest: "#0a0a09",
  surfaceContainerLow: "#151514",
  surfaceContainer: "#191918",
  surfaceContainerHigh: "#222220",
  surfaceContainerHighest: "#2b2b29",
  surfaceBright: "#33332f",

  primary: "#34d399",
  primaryContainer: "#064e3b",
  onPrimary: "#052e1f",
  onPrimaryContainer: "#a7f3d0",

  secondary: "#c9c6be",
  secondaryContainer: "#2b2b29",
  tertiary: "#fbbf24",
  tertiaryContainer: "#4a3410",

  onBackground: "#edebe6",
  onSurface: "#edebe6",
  onSurfaceVariant: "#a8a6a0",
  onSurfaceMuted: "#8e8c86",

  outline: "#7a7873",
  outlineVariant: "#2e2d2a",

  error: "#f28b82",
  errorContainer: "#5c1a16",
  onError: "#3d0b08",
};

// Light scheme — off-white page, white cards, near-black ink, deep
// emerald accent (>= 4.5:1 on the page colour). Mirrors the web app.
export const lightColors: ColorPalette = {
  background: "#f4f3ef",
  surface: "#f4f3ef",
  surfaceContainerLowest: "#ffffff",
  surfaceContainerLow: "#fafaf7",
  surfaceContainer: "#ffffff",
  surfaceContainerHigh: "#f1f0ec",
  surfaceContainerHighest: "#e9e7e2",
  surfaceBright: "#ffffff",

  primary: "#047857",
  primaryContainer: "#e4f4ec",
  onPrimary: "#ffffff",
  onPrimaryContainer: "#064e3b",

  secondary: "#4d4d4d",
  secondaryContainer: "#eceae5",
  tertiary: "#b45309",
  tertiaryContainer: "#fdf3e3",

  onBackground: "#121212",
  onSurface: "#121212",
  onSurfaceVariant: "#4d4d4d",
  onSurfaceMuted: "#6b6a65",

  outline: "#8b8a85",
  outlineVariant: "#e2e0da",

  error: "#c62828",
  errorContainer: "#fdecea",
  onError: "#ffffff",
};

// Small radii: cards and inputs read as calm, professional shapes
// rather than bubbly pills. `pill` stays for avatars / round buttons.
export const radius = {
  sm: 6,
  md: 8,
  lg: 10,
  xl: 12,
  pill: 9999,
} as const;

export const spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
} as const;

// Font families. System fonts for now (Plus Jakarta Sans + Inter via
// expo-google-fonts can land later if we want pixel-match to designs).
export const fonts = {
  headline: Platform.select({
    ios: "System",
    android: "sans-serif",
    default: "System",
  }),
  body: Platform.select({
    ios: "System",
    android: "sans-serif",
    default: "System",
  }),
} as const;

// Typography depends on the active palette for text color, so it's a
// factory rather than a static export. Consumers get the materialized
// styles via useTheme().text.
export interface TextStyles {
  pageTitle: TextStyle;
  hero: TextStyle;
  sectionTitle: TextStyle;
  bodySemibold: TextStyle;
  body: TextStyle;
  meta: TextStyle;
  label: TextStyle;
}

// One calm scale: hierarchy comes from colour and weight, not size.
export function makeText(colors: ColorPalette): TextStyles {
  return {
    pageTitle: {
      fontSize: 24,
      fontWeight: "600",
      color: colors.onSurface,
      letterSpacing: -0.4,
    },
    hero: {
      fontSize: 32,
      fontWeight: "600",
      color: colors.onSurface,
      letterSpacing: -0.8,
    },
    sectionTitle: {
      fontSize: 16,
      fontWeight: "600",
      color: colors.onSurface,
      letterSpacing: -0.2,
    },
    bodySemibold: {
      fontSize: 15,
      fontWeight: "600",
      color: colors.onSurface,
    },
    body: {
      fontSize: 15,
      fontWeight: "400",
      color: colors.onSurface,
    },
    meta: {
      fontSize: 13,
      fontWeight: "400",
      color: colors.onSurfaceVariant,
    },
    label: {
      fontSize: 12.5,
      fontWeight: "500",
      color: colors.onSurfaceVariant,
    },
  };
}

// Re-export the hook here so callers can do a single import:
//   import { useTheme, radius, spacing } from "@/lib/theme";
export { useTheme } from "./theme-provider";
export type { ThemeMode } from "./theme-provider";
