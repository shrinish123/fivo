/**
 * Fivo Design Tokens — Material Design 3 Dark Theme
 * Source of truth shared between web (Tailwind) and mobile (NativeWind)
 */

export const colors = {
  primary: "#6BD8CB",
  primaryContainer: "#29A195",
  primaryFixed: "#89F5E7",
  primaryFixedDim: "#6BD8CB",

  onPrimary: "#003732",
  onPrimaryContainer: "#00302B",
  onPrimaryFixed: "#00201D",
  onPrimaryFixedVariant: "#005049",

  secondary: "#A6CFC8",
  secondaryContainer: "#274D48",
  secondaryFixed: "#C2EBE3",
  secondaryFixedDim: "#A6CFC8",

  onSecondary: "#0E3632",
  onSecondaryContainer: "#95BDB6",
  onSecondaryFixed: "#00201D",
  onSecondaryFixedVariant: "#274D48",

  tertiary: "#FFB59A",
  tertiaryContainer: "#D27956",
  tertiaryFixed: "#FFDBCE",
  tertiaryFixedDim: "#FFB59A",

  onTertiary: "#591C02",
  onTertiaryContainer: "#4F1700",
  onTertiaryFixed: "#370E00",
  onTertiaryFixedVariant: "#773215",

  error: "#FFB4AB",
  errorContainer: "#93000A",
  onError: "#690005",
  onErrorContainer: "#FFDAD6",

  surface: "#131318",
  surfaceDim: "#131318",
  surfaceBright: "#39393E",
  surfaceContainer: "#1F1F24",
  surfaceContainerLow: "#1B1B20",
  surfaceContainerHigh: "#2A292F",
  surfaceContainerHighest: "#35343A",
  surfaceContainerLowest: "#0E0E13",
  surfaceVariant: "#35343A",
  surfaceTint: "#6BD8CB",

  onSurface: "#E4E1E9",
  onSurfaceVariant: "#BCC9C6",

  background: "#131318",
  onBackground: "#E4E1E9",

  outline: "#879391",
  outlineVariant: "#3D4947",

  inverseSurface: "#E4E1E9",
  inverseOnSurface: "#303035",
  inversePrimary: "#006A61",
} as const;

export const fontFamilies = {
  headline: "Plus Jakarta Sans",
  body: "Inter",
  label: "Inter",
} as const;

export const borderRadius = {
  DEFAULT: "0.25rem",
  sm: "0.25rem",
  md: "0.5rem",
  lg: "0.75rem",
  xl: "1.5rem",
  "2xl": "2rem",
  "3xl": "2.5rem",
  full: "9999px",
} as const;

export type FivoColors = typeof colors;
export type FivoColorKey = keyof FivoColors;
