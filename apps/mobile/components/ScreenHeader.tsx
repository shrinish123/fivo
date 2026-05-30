import { getMe } from "@fivo/api";
import { useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useEffect, useMemo, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { radius, spacing, useTheme } from "@/lib/theme";

// Shared "top bar" that sits above the per-screen content on every tab.
// Mirrors the web: brand wordmark on the left, account/settings affordance
// on the right. Without this, non-home tabs were visually rootless — no
// brand, no profile entry point.
//
// Avatar is fetched once and cached at module scope so we don't re-hit
// /users/me on every screen mount. The user-profile screen is the source
// of truth for changes (it bumps the cache via `setCachedInitial`).
let cachedInitial: string | null = null;
const subscribers = new Set<(value: string | null) => void>();

export function setCachedInitial(value: string | null): void {
  cachedInitial = value;
  for (const cb of subscribers) cb(value);
}

interface Props {
  // When provided, a settings gear shows to the left of the avatar.
  // Home tab uses it; other tabs route to Settings via Profile.
  showSettings?: boolean;
}

export default function ScreenHeader({ showSettings = false }: Props) {
  const router = useRouter();
  const { colors } = useTheme();
  const [initial, setInitial] = useState<string | null>(cachedInitial);

  useEffect(() => {
    const cb = (v: string | null) => setInitial(v);
    subscribers.add(cb);
    if (cachedInitial == null) {
      getMe()
        .then((u) => setCachedInitial((u.first_name?.[0] ?? "?").toUpperCase()))
        .catch(() => {
          /* user might not be logged in; leave initial null */
        });
    }
    return () => {
      subscribers.delete(cb);
    };
  }, []);

  const styles = useMemo(
    () =>
      StyleSheet.create({
        bar: {
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
          paddingHorizontal: spacing.xl,
          paddingTop: spacing.md,
          paddingBottom: spacing.sm,
        },
        brand: {
          fontSize: 22,
          fontWeight: "900",
          color: colors.primary,
          letterSpacing: -0.4,
        },
        actions: {
          flexDirection: "row",
          alignItems: "center",
          gap: spacing.md,
        },
        iconBtn: {
          width: 36,
          height: 36,
          borderRadius: radius.pill,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: colors.surfaceContainerLow,
        },
        avatar: {
          width: 36,
          height: 36,
          borderRadius: radius.pill,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: colors.primary,
        },
        avatarText: {
          color: colors.onPrimary,
          fontWeight: "800",
          fontSize: 14,
        },
      }),
    [colors],
  );

  return (
    <View style={styles.bar}>
      <Pressable
        onPress={() => router.push("/(tabs)" as never)}
        hitSlop={8}
        style={({ pressed }) => pressed && { opacity: 0.6 }}
      >
        <Text style={styles.brand}>Fivo</Text>
      </Pressable>

      <View style={styles.actions}>
        {showSettings ? (
          <Pressable
            onPress={() => router.push("/settings" as never)}
            hitSlop={8}
            style={({ pressed }) => [
              styles.iconBtn,
              pressed && { opacity: 0.6 },
            ]}
            accessibilityLabel="Open settings"
          >
            <SymbolView
              name={{
                ios: "gearshape",
                android: "settings",
                web: "settings",
              }}
              tintColor={colors.onSurfaceVariant}
              size={20}
            />
          </Pressable>
        ) : null}
        <Pressable
          onPress={() => router.push("/(tabs)/profile" as never)}
          hitSlop={8}
          style={({ pressed }) => [styles.avatar, pressed && { opacity: 0.7 }]}
          accessibilityLabel="Open profile"
        >
          <Text style={styles.avatarText}>{initial ?? "·"}</Text>
        </Pressable>
      </View>
    </View>
  );
}
