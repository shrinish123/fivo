// Design tokens for the mobile app. Lifted from designs/mobile/*.html
// (Material You scheme generated from teal #6BD8CB). Both palettes are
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

  // Borders / outlines
  outline: string;
  outlineVariant: string;

  // Status
  error: string;
  errorContainer: string;
  onError: string;
}

export const darkColors: ColorPalette = {
  background: "#131318",
  surface: "#131318",
  surfaceContainerLowest: "#0e0e13",
  surfaceContainerLow: "#1b1b20",
  surfaceContainer: "#1f1f24",
  surfaceContainerHigh: "#2a292f",
  surfaceContainerHighest: "#35343a",
  surfaceBright: "#39393e",

  primary: "#6BD8CB",
  primaryContainer: "#29a195",
  onPrimary: "#003732",
  onPrimaryContainer: "#00302b",

  secondary: "#a6cfc8",
  secondaryContainer: "#274d48",
  tertiary: "#ffb59a",
  tertiaryContainer: "#d27956",

  onBackground: "#e4e1e9",
  onSurface: "#e4e1e9",
  onSurfaceVariant: "#bcc9c6",

  outline: "#879391",
  outlineVariant: "#3d4947",

  error: "#ffb4ab",
  errorContainer: "#93000a",
  onError: "#690005",
};

// Light scheme — Material You light variant of the same teal source.
// Surfaces are warm-whites with the brand still leading. Tuned by hand
// so contrast hits AA on standard text sizes against the listed
// onSurface / onSurfaceVariant pair.
export const lightColors: ColorPalette = {
  background: "#fafafd",
  surface: "#fafafd",
  surfaceContainerLowest: "#ffffff",
  surfaceContainerLow: "#f4f3f7",
  surfaceContainer: "#eeeef2",
  surfaceContainerHigh: "#e8e7ec",
  surfaceContainerHighest: "#e2e2e6",
  surfaceBright: "#fafafd",

  primary: "#006a60",
  primaryContainer: "#9ff2e3",
  onPrimary: "#ffffff",
  onPrimaryContainer: "#00201c",

  secondary: "#4a635f",
  secondaryContainer: "#cde8e2",
  tertiary: "#8f4d2c",
  tertiaryContainer: "#ffdbcb",

  onBackground: "#191c1b",
  onSurface: "#191c1b",
  onSurfaceVariant: "#3f4948",

  outline: "#6f7977",
  outlineVariant: "#bec9c6",

  error: "#ba1a1a",
  errorContainer: "#ffdad6",
  onError: "#ffffff",
};

export const radius = {
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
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

export function makeText(colors: ColorPalette): TextStyles {
  return {
    pageTitle: {
      fontSize: 32,
      fontWeight: "800",
      color: colors.onSurface,
      letterSpacing: -0.5,
    },
    hero: {
      fontSize: 52,
      fontWeight: "800",
      color: colors.onSurface,
      letterSpacing: -1.5,
    },
    sectionTitle: {
      fontSize: 18,
      fontWeight: "700",
      color: colors.onSurface,
      letterSpacing: -0.2,
    },
    bodySemibold: {
      fontSize: 15,
      fontWeight: "600",
      color: colors.onSurface,
    },
    body: {
      fontSize: 14,
      fontWeight: "400",
      color: colors.onSurface,
    },
    meta: {
      fontSize: 12,
      fontWeight: "500",
      color: colors.onSurfaceVariant,
    },
    label: {
      fontSize: 10,
      fontWeight: "700",
      color: colors.onSurfaceVariant,
      letterSpacing: 1.8,
      textTransform: "uppercase",
    },
  };
}

// Re-export the hook here so callers can do a single import:
//   import { useTheme, radius, spacing } from "@/lib/theme";
export { useTheme } from "./theme-provider";
export type { ThemeMode } from "./theme-provider";
