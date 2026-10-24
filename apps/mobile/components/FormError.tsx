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
          backgroundColor: colors.errorContainer,
          borderColor: colors.error + "40",
          borderWidth: StyleSheet.hairlineWidth,
          borderRadius: radius.md,
          paddingHorizontal: spacing.md,
          paddingVertical: 10,
          marginTop: spacing.lg,
        },
        icon: { marginTop: 1 },
        text: {
          flex: 1,
          fontSize: 13.5,
          lineHeight: 19,
          color: colors.error,
        },
      }),
    [colors],
  );

  if (!message) return null;
  return (
    <View style={styles.wrap} accessibilityRole="alert">
      <SymbolView
        name={{
          ios: "exclamationmark.circle",
          android: "error",
          web: "error",
        }}
        tintColor={colors.error}
        size={16}
        style={styles.icon}
      />
      <Text style={styles.text}>{message}</Text>
    </View>
  );
}
