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
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import ScreenHeader from "@/components/ScreenHeader";
import { Button, Chip, Label, Meta, Panel, Row } from "@/components/ui";
import { spacing, useTheme } from "@/lib/theme";
import type { ColorPalette } from "@/lib/theme";

export default function RecurringScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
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
        <View>
          <View style={styles.headerRow}>
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={text.pageTitle}>Recurring</Text>
              <Meta style={{ marginTop: 2 }}>
                Rules that auto-create transactions on a schedule.
              </Meta>
            </View>
            <Button
              title="Run due"
              size="sm"
              variant="secondary"
              onPress={onRunDue}
              disabled={!hasDue}
              loading={runningDue}
              style={{ marginTop: 2 }}
              icon={
                <SymbolView
                  name={{
                    ios: "play.fill",
                    android: "play_arrow",
                    web: "play_arrow",
                  }}
                  tintColor={colors.onSurface}
                  size={13}
                />
              }
            />
          </View>
          {runMsg ? (
            <Meta style={{ marginTop: spacing.sm, color: colors.primary }}>
              {runMsg}
            </Meta>
          ) : null}
        </View>

        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ marginTop: 80 }} />
        ) : error ? (
          <Text style={styles.errorText}>{error}</Text>
        ) : rules.length === 0 ? (
          <Panel>
            <Meta style={styles.emptyText}>
              No recurring rules yet. Say{" "}
              <Text style={{ color: colors.onSurface, fontWeight: "500" }}>
                "monthly 200 Netflix"
              </Text>{" "}
              on the mic.
            </Meta>
          </Panel>
        ) : (
          // One panel; Active / Paused are labelled groups inside it.
          <Panel>
            {active.length > 0 ? (
              <Section
                title={`Active (${active.length})`}
                first
                rules={active}
                currency={currency}
                onTogglePause={togglePause}
                onDelete={remove}
              />
            ) : null}
            {paused.length > 0 ? (
              <Section
                title={`Paused (${paused.length})`}
                first={active.length === 0}
                rules={paused}
                currency={currency}
                onTogglePause={togglePause}
                onDelete={remove}
              />
            ) : null}
          </Panel>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

function Section({
  title,
  first,
  rules,
  currency,
  onTogglePause,
  onDelete,
}: {
  title: string;
  first: boolean;
  rules: RecurringResponse[];
  currency: string;
  onTogglePause: (r: RecurringResponse) => void;
  onDelete: (r: RecurringResponse) => void;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <>
      <View style={[styles.groupHeader, !first && styles.groupHeaderDivider]}>
        <Label>{title}</Label>
      </View>
      {rules.map((r, i) => (
        <RuleRow
          key={r.id}
          rule={r}
          first={i === 0}
          currency={currency}
          onTogglePause={() => onTogglePause(r)}
          onDelete={() => onDelete(r)}
        />
      ))}
    </>
  );
}

function RuleRow({
  rule,
  first,
  currency,
  onTogglePause,
  onDelete,
}: {
  rule: RecurringResponse;
  first: boolean;
  currency: string;
  onTogglePause: () => void;
  onDelete: () => void;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const isIncome = rule.transaction_type === "income";
  return (
    <Row first={first} style={styles.ruleRow}>
      <View style={styles.ruleIcon}>
        <SymbolView
          name={{
            ios: isIncome ? "arrow.down.circle" : "play.tv",
            android: isIncome ? "payments" : "subscriptions",
            web: isIncome ? "payments" : "subscriptions",
          }}
          tintColor={colors.onSurfaceVariant}
          size={18}
        />
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <View style={styles.ruleTitleRow}>
          <Text style={styles.ruleMerchant} numberOfLines={1}>
            {rule.merchant_name}
          </Text>
          <Chip>{frequencyLabel(rule.frequency, rule.interval)}</Chip>
        </View>
        <Meta style={{ marginTop: 2 }} numberOfLines={1}>
          Next on {rule.next_run_date}
          {rule.category ? ` · ${rule.category.name}` : ""}
        </Meta>
        <View style={styles.ruleActions}>
          <Button
            title={rule.is_active ? "Pause" : "Resume"}
            size="sm"
            variant="secondary"
            onPress={onTogglePause}
          />
          <Button title="Delete" size="sm" variant="danger" onPress={onDelete} />
        </View>
      </View>
      <Text
        style={[
          styles.ruleAmount,
          { color: isIncome ? colors.primary : colors.onSurface },
        ]}
        numberOfLines={1}
      >
        {isIncome ? "+" : ""}
        {formatCurrency(Number(rule.amount), currency)}
      </Text>
    </Row>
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

const HAIRLINE = StyleSheet.hairlineWidth;

const makeStyles = (colors: ColorPalette) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.background },
    scroll: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.lg,
      paddingBottom: 120,
      gap: spacing.lg,
    },

    headerRow: {
      flexDirection: "row",
      alignItems: "flex-start",
      gap: spacing.md,
    },

    groupHeader: {
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.sm,
      backgroundColor: colors.surfaceContainerLow,
      borderBottomColor: colors.outlineVariant,
      borderBottomWidth: HAIRLINE,
    },
    groupHeaderDivider: {
      borderTopColor: colors.outlineVariant,
      borderTopWidth: HAIRLINE,
    },

    ruleRow: { alignItems: "flex-start" },
    // Aligns the 18px glyph with the 15px title's line box.
    ruleIcon: { width: 20, height: 20, alignItems: "center", justifyContent: "center" },
    ruleTitleRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.sm,
    },
    ruleMerchant: {
      flexShrink: 1,
      fontSize: 15,
      fontWeight: "500",
      color: colors.onSurface,
    },
    ruleAmount: {
      fontSize: 15,
      fontWeight: "500",
      fontVariant: ["tabular-nums"],
    },
    ruleActions: {
      flexDirection: "row",
      gap: spacing.sm,
      marginTop: spacing.sm,
    },

    emptyText: {
      textAlign: "center",
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.xl,
    },
    errorText: { color: colors.error, textAlign: "center", marginTop: 80 },
  });
