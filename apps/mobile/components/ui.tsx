import { type ReactNode, useMemo } from "react";
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  View,
  type StyleProp,
  type TextStyle,
  type ViewStyle,
} from "react-native";

import { radius, spacing, useTheme } from "@/lib/theme";

// Mobile counterparts of the web app's `ui-*` primitives: one bordered
// panel style, hairline-divided rows, 40px buttons, quiet chips. Screens
// compose these instead of hand-rolling cards so the whole app keeps one
// calm, dense look in both themes.

const HAIRLINE = StyleSheet.hairlineWidth;

function useUiStyles() {
  const { colors } = useTheme();
  return useMemo(
    () =>
      StyleSheet.create({
        panel: {
          backgroundColor: colors.surfaceContainer,
          borderColor: colors.outlineVariant,
          borderWidth: HAIRLINE,
          borderRadius: radius.lg,
          overflow: "hidden",
        },
        panelHeader: {
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
          gap: spacing.md,
          minHeight: 48,
          paddingHorizontal: spacing.lg,
          paddingVertical: spacing.sm,
          borderBottomColor: colors.outlineVariant,
          borderBottomWidth: HAIRLINE,
        },
        panelTitle: { fontSize: 15, fontWeight: "600", color: colors.onSurface },
        panelSubtitle: { fontSize: 13, color: colors.onSurfaceVariant, marginTop: 2 },
        row: {
          flexDirection: "row",
          alignItems: "center",
          gap: spacing.md,
          paddingHorizontal: spacing.lg,
          paddingVertical: spacing.md,
          minHeight: 56,
        },
        rowDivider: { borderTopColor: colors.outlineVariant, borderTopWidth: HAIRLINE },
        rowPressed: { backgroundColor: colors.surfaceContainerHigh },
        label: { fontSize: 12.5, fontWeight: "500", color: colors.onSurfaceVariant },
        meta: { fontSize: 13, color: colors.onSurfaceVariant },
        btn: {
          height: 40,
          paddingHorizontal: spacing.lg,
          borderRadius: radius.md,
          borderWidth: HAIRLINE,
          borderColor: "transparent",
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "center",
          gap: spacing.sm,
        },
        btnSm: { height: 32, paddingHorizontal: spacing.md },
        btnPrimary: { backgroundColor: colors.onSurface },
        btnSecondary: {
          backgroundColor: colors.surfaceContainer,
          borderColor: colors.outlineVariant,
        },
        btnGhost: { backgroundColor: "transparent" },
        btnDanger: { backgroundColor: "transparent", borderColor: colors.error },
        btnText: { fontSize: 15, fontWeight: "500" },
        btnTextSm: { fontSize: 13.5 },
        chip: {
          flexDirection: "row",
          alignItems: "center",
          gap: 4,
          height: 22,
          paddingHorizontal: 6,
          borderRadius: radius.sm - 2,
          borderWidth: HAIRLINE,
          borderColor: colors.outlineVariant,
          alignSelf: "flex-start",
        },
        chipText: { fontSize: 11.5, fontWeight: "500", color: colors.onSurfaceVariant },
        statStrip: { flexDirection: "row" },
        statCell: { flex: 1, paddingHorizontal: spacing.lg, paddingVertical: spacing.md },
        statCellDivider: { borderLeftColor: colors.outlineVariant, borderLeftWidth: HAIRLINE },
        statValue: {
          marginTop: 4,
          fontSize: 20,
          fontWeight: "600",
          letterSpacing: -0.3,
          color: colors.onSurface,
          fontVariant: ["tabular-nums"],
        },
      }),
    [colors],
  );
}

export function Panel({
  children,
  style,
  testID,
}: {
  children: ReactNode;
  style?: StyleProp<ViewStyle>;
  testID?: string;
}) {
  const s = useUiStyles();
  return (
    <View style={[s.panel, style]} testID={testID}>
      {children}
    </View>
  );
}

export function PanelHeader({
  title,
  subtitle,
  right,
}: {
  title: string;
  subtitle?: string;
  right?: ReactNode;
}) {
  const s = useUiStyles();
  return (
    <View style={s.panelHeader}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={s.panelTitle} numberOfLines={1}>
          {title}
        </Text>
        {subtitle ? <Text style={s.panelSubtitle}>{subtitle}</Text> : null}
      </View>
      {right}
    </View>
  );
}

