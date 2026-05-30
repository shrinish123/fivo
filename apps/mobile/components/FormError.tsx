import { SymbolView } from "expo-symbols";
import { useMemo } from "react";
import { StyleSheet, Text, View } from "react-native";

import { radius, spacing, useTheme } from "@/lib/theme";

/**
 * Inline error banner used by auth forms (and anywhere else that needs
 * to surface a recoverable error without yanking the user into a system
 * alert). Renders nothing when message is null.
 */
export function FormError({ message }: { message: string | null }) {
  const { colors } = useTheme();
  const styles = useMemo(
    () =>
      StyleSheet.create({
        wrap: {
          flexDirection: "row",
          alignItems: "flex-start",
          gap: spacing.sm,
          backgroundColor: colors.errorContainer + "26", // ~15% alpha
          borderColor: colors.error + "55",
          borderWidth: 1,
          borderRadius: radius.md,
          paddingHorizontal: spacing.md,
          paddingVertical: spacing.md,
          marginTop: spacing.lg,
        },
        text: {
          flex: 1,
          fontSize: 13,
          lineHeight: 18,
          color: colors.error,
          fontWeight: "500",
        },
      }),
    [colors],
  );

  if (!message) return null;
  return (
    <View style={styles.wrap} accessibilityRole="alert">
      <SymbolView
        name={{
          ios: "exclamationmark.triangle.fill",
          android: "error",
          web: "error",
        }}
        tintColor={colors.error}
        size={16}
      />
      <Text style={styles.text}>{message}</Text>
    </View>
  );
}
