import { getMe } from "@fivo/api";
import { useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useEffect, useMemo, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import Svg, { Rect } from "react-native-svg";

import { darkColors, lightColors, radius, spacing, useTheme } from "@/lib/theme";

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

// Fivo logo tile (same geometry as the web BrandMark): an ink square with
// five rounded bars, the centre one emerald. The brand tile stays ink in
// both themes, so it reads its colours from the fixed palettes rather than
// the active one; a hairline outline keeps it visible on the dark page.
function BrandTile({ size, stroke }: { size: number; stroke: string }) {
  const bar = lightColors.primaryContainer;
  return (
    <Svg viewBox="0 0 32 32" width={size} height={size}>
      <Rect
        x={0.5}
        y={0.5}
        width={31}
        height={31}
        rx={7}
        fill={lightColors.onSurface}
        stroke={stroke}
        strokeWidth={1}
      />
      <Rect x={5.75} y={11.3} width={3} height={9.4} rx={1.5} fill={bar} />
      <Rect x={10.13} y={8.8} width={3} height={14.4} rx={1.5} fill={bar} />
      <Rect x={14.5} y={6} width={3} height={20} rx={1.5} fill={darkColors.primary} />
      <Rect x={18.88} y={8.2} width={3} height={15.6} rx={1.5} fill={bar} />
      <Rect x={23.25} y={10.4} width={3} height={11.25} rx={1.5} fill={bar} />
    </Svg>
  );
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
          height: 48,
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
          paddingHorizontal: spacing.lg,
          backgroundColor: colors.background,
          borderBottomColor: colors.outlineVariant,
          borderBottomWidth: StyleSheet.hairlineWidth,
        },
        brandRow: {
          flexDirection: "row",
          alignItems: "center",
          gap: spacing.sm,
        },
        brand: {
          fontSize: 20,
          fontWeight: "600",
          color: colors.onSurface,
          letterSpacing: -0.6,
        },
        actions: {
          flexDirection: "row",
          alignItems: "center",
          gap: spacing.sm,
        },
        iconBtn: {
          width: 32,
          height: 32,
          borderRadius: radius.md,
          alignItems: "center",
          justifyContent: "center",
        },
        iconBtnPressed: { backgroundColor: colors.surfaceContainerHigh },
        avatar: {
          width: 32,
          height: 32,
          borderRadius: radius.pill,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: colors.primaryContainer,
        },
        avatarText: {
          color: colors.onPrimaryContainer,
          fontWeight: "600",
          fontSize: 13,
        },
      }),
    [colors],
  );

  return (
    <View style={styles.bar}>
      <Pressable
        onPress={() => router.push("/(tabs)" as never)}
        hitSlop={8}
        style={({ pressed }) => [styles.brandRow, pressed && { opacity: 0.6 }]}
      >
        <BrandTile size={22} stroke={colors.outlineVariant} />
        <Text style={styles.brand}>fivo</Text>
      </Pressable>

      <View style={styles.actions}>
        {showSettings ? (
          <Pressable
            onPress={() => router.push("/settings" as never)}
            hitSlop={8}
            style={({ pressed }) => [
              styles.iconBtn,
              pressed && styles.iconBtnPressed,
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
