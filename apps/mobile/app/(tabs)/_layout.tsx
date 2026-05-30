import { getMe, isAuthenticated } from "@fivo/api";
import { Redirect, Tabs, useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useEffect, useMemo, useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { onboardingCheckCache } from "@/lib/onboarding-gate";
import { radius, useTheme, type ColorPalette } from "@/lib/theme";

// Authed shell. 4 visible tabs (Home / Assistant / Transactions / Analytics)
// with a center-anchored voice FAB overlaid on the tab bar. Recurring +
// Profile routes still exist under (tabs) but are hidden via href: null
// so they only open via deep links / navigation from Home tile or the
// top-right settings gear.
export default function TabsLayout() {
  const router = useRouter();
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  // Account for the system nav bar (Android gestures / 3-button nav, iOS
  // home indicator). Without this the tab buttons get drawn under the
  // OS bar and clicks land on the system area instead of our tabs.
  const insets = useSafeAreaInsets();
  const tabBarHeight = 62 + insets.bottom;

  // Onboarding gate: we can't tell from local token state whether the
  // server has marked the user as onboarded, so probe /users/me once and
  // redirect to /onboarding if it's still null. Cached at module scope so
  // we don't ping the API on every tab switch.
  const [onboardingChecked, setOnboardingChecked] = useState(
    onboardingCheckCache.checked,
  );

  useEffect(() => {
    if (!isAuthenticated() || onboardingCheckCache.checked) return;
    getMe()
      .then((u) => {
        onboardingCheckCache.checked = true;
        onboardingCheckCache.needsOnboarding = u.onboarded_at == null;
        setOnboardingChecked(true);
      })
      .catch(() => {
        // If we can't fetch, fall through and let the screen surface its
        // own load error rather than blocking forever.
        onboardingCheckCache.checked = true;
        setOnboardingChecked(true);
      });
  }, []);

  if (!isAuthenticated()) {
    return <Redirect href={"/(auth)/login" as never} />;
  }

  if (!onboardingChecked) {
    return (
      <View
        style={[styles.root, { alignItems: "center", justifyContent: "center" }]}
      >
        <ActivityIndicator color={colors.primary} />
      </View>
    );
  }

  if (onboardingCheckCache.needsOnboarding) {
    return <Redirect href={"/onboarding" as never} />;
  }

  return (
    <View style={styles.root}>
      <Tabs
        screenOptions={{
          headerShown: false,
          tabBarActiveTintColor: colors.primary,
          tabBarInactiveTintColor: colors.outline,
          tabBarLabelStyle: {
            fontSize: 9,
            fontWeight: "700",
            letterSpacing: 1.4,
            textTransform: "uppercase",
            marginTop: 2,
          },
          tabBarStyle: {
            backgroundColor: colors.background,
            borderTopColor: colors.surfaceContainer,
            borderTopWidth: StyleSheet.hairlineWidth,
            height: tabBarHeight,
            paddingTop: 8,
            paddingBottom: insets.bottom,
          },
        }}
      >
        <Tabs.Screen
          name="index"
          options={{
            title: "Home",
            tabBarIcon: ({ color }) => (
              <SymbolView
                name={{ ios: "house.fill", android: "home", web: "home" }}
                tintColor={color}
                size={24}
              />
            ),
          }}
        />
        <Tabs.Screen
          name="assistant"
          options={{
            title: "Assistant",
            tabBarIcon: ({ color }) => (
              <SymbolView
                name={{
                  ios: "bubble.left.fill",
                  android: "chat_bubble",
                  web: "chat_bubble",
                }}
                tintColor={color}
                size={24}
              />
            ),
          }}
        />
        {/* Empty slot under the FAB so the 4 real tab icons stay evenly
            spaced on either side of the FAB instead of crowding into its
            footprint. The backing file (voice-slot.tsx) returns null and
            is never navigable thanks to the no-op tabBarButton. */}
        <Tabs.Screen
          name="voice-slot"
          options={{
            title: "",
            tabBarButton: () => <View style={{ flex: 1 }} />,
          }}
        />
        <Tabs.Screen
          name="transactions"
          options={{
            title: "Activity",
            tabBarIcon: ({ color }) => (
              <SymbolView
                name={{
                  ios: "list.bullet.rectangle",
                  android: "receipt",
                  web: "receipt",
                }}
                tintColor={color}
                size={24}
              />
            ),
          }}
        />
        <Tabs.Screen
          name="analytics"
          options={{
            title: "Analytics",
            tabBarIcon: ({ color }) => (
              <SymbolView
                name={{
                  ios: "chart.bar.fill",
                  android: "bar_chart",
                  web: "bar_chart",
                }}
                tintColor={color}
                size={24}
              />
            ),
          }}
        />
        {/* Hidden routes — still navigable, just not tab-bar buttons. */}
        <Tabs.Screen name="recurring" options={{ href: null }} />
        <Tabs.Screen name="profile" options={{ href: null }} />
      </Tabs>

      {/* Voice FAB overlaid on the center of the tab bar. The outer wrapper
          passes pointer events through (so the tab bar still receives them
          OUTSIDE the FAB hit area); only the circle button itself absorbs
          clicks. Lifted up so it breaches the top of the tab bar like the
          design's "raised" pattern. */}
      <View
        pointerEvents="box-none"
        style={[styles.fabAnchor, { bottom: 30 + insets.bottom }]}
      >
        <Pressable
          onPress={() => router.push("/voice" as never)}
          style={({ pressed }) => [
            styles.fab,
            pressed && { transform: [{ scale: 0.94 }] },
          ]}
          accessibilityRole="button"
          accessibilityLabel="Open voice command"
        >
          <SymbolView
            name={{ ios: "mic.fill", android: "mic", web: "mic" }}
            tintColor={colors.onPrimary}
            size={28}
          />
        </Pressable>
      </View>
    </View>
  );
}

const makeStyles = (colors: ColorPalette) =>
  StyleSheet.create({
    root: { flex: 1, backgroundColor: colors.background },
    // `bottom` is overridden inline using safe-area insets so the FAB
    // tracks the height of the system nav bar across phones.
    fabAnchor: {
      position: "absolute",
      left: 0,
      right: 0,
      alignItems: "center",
    },
    fab: {
      width: 64,
      height: 64,
      borderRadius: radius.pill,
      backgroundColor: colors.primary,
      alignItems: "center",
      justifyContent: "center",
      shadowColor: colors.primary,
      shadowOpacity: 0.45,
      shadowRadius: 14,
      shadowOffset: { width: 0, height: 6 },
      elevation: 10,
    },
  });
