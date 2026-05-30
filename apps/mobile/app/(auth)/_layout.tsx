import { isAuthenticated } from "@fivo/api";
import { Redirect, Stack } from "expo-router";

// Routes inside (auth) are public. If the user already has tokens, bounce
// them into the app.
export default function AuthLayout() {
  if (isAuthenticated()) {
    return <Redirect href="/(tabs)" />;
  }
  return <Stack screenOptions={{ headerShown: false }} />;
}
