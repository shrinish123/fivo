import * as Sentry from "@sentry/react-native";
import { useFonts } from "expo-font";
import {
  DarkTheme,
  DefaultTheme,
  Stack,
  ThemeProvider as NavThemeProvider,
} from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { useEffect, useState, type ReactNode } from "react";
import "react-native-reanimated";

import { bootstrapAuth } from "@/lib/auth-bootstrap";
import { ThemeProvider, useTheme } from "@/lib/theme-provider";

export {
  // Catch any errors thrown by the Layout component.
  ErrorBoundary,
} from "expo-router";

// Crash + perf monitoring. Init at module scope so the SDK captures
// errors that fire during the very first render. DSN is environment-
// scoped through EAS env vars (preview / production each have their
// own DSN; development is intentionally left unset).
//
// Two independent gates keep dev errors out of production projects:
//   1. Empty `EXPO_PUBLIC_SENTRY_DSN` (the default in dev) → SDK no-ops.
//   2. `__DEV__` true (Metro / dev client) → SDK disabled even if a
//      DSN is mistakenly present. Belt-and-suspenders so a stale
//      .env.local can't pollute the prod project.
//
// Tracing sample rate is conservative (10% in non-dev, 0 in dev) to
// stay within the free-tier quota.
Sentry.init({
  dsn: process.env.EXPO_PUBLIC_SENTRY_DSN ?? "",
  enabled: !__DEV__ && !!process.env.EXPO_PUBLIC_SENTRY_DSN,
  tracesSampleRate: 0.1,
  enableAutoSessionTracking: true,
});

// Keep the splash up until we've hydrated tokens from SecureStore. Each
// layout below (auth, tabs) then decides whether the user can see it
// based on the in-memory token state.
SplashScreen.preventAutoHideAsync();

function RootLayout() {
  const [authReady, setAuthReady] = useState(false);
  const [fontsLoaded, fontsError] = useFonts({
    SpaceMono: require("../assets/fonts/SpaceMono-Regular.ttf"),
  });

  // Hydrate the in-memory token cache from SecureStore once.
  useEffect(() => {
    bootstrapAuth()
      .catch(() => {
        // SecureStore can fail (rare — usually only when device storage is
        // corrupted). Treat as logged-out; the user can sign in again.
      })
      .finally(() => setAuthReady(true));
  }, []);

  useEffect(() => {
    if (fontsError) throw fontsError;
  }, [fontsError]);

  useEffect(() => {
    if (fontsLoaded && authReady) {
      SplashScreen.hideAsync();
    }
  }, [fontsLoaded, authReady]);

  if (!fontsLoaded || !authReady) return null;

  return (
    <ThemeProvider>
      <RootLayoutNav />
    </ThemeProvider>
  );
}

// Sentry's wrapper attaches the JS error boundary + native crash handler
// to the top of the component tree. Has to be on the *exported* root,
// not nested, otherwise a crash during RootLayout's hooks bypasses it.
export default Sentry.wrap(RootLayout);

// Bridges our ThemeProvider into expo-router's NavigationContainer
// theme, which is what controls the native stack header tint, default
// background, and the bar colors when no per-screen override is set.
// Without this, toggling our theme leaves the native chrome stuck in
// dark mode.
function NavThemeBridge({ children }: { children: ReactNode }) {
  const { effective } = useTheme();
  return (
    <NavThemeProvider value={effective === "dark" ? DarkTheme : DefaultTheme}>
      {children}
    </NavThemeProvider>
  );
}

function RootLayoutNav() {
  return (
    <NavThemeBridge>
      <Stack screenOptions={{ headerShown: false }}>
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="(auth)" />
        <Stack.Screen
          name="voice"
          options={{
            presentation: "transparentModal",
            animation: "fade",
          }}
        />
        <Stack.Screen
          name="settings"
          options={{ headerShown: true, title: "Settings" }}
        />
        <Stack.Screen name="calls/index" options={{ headerShown: true, title: "Calls" }} />
        <Stack.Screen name="loans" options={{ headerShown: true, title: "Loans & cards" }} />
        <Stack.Screen name="calls/[id]" options={{ headerShown: true, title: "Call" }} />
        <Stack.Screen
          name="onboarding"
          options={{ animation: "fade" }}
        />
        <Stack.Screen
          name="transaction/[id]"
          options={{
            presentation: "modal",
            headerShown: true,
            title: "Transaction",
          }}
        />
      </Stack>
    </NavThemeBridge>
  );
}
