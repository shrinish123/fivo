import {
  ApiError,
  deleteRecurring,
  getAccountsSummary,
  listRecurring,
  runDueRecurring,
  updateRecurring,
  type RecurringResponse,
} from "@fivo/api";
import { useRefreshStore } from "@fivo/store";
import { SymbolView } from "expo-symbols";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import ScreenHeader from "@/components/ScreenHeader";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

export default function RecurringScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [rules, setRules] = useState<RecurringResponse[]>([]);
  const [currency, setCurrency] = useState("USD");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [runningDue, setRunningDue] = useState(false);
  const [runMsg, setRunMsg] = useState<string | null>(null);
  // Use the global refresh tick instead of a local one — both pause/delete
  // here AND voice-driven changes elsewhere broadcast through the same
  // channel, and the home screen's recurring tile also re-fetches.
  const refreshTick = useRefreshStore((s) => s.tick);
  const bumpRefresh = useRefreshStore((s) => s.bump);

  async function onRunDue() {
    setRunningDue(true);
    setRunMsg(null);
    try {
      const res = await runDueRecurring();
      setRunMsg(res.message || "Ran due rules");
      bumpRefresh();
      setTimeout(() => setRunMsg(null), 3000);
    } catch (err) {
      setRunMsg(err instanceof ApiError ? err.message : "Couldn't run due rules");
      setTimeout(() => setRunMsg(null), 4000);
    } finally {
      setRunningDue(false);
    }
  }

  // A rule is "due" when its next_run_date is on/before today. The button
  // is enabled when at least one active rule meets this.
  const today = new Date().toISOString().slice(0, 10);
  const hasDue = rules.some((r) => r.is_active && r.next_run_date <= today);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [list, summary] = await Promise.all([
        listRecurring(),
        getAccountsSummary(),
      ]);
      setRules(list);
      setCurrency(summary.currency);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't load");
    }
  }, []);

  useEffect(() => {
    load().finally(() => setLoading(false));
  }, [load, refreshTick]);

  async function togglePause(rule: RecurringResponse) {
    try {
      await updateRecurring(rule.id, { is_active: !rule.is_active });
      bumpRefresh();
    } catch {
      // intentionally swallow; UI will look unchanged
    }
  }

  async function remove(rule: RecurringResponse) {
    try {
      await deleteRecurring(rule.id);
      bumpRefresh();
    } catch {
      // ignore
    }
  }

  const active = rules.filter((r) => r.is_active);
  const paused = rules.filter((r) => !r.is_active);

  return (
    <SafeAreaView style={styles.container} edges={["top"]}>
      <ScreenHeader />
      <ScrollView
        contentContainerStyle={styles.scroll}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            tintColor={colors.primary}
            onRefresh={async () => {
              setRefreshing(true);
              await load();
              setRefreshing(false);
            }}
          />
        }
      >
        <View style={styles.header}>
          <View style={styles.headerRow}>
            <View style={{ flex: 1 }}>
              <Text style={text.pageTitle}>Recurring</Text>
              <Text style={[text.meta, { marginTop: 4 }]}>
                Rules that auto-create transactions on a schedule.
              </Text>
            </View>
            <Pressable
              onPress={onRunDue}
              disabled={!hasDue || runningDue}
              style={({ pressed }) => [
                styles.runDueBtn,
                (!hasDue || runningDue) && { opacity: 0.4 },
                pressed && { opacity: 0.7 },
              ]}
            >
              {runningDue ? (
                <ActivityIndicator color={colors.onPrimary} size="small" />
              ) : (
                <SymbolView
                  name={{
                    ios: "play.circle.fill",
                    android: "play_arrow",
                    web: "play_arrow",
                  }}
                  tintColor={colors.onPrimary}
                  size={16}
                />
              )}
              <Text style={styles.runDueText}>Run due</Text>
            </Pressable>
          </View>
          {runMsg ? (
            <Text style={[text.meta, { marginTop: spacing.sm, color: colors.primary }]}>
              {runMsg}
            </Text>
          ) : null}
        </View>

        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ marginTop: 80 }} />
        ) : error ? (
          <Text style={styles.errorText}>{error}</Text>
        ) : rules.length === 0 ? (
          <Text style={styles.emptyText}>
            No recurring rules yet. Say{" "}
            <Text style={{ color: colors.primary }}>"monthly 200 Netflix"</Text>{" "}
            on the mic.
          </Text>
        ) : (
          <>
            {active.length > 0 ? (
              <Section
                title={`Active (${active.length})`}
                rules={active}
                currency={currency}
                onTogglePause={togglePause}
                onDelete={remove}
              />
            ) : null}
            {paused.length > 0 ? (
              <Section
                title={`Paused (${paused.length})`}
                rules={paused}
                currency={currency}
                onTogglePause={togglePause}
                onDelete={remove}
              />
            ) : null}
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

function Section({
  title,
  rules,
  currency,
  onTogglePause,
  onDelete,
}: {
  title: string;
  rules: RecurringResponse[];
  currency: string;
  onTogglePause: (r: RecurringResponse) => void;
  onDelete: (r: RecurringResponse) => void;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={{ marginTop: spacing.xl }}>
      <Text style={[text.label, { marginBottom: spacing.md }]}>{title}</Text>
      <View style={{ gap: spacing.md }}>
        {rules.map((r) => (
          <RuleRow
            key={r.id}
            rule={r}
            currency={currency}
            onTogglePause={() => onTogglePause(r)}
            onDelete={() => onDelete(r)}
          />
        ))}
      </View>
    </View>
  );
}

function RuleRow({
  rule,
  currency,
  onTogglePause,
  onDelete,
}: {
  rule: RecurringResponse;
  currency: string;
  onTogglePause: () => void;
  onDelete: () => void;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const isIncome = rule.transaction_type === "income";
  return (
    <View style={styles.ruleRow}>
      <View style={styles.ruleIconWrap}>
        <SymbolView
          name={{
            ios: isIncome ? "arrow.down.circle" : "play.tv",
            android: isIncome ? "payments" : "subscriptions",
            web: isIncome ? "payments" : "subscriptions",
          }}
          tintColor={colors.primary}
          size={20}
        />
      </View>
      <View style={{ flex: 1 }}>
        <View style={styles.ruleTitleRow}>
          <Text style={styles.ruleMerchant} numberOfLines={1}>
            {rule.merchant_name}
          </Text>
          <Text style={styles.ruleFreq}>
            {frequencyLabel(rule.frequency, rule.interval)}
          </Text>
        </View>
        <Text style={[text.meta, { marginTop: 2 }]}>
          Next on {rule.next_run_date}
          {rule.category ? ` · ${rule.category.name}` : ""}
        </Text>
        <View style={styles.ruleActions}>
          <Pressable
            onPress={onTogglePause}
            style={({ pressed }) => [
              styles.pillButton,
              pressed && { opacity: 0.6 },
            ]}
          >
            <Text style={styles.pillButtonText}>
              {rule.is_active ? "Pause" : "Resume"}
            </Text>
          </Pressable>
          <Pressable
            onPress={onDelete}
            style={({ pressed }) => [
              styles.pillButton,
              styles.dangerButton,
              pressed && { opacity: 0.6 },
            ]}
          >
            <Text style={[styles.pillButtonText, { color: colors.error }]}>
              Delete
            </Text>
          </Pressable>
        </View>
      </View>
      <Text
        style={[
          styles.ruleAmount,
          { color: isIncome ? colors.primary : colors.onSurface },
        ]}
      >
        {isIncome ? "+" : ""}
        {formatCurrency(Number(rule.amount), currency)}
      </Text>
    </View>
  );
}

function frequencyLabel(freq: string, interval: number): string {
  if (interval === 1) return freq.charAt(0).toUpperCase() + freq.slice(1);
  if (freq === "weekly" && interval === 2) return "Biweekly";
  if (freq === "monthly" && interval === 3) return "Quarterly";
  const unit =
    freq === "daily"
      ? "days"
      : freq === "weekly"
        ? "weeks"
        : freq === "monthly"
          ? "months"
          : "years";
  return `Every ${interval} ${unit}`;
}

function formatCurrency(amount: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${currency} ${amount.toFixed(2)}`;
  }
}

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.background },
  scroll: { padding: spacing.xl, paddingBottom: 120 },

  header: { marginBottom: spacing.lg },
  headerRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: spacing.md,
  },
  runDueBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: colors.primary,
    paddingHorizontal: spacing.md,
    paddingVertical: 8,
    borderRadius: radius.pill,
    marginTop: 4,
  },
  runDueText: {
    color: colors.onPrimary,
    fontSize: 11,
    fontWeight: "800",
    letterSpacing: 1.2,
    textTransform: "uppercase",
  },

  ruleRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: spacing.md,
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  ruleIconWrap: {
    width: 44,
    height: 44,
    borderRadius: radius.md,
    backgroundColor: colors.surfaceContainerHigh,
    alignItems: "center",
    justifyContent: "center",
  },
  ruleTitleRow: {
    flexDirection: "row",
    alignItems: "baseline",
    gap: spacing.sm,
    flexWrap: "wrap",
  },
  ruleMerchant: { ...text.bodySemibold },
  ruleFreq: {
    fontSize: 10,
    fontWeight: "700",
    letterSpacing: 1.2,
    color: colors.onSurfaceVariant,
    textTransform: "uppercase",
  },
  ruleAmount: { fontSize: 15, fontWeight: "700" },

  ruleActions: {
    flexDirection: "row",
    gap: spacing.sm,
    marginTop: spacing.sm,
  },
  pillButton: {
    paddingHorizontal: spacing.md,
    paddingVertical: 6,
    borderRadius: radius.pill,
    backgroundColor: colors.surfaceContainerHigh,
  },
  pillButtonText: {
    fontSize: 11,
    color: colors.onSurface,
    fontWeight: "600",
  },
  dangerButton: { backgroundColor: colors.error + "1A" },

  emptyText: {
    ...text.meta,
    textAlign: "center",
    marginTop: 80,
    paddingHorizontal: spacing.xl,
  },
  errorText: { color: colors.error, textAlign: "center", marginTop: 80 },
  });
