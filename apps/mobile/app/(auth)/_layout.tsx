import { isAuthenticated } from "@fivo/api";
import { useAgentStore } from "@fivo/store";
import { Redirect, Stack } from "expo-router";
import { useEffect } from "react";

import { useTheme } from "@/lib/theme";

// Routes inside (auth) are public. If the user already has tokens, bounce
// them into the app.
export default function AuthLayout() {
  const { colors } = useTheme();
  const signedIn = isAuthenticated();
  // Whoever signs in next must not see the last user's Assistant chat. This
  // covers every way of landing here: sign-out, an expired session, a
  // first launch.
  useEffect(() => {
    if (!signedIn) useAgentStore.getState().reset();
  }, [signedIn]);
  if (signedIn) {
    return <Redirect href="/(tabs)" />;
  }
  return (
    <Stack
      screenOptions={{
        headerShown: false,
        contentStyle: { backgroundColor: colors.background },
      }}
    />
  );
}
