import * as SecureStore from "expo-secure-store";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useColorScheme } from "react-native";

import {
  darkColors,
  lightColors,
  makeText,
  type ColorPalette,
  type TextStyles,
} from "./theme";

export type ThemeMode = "system" | "light" | "dark";

interface ThemeValue {
  // Materialized palette for the currently active scheme. Components
  // memoize their styles against this — when `colors` swaps identity,
  // the useMemo recomputes their StyleSheet.
  colors: ColorPalette;
  text: TextStyles;
  // The user's chosen mode (what shows in settings). When this is
  // "system", `effective` reflects what the OS reports.
  mode: ThemeMode;
  // The actual scheme being rendered — useful for any code that needs
  // to switch on light vs dark explicitly (e.g. StatusBar style).
  effective: "light" | "dark";
  setMode: (mode: ThemeMode) => void;
}

const ThemeContext = createContext<ThemeValue | null>(null);

const STORAGE_KEY = "fivo_theme_mode";

export function ThemeProvider({ children }: { children: ReactNode }) {
  const systemScheme = useColorScheme();
  const [mode, setModeState] = useState<ThemeMode>("system");
  const [hydrated, setHydrated] = useState(false);

  // Restore the user's pinned mode on launch. Use SecureStore because
  // it's already wired up for tokens; theme preference isn't sensitive
  // but adding a second storage layer just for this isn't worth it.
  useEffect(() => {
    SecureStore.getItemAsync(STORAGE_KEY)
      .then((v) => {
        if (v === "light" || v === "dark" || v === "system") {
          setModeState(v);
        }
      })
      .catch(() => {
        // Default to "system" if storage hiccups.
      })
      .finally(() => setHydrated(true));
  }, []);

  const setMode = useCallback((next: ThemeMode) => {
    setModeState(next);
    // Fire-and-forget persistence — if it fails the in-memory state
    // still flips immediately; worst case the next launch reverts.
    SecureStore.setItemAsync(STORAGE_KEY, next).catch(() => {});
  }, []);

  const effective: "light" | "dark" =
    mode === "system" ? (systemScheme === "light" ? "light" : "dark") : mode;
  const colors = effective === "light" ? lightColors : darkColors;

  // Memoize text styles so the same object identity is preserved across
  // renders that don't change the palette — saves downstream useMemos.
  const text = useMemo(() => makeText(colors), [colors]);

  const value = useMemo<ThemeValue>(
    () => ({ colors, text, mode, effective, setMode }),
    [colors, text, mode, effective, setMode],
  );

  // Don't render children until the persisted mode loads — otherwise
  // the first paint is "system" and snaps to the pinned mode on the
  // next frame, which is jarring.
  if (!hydrated) return null;

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function useTheme(): ThemeValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme must be used inside <ThemeProvider>");
  }
  return ctx;
}
