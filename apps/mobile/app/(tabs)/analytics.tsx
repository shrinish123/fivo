import {
  ApiError,
  getAccountsSummary,
  getBudgetContributions,
  getBudgetVsActual,
  getCategoryBreakdown,
  getMonthlySummary,
  getSpendingTrend,
  type BudgetContributionsResponse,
  type BudgetVsActualItem,
  type CategoryBreakdownItem,
  type MonthlySummaryResponse,
  type TrendPoint,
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
import {
  Button,
  Meta,
  Panel,
  PanelHeader,
  Row,
  StatStrip,
} from "@/components/ui";
import {
  downloadAndShare,
  monthlySummaryPdfFilename,
  transactionsCsvFilename,
} from "@/lib/exports";
import { spacing, useTheme } from "@/lib/theme";
import type { ColorPalette } from "@/lib/theme";

// Opacity ramp for the category swatches / stacked bar: one accent
// colour, ranked by weight, instead of a rainbow palette.
const SWATCH_OPACITY = [1, 0.75, 0.55, 0.4, 0.25];

export default function AnalyticsScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [currency, setCurrency] = useState("USD");
  const [month, setMonth] = useState<string>("");
  const [summary, setSummary] = useState<MonthlySummaryResponse | null>(null);
  const [budgets, setBudgets] = useState<BudgetVsActualItem[]>([]);
  const [trend, setTrend] = useState<TrendPoint[]>([]);
  const [breakdown, setBreakdown] = useState<CategoryBreakdownItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Single state for both formats — they're mutually exclusive from
  // the user's POV (one download at a time) and a literal lets us
  // toggle each button's spinner without an extra boolean.
  const [exporting, setExporting] = useState<"csv" | "pdf" | null>(null);
  const refreshTick = useRefreshStore((s) => s.tick);

  async function onExportCsv() {
    if (exporting) return;
    setExporting("csv");
    setError(null);
    try {
      // Mirror web: the Analytics-page CSV exports the current month
      // (not "all time") because the user is looking at month-scoped
      // analytics. The backend handles the month → date range itself
      // when no filter is provided, but being explicit avoids surprise.
      await downloadAndShare({
        path: "/exports/transactions.csv",
        filename: transactionsCsvFilename(),
        mimeType: "text/csv",
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't export");
    } finally {
      setExporting(null);
    }
  }

  async function onExportPdf() {
    if (exporting) return;
    setExporting("pdf");
    setError(null);
    try {
      await downloadAndShare({
        path: "/exports/summary.pdf",
        filename: monthlySummaryPdfFilename(month || undefined),
        mimeType: "application/pdf",
        query: { month: month || undefined },
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't export");
    } finally {
      setExporting(null);
    }
  }

  const load = useCallback(async () => {
    setError(null);
    try {
      // Defaults for category breakdown: current month, expenses only.
      const now = new Date();
      const firstOfMonth = new Date(now.getFullYear(), now.getMonth(), 1)
        .toISOString()
        .slice(0, 10);
      const today = now.toISOString().slice(0, 10);

      const [acc, m, bva, tr, cb] = await Promise.all([
        getAccountsSummary(),
        getMonthlySummary(),
        getBudgetVsActual(),
        getSpendingTrend(6),
        getCategoryBreakdown({
          date_from: firstOfMonth,
          date_to: today,
          transaction_type: "expense",
        }),
      ]);
      setCurrency(acc.currency);
      setSummary(m);
      setBudgets(bva.items);
      setMonth(bva.month);
      setTrend(tr.months);
      setBreakdown(cb.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't load");
    }
  }, []);

  useEffect(() => {
    load().finally(() => setLoading(false));
    // refreshTick is intentionally a dep so voice-driven changes refresh
    // analytics without a manual pull-to-refresh.
  }, [load, refreshTick]);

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
        <View style={styles.headerRow}>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={text.pageTitle}>Analytics</Text>
            <Meta style={{ marginTop: 2 }}>
              How your money behaves this month.
            </Meta>
          </View>
          <View style={styles.exportGroup}>
            <Button
              title="CSV"
              size="sm"
              variant="secondary"
              onPress={onExportCsv}
              disabled={exporting !== null}
              loading={exporting === "csv"}
              accessibilityLabel="Export transactions as CSV"
            />
            <Button
              title="PDF"
              size="sm"
              variant="secondary"
              onPress={onExportPdf}
              disabled={exporting !== null}
              loading={exporting === "pdf"}
              accessibilityLabel="Export monthly summary as PDF"
            />
          </View>
        </View>

        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ marginTop: 80 }} />
        ) : error ? (
          <Text style={styles.errorText}>{error}</Text>
        ) : (
          <>
            {summary ? (
              <MonthSummaryCard summary={summary} currency={currency} />
            ) : null}

            {trend.length > 0 ? (
              <Panel>
                <PanelHeader
                  title="Spending trend"
                  subtitle={`Last ${trend.length} months of expenses.`}
                />
                <SpendingTrendChart trend={trend} currency={currency} />
              </Panel>
            ) : null}

            {breakdown.length > 0 ? (
              <Panel>
                <PanelHeader
                  title="Category breakdown"
                  subtitle="Where this month's expenses went."
                />
                <CategoryBreakdownList items={breakdown} currency={currency} />
              </Panel>
            ) : null}

            <Panel>
              <PanelHeader title="Budget vs actual" />
              {budgets.length === 0 ? (
                <Meta style={styles.panelEmpty}>
                  No active budgets for this month yet.
                </Meta>
              ) : (
                budgets.map((b, i) => (
                  <BudgetRow
                    key={b.budget_id}
                    item={b}
                    month={month}
                    currency={currency}
                    first={i === 0}
                  />
                ))
              )}
            </Panel>
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

function SpendingTrendChart({
  trend,
  currency,
}: {
  trend: TrendPoint[];
  currency: string;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  // Normalize bars against the max expense across the window. We render
  // pure-RN <View>s scaled by % of max — avoids pulling in a chart lib
  // and matches the "minimal bar chart" feel the web uses.
  const maxExpense = Math.max(1, ...trend.map((t) => t.expense));
  // The current month is drawn at full strength, the history muted.
  // Fall back to the last bar if the window doesn't include this month.
  const now = new Date();
  const currentKey = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  const currentIdx = trend.findIndex((t) => t.month === currentKey);
  const highlightIdx = currentIdx >= 0 ? currentIdx : trend.length - 1;
  return (
    <View style={styles.trendBody}>
      <View style={styles.trendBars}>
        {trend.map((t, i) => {
          const pct = t.expense / maxExpense;
          const heightPct = Math.max(4, pct * 100); // floor so 0 still draws a sliver
          return (
            <View key={t.month} style={styles.trendBarCol}>
              <View
                style={[
                  styles.trendBarFill,
                  {
                    height: `${heightPct}%`,
                    opacity: i === highlightIdx ? 1 : 0.25,
                  },
                ]}
              />
            </View>
          );
        })}
      </View>
      <View style={styles.trendLabels}>
        {trend.map((t, i) => {
          const isCurrent = i === highlightIdx;
          return (
            <View key={t.month} style={styles.trendLabelCol}>
              <Text
                style={[styles.trendMonthLabel, isCurrent && styles.trendCurrentText]}
                numberOfLines={1}
              >
                {monthShort(t.month)}
              </Text>
              <Text
                style={[styles.trendAmount, isCurrent && styles.trendCurrentText]}
                numberOfLines={1}
                adjustsFontSizeToFit
              >
                {formatCompact(t.expense, currency)}
              </Text>
            </View>
          );
        })}
      </View>
    </View>
  );
}

function CategoryBreakdownList({
  items,
  currency,
}: {
  items: CategoryBreakdownItem[];
  currency: string;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  // Top 4 categories by amount; trailing "Other" lump if there are more.
  const sorted = [...items].sort((a, b) => b.amount - a.amount);
  const top = sorted.slice(0, 4);
  const rest = sorted.slice(4);
  const otherTotal = rest.reduce((s, i) => s + i.amount, 0);
  const otherPct = rest.reduce((s, i) => s + i.percentage, 0);
  const rows: Array<{
    key: string;
    name: string;
    amount: number;
    pct: number;
  }> = top.map((t) => ({
    key: t.category_id ?? t.category_name,
    name: t.category_name,
    amount: t.amount,
    pct: t.percentage,
  }));
  if (rest.length > 0) {
    rows.push({
      key: "__other",
      name: `Other (${rest.length})`,
      amount: otherTotal,
      pct: otherPct,
    });
  }

  return (
    <>
      {/* One stacked bar for the month; segments match the row swatches. */}
      <View style={styles.stackWrap}>
        <View style={styles.stackTrack}>
          {rows.map((r, i) => (
            <View
              key={r.key}
              style={[
                styles.stackSegment,
                {
                  flexGrow: Math.max(0, r.pct),
                  opacity: SWATCH_OPACITY[i] ?? 0.25,
                },
              ]}
            />
          ))}
        </View>
      </View>
      {rows.map((r, i) => (
        <Row key={r.key} first={i === 0} style={styles.compactRow}>
          <View
            style={[styles.swatch, { opacity: SWATCH_OPACITY[i] ?? 0.25 }]}
          />
          <Text style={styles.rowTitle} numberOfLines={1}>
            {r.name}
          </Text>
          <Text style={styles.breakdownAmount} numberOfLines={1}>
            {formatCurrency(r.amount, currency)}
          </Text>
          <Text style={styles.breakdownPct} numberOfLines={1}>
            {r.pct.toFixed(0)}%
          </Text>
        </Row>
      ))}
    </>
  );
}

function monthShort(yyyymm: string): string {
  // "2026-05" → "May"
  const [y, m] = yyyymm.split("-").map(Number);
  if (!y || !m) return yyyymm;
  return new Date(y, m - 1, 1).toLocaleString(undefined, { month: "short" });
}

function formatCompact(amount: number, currency: string): string {
  // 12345 → "$12k" — fits in the small bar label without overflowing.
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      notation: "compact",
      maximumFractionDigits: 1,
    }).format(amount);
  } catch {
    return `${currency} ${amount.toFixed(0)}`;
  }
}

function MonthSummaryCard({
  summary,
  currency,
}: {
  summary: MonthlySummaryResponse;
  currency: string;
}) {
  return (
    <StatStrip
      items={[
        {
          label: "Income",
          value: formatCurrency(summary.income, currency, true),
          tone: "primary",
        },
        {
          label: "Expenses",
          value: formatCurrency(summary.expense, currency, true),
        },
      ]}
    />
  );
}

function BudgetRow({
  item,
  month,
  currency,
  first,
}: {
  item: BudgetVsActualItem;
  month: string;
  currency: string;
  first: boolean;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [expanded, setExpanded] = useState(false);
  const [contrib, setContrib] = useState<BudgetContributionsResponse | null>(
    null,
  );
  const [loading, setLoading] = useState(false);
  const refreshTick = useRefreshStore((s) => s.tick);

  // Invalidate cached contributions when something elsewhere changed the
  // underlying data (voice command, edit, delete). The fetch below will
  // re-run if this row is still expanded.
  useEffect(() => {
    setContrib(null);
  }, [refreshTick]);

  useEffect(() => {
    if (!expanded || contrib) return;
    setLoading(true);
    getBudgetContributions({
      month,
      categoryId: item.category_id ?? null,
    })
      .then(setContrib)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [expanded, contrib, month, item.category_id]);

  const pct = Math.min(100, item.utilization_pct);
  const over = item.utilization_pct > 100;

  return (
    <Row first={first} style={styles.budgetRow}>
      <Pressable
        onPress={() => setExpanded((v) => !v)}
        style={({ pressed }) => [styles.budgetHeader, pressed && { opacity: 0.7 }]}
      >
        <SymbolView
          name={{
            ios: expanded ? "chevron.down" : "chevron.right",
            android: expanded ? "expand_more" : "chevron_right",
            web: expanded ? "expand_more" : "chevron_right",
          }}
          tintColor={colors.onSurfaceVariant}
          size={14}
        />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={styles.rowTitle} numberOfLines={1}>
            {item.category_name}
          </Text>
          <Meta
            style={[styles.num, over && { color: colors.error }]}
            numberOfLines={1}
          >
            {formatCurrency(item.actual, currency)} /{" "}
            {formatCurrency(item.budgeted, currency)} ·{" "}
            {item.utilization_pct.toFixed(0)}%
          </Meta>
        </View>
      </Pressable>
      <View style={styles.barTrack}>
        <View
          style={[
            styles.barFill,
            {
              width: `${pct}%`,
              backgroundColor: over ? colors.error : colors.primary,
            },
          ]}
        />
      </View>

      {expanded ? (
        <View style={styles.expandWrap}>
          {loading ? (
            <ActivityIndicator
              color={colors.primary}
              size="small"
              style={{ paddingVertical: spacing.sm }}
            />
          ) : contrib && contrib.items.length > 0 ? (
            contrib.items.map((c, i) => (
              <View
                key={`${c.transaction_id}-${c.is_distributed ? "d" : "n"}`}
                style={[styles.contribRow, i > 0 && styles.contribDivider]}
              >
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Text style={styles.contribMerchant} numberOfLines={1}>
                    {c.merchant_name}
                  </Text>
                  {c.is_distributed ? (
                    <Meta style={styles.num} numberOfLines={1}>
                      {formatCurrency(c.contribution, currency)} of{" "}
                      {formatCurrency(c.source_amount, currency)} ·{" "}
                      {c.distribution_months} mo
                    </Meta>
                  ) : null}
                </View>
                <Text style={styles.contribAmount} numberOfLines={1}>
                  {formatCurrency(c.contribution, currency)}
                </Text>
              </View>
            ))
          ) : (
            <Meta style={{ paddingVertical: spacing.sm }}>
              No contributions yet.
            </Meta>
          )}
        </View>
      ) : null}
    </Row>
  );
}

function formatCurrency(
  amount: number,
  currency: string,
  rounded = false,
): string {
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: rounded ? 0 : 2,
      maximumFractionDigits: rounded ? 0 : 2,
    }).format(amount);
  } catch {
    return `${currency} ${amount.toFixed(rounded ? 0 : 2)}`;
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
      marginBottom: spacing.xs,
    },
    exportGroup: {
      flexDirection: "row",
      gap: spacing.sm,
      marginTop: 2,
    },

    panelEmpty: {
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.lg,
    },

    rowTitle: {
      flex: 1,
      minWidth: 0,
      fontSize: 15,
      fontWeight: "500",
      color: colors.onSurface,
    },
    num: { fontVariant: ["tabular-nums"] },

    // Spending trend: flat bars on a hairline baseline, labels below.
    trendBody: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.lg,
      paddingBottom: spacing.md,
    },
    trendBars: {
      flexDirection: "row",
      height: 112,
      gap: spacing.sm,
      borderBottomColor: colors.outlineVariant,
      borderBottomWidth: HAIRLINE,
    },
    trendBarCol: { flex: 1, justifyContent: "flex-end" },
    trendBarFill: {
      width: "100%",
      backgroundColor: colors.primary,
      borderTopLeftRadius: 3,
      borderTopRightRadius: 3,
    },
    trendLabels: {
      flexDirection: "row",
      gap: spacing.sm,
      marginTop: spacing.sm,
    },
    trendLabelCol: { flex: 1, alignItems: "center", minWidth: 0 },
    trendMonthLabel: {
      fontSize: 11.5,
      fontWeight: "500",
      color: colors.onSurfaceVariant,
    },
    trendAmount: {
      marginTop: 2,
      fontSize: 11.5,
      color: colors.onSurfaceVariant,
      fontVariant: ["tabular-nums"],
    },
    trendCurrentText: { color: colors.onSurface },

    // Category breakdown
    stackWrap: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.md,
      paddingBottom: spacing.sm,
    },
    stackTrack: {
      flexDirection: "row",
      height: 8,
      gap: 2,
      borderRadius: 2,
      overflow: "hidden",
    },
    stackSegment: {
      flexBasis: 0,
      backgroundColor: colors.primary,
    },
    compactRow: {
      minHeight: 44,
      paddingVertical: spacing.sm + 2,
      gap: spacing.sm + 2,
    },
    swatch: {
      width: 10,
      height: 10,
      borderRadius: 2,
      backgroundColor: colors.primary,
    },
    breakdownAmount: {
      fontSize: 15,
      fontWeight: "500",
      color: colors.onSurface,
      fontVariant: ["tabular-nums"],
    },
    breakdownPct: {
      width: 40,
      fontSize: 13,
      color: colors.onSurfaceVariant,
      textAlign: "right",
      fontVariant: ["tabular-nums"],
    },

    // Budgets
    budgetRow: {
      flexDirection: "column",
      alignItems: "stretch",
      gap: spacing.sm,
    },
    budgetHeader: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.sm,
    },
    barTrack: {
      height: 4,
      borderRadius: 2,
      backgroundColor: colors.surfaceContainerHigh,
      overflow: "hidden",
      marginLeft: 22,
    },
    barFill: { height: "100%", borderRadius: 2 },

    expandWrap: {
      marginLeft: 22,
      marginTop: spacing.xs,
      borderTopColor: colors.outlineVariant,
      borderTopWidth: HAIRLINE,
    },
    contribRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.md,
      paddingVertical: spacing.sm,
    },
    contribDivider: {
      borderTopColor: colors.outlineVariant,
      borderTopWidth: HAIRLINE,
    },
    contribMerchant: {
      fontSize: 14,
      fontWeight: "500",
      color: colors.onSurface,
    },
    contribAmount: {
      fontSize: 14,
      fontWeight: "500",
      color: colors.onSurface,
      fontVariant: ["tabular-nums"],
    },

    errorText: { color: colors.error, textAlign: "center", marginTop: 80 },
  });
