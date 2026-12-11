"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

import { applyLook, DEFAULT_LOOK, LOOK_STORAGE_KEY, parseLook, type Look } from "@/lib/looks";

export type Theme = "light" | "dark" | "system";
const STORAGE_KEY = "fivo:theme";

interface ThemeContextValue {
  /** What the user picked (light / dark / system). */
  theme: Theme;
  /** What's actually applied right now (resolves "system" to one or the other). */
  resolvedTheme: "light" | "dark";
  setTheme: (next: Theme) => void;
  /** The named theme (Ember, Tide, ...): colours, fonts and shapes. */
  look: Look;
  setLook: (next: Look) => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: "dark",
  resolvedTheme: "dark",
  setTheme: () => {},
  look: DEFAULT_LOOK,
  setLook: () => {},
});

export function useTheme() {
  return useContext(ThemeContext);
}

function resolve(pick: Theme): "light" | "dark" {
  if (pick === "system") {
    if (typeof window === "undefined") return "dark";
    return window.matchMedia("(prefers-color-scheme: light)").matches
      ? "light"
      : "dark";
  }
  return pick;
}

function apply(mode: "light" | "dark") {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.classList.toggle("light", mode === "light");
  root.classList.toggle("dark", mode === "dark");
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  // Initial value is read by the blocking <script> in layout.tsx; we mirror
  // it into state here so React can render the correct toggle UI.
  const [theme, setThemeState] = useState<Theme>(() => {
    if (typeof window === "undefined") return "dark";
    return (localStorage.getItem(STORAGE_KEY) as Theme) || "dark";
  });
  const [resolved, setResolved] = useState<"light" | "dark">(() =>
    resolve(theme),
  );
  const [look, setLookState] = useState<Look>(() => {
    if (typeof window === "undefined") return DEFAULT_LOOK;
    return parseLook(localStorage.getItem(LOOK_STORAGE_KEY));
  });

  // The first-paint script already put these on <html>. If React ever
  // renders <html> afresh on the client (it does after a hydration error
  // at the root), it resets the element to what the layout rendered: the
  // default theme, dark. Putting them back keeps the page on what Settings
  // shows as picked.
  useEffect(() => {
    applyLook(look);
    apply(resolved);
  }, [look, resolved]);

  // When the user picks "system", follow OS toggles.
  useEffect(() => {
    if (theme !== "system" || typeof window === "undefined") return;
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const onChange = () => {
      const next = mq.matches ? "light" : "dark";
      setResolved(next);
      apply(next);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [theme]);

  const setTheme = useCallback((next: Theme) => {
    setThemeState(next);
    if (typeof window !== "undefined") {
      localStorage.setItem(STORAGE_KEY, next);
    }
    const r = resolve(next);
    setResolved(r);
    apply(r);
  }, []);

  const setLook = useCallback((next: Look) => {
    setLookState(next);
    localStorage.setItem(LOOK_STORAGE_KEY, next);
    applyLook(next);
  }, []);

  return (
    <ThemeContext.Provider
      value={{ theme, resolvedTheme: resolved, setTheme, look, setLook }}
    >
      {children}
    </ThemeContext.Provider>
  );
}
