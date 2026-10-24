import { isAuthenticated } from "@fivo/api";
import { Redirect, Stack } from "expo-router";

import { useTheme } from "@/lib/theme";

// Routes inside (auth) are public. If the user already has tokens, bounce
// them into the app.
export default function AuthLayout() {
  const { colors } = useTheme();
  if (isAuthenticated()) {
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