/** A list row. Pass `first` for the top row so it skips the divider. */
export function Row({
  children,
  first = false,
  onPress,
  style,
  testID,
}: {
  children: ReactNode;
  first?: boolean;
  onPress?: () => void;
  style?: StyleProp<ViewStyle>;
  testID?: string;
}) {
  const s = useUiStyles();
  const base = [s.row, !first && s.rowDivider, style];
  if (!onPress) {
    return (
      <View style={base} testID={testID}>
        {children}
      </View>
    );
  }
  return (
    <Pressable
      onPress={onPress}
      testID={testID}
      style={({ pressed }) => [...base, pressed && s.rowPressed]}
    >
      {children}
    </Pressable>
  );
}

export function Label({ children, style }: { children: ReactNode; style?: StyleProp<TextStyle> }) {
  const s = useUiStyles();
  return <Text style={[s.label, style]}>{children}</Text>;
}

export function Meta({
  children,
  style,
  numberOfLines,
}: {
  children: ReactNode;
  style?: StyleProp<TextStyle>;
  numberOfLines?: number;
}) {
  const s = useUiStyles();
  return (
    <Text style={[s.meta, style]} numberOfLines={numberOfLines}>
      {children}
    </Text>
  );
}

export function Chip({ children, tone = "default" }: { children: ReactNode; tone?: "default" | "error" }) {
  const s = useUiStyles();
  const { colors } = useTheme();
  return (
    <View style={[s.chip, tone === "error" && { borderColor: colors.error }]}>
      <Text style={[s.chipText, tone === "error" && { color: colors.error }]}>{children}</Text>
    </View>
  );
}

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

export function Button({
  title,
  onPress,
  variant = "secondary",
  size = "md",
  disabled = false,
  loading = false,
  icon,
  style,
  testID,
  accessibilityLabel,
}: {
  title?: string;
  onPress?: () => void;
  variant?: ButtonVariant;
  size?: "md" | "sm";
  disabled?: boolean;
  loading?: boolean;
  icon?: ReactNode;
  style?: StyleProp<ViewStyle>;
  testID?: string;
  accessibilityLabel?: string;
}) {
  const s = useUiStyles();
  const { colors } = useTheme();
  const fg =
    variant === "primary"
      ? colors.surface
      : variant === "danger"
        ? colors.error
        : variant === "ghost"
          ? colors.onSurfaceVariant
          : colors.onSurface;
  const variantStyle =
    variant === "primary"
      ? s.btnPrimary
      : variant === "danger"
        ? s.btnDanger
        : variant === "ghost"
          ? s.btnGhost
          : s.btnSecondary;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled || loading}
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? title}
      style={({ pressed }) => [
        s.btn,
        size === "sm" && s.btnSm,
        variantStyle,
        (disabled || loading) && { opacity: 0.5 },
        pressed && { opacity: 0.8 },
        style,
      ]}
    >
      {loading ? <ActivityIndicator size="small" color={fg} /> : icon}
      {title ? (
        <Text style={[s.btnText, size === "sm" && s.btnTextSm, { color: fg }]}>{title}</Text>
      ) : null}
    </Pressable>
  );
}

/** One panel split into equal cells by hairlines (balance / income / spend). */
export function StatStrip({
  items,
}: {
  items: Array<{ label: string; value: ReactNode; meta?: string; tone?: "default" | "error" | "primary" }>;
}) {
  const s = useUiStyles();
  const { colors } = useTheme();
  return (
    <Panel>
      <View style={s.statStrip}>
        {items.map((it, i) => (
          <View key={it.label} style={[s.statCell, i > 0 && s.statCellDivider]}>
            <Text style={s.label} numberOfLines={1}>
              {it.label}
            </Text>
            <Text
              style={[
                s.statValue,
                it.tone === "error" && { color: colors.error },
                it.tone === "primary" && { color: colors.primary },
              ]}
              numberOfLines={1}
              adjustsFontSizeToFit
            >
              {it.value}
            </Text>
            {it.meta ? (
              <Text style={[s.meta, { marginTop: 2 }]} numberOfLines={1}>
                {it.meta}
              </Text>
            ) : null}
          </View>
        ))}
      </View>
    </Panel>
  );
}
