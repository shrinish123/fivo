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
  downloadAndShare,
  monthlySummaryPdfFilename,
  transactionsCsvFilename,
} from "@/lib/exports";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

export default function AnalyticsScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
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
        <View style={[styles.header, styles.headerRow]}>
          <View style={{ flex: 1 }}>
            <Text style={text.pageTitle}>Analytics</Text>
            <Text style={[text.meta, { marginTop: 4 }]}>
              How your money behaves this month.
            </Text>
          </View>
          <View style={styles.exportGroup}>
            <Pressable
              onPress={onExportCsv}
              disabled={exporting !== null}
              style={({ pressed }) => [
                styles.exportPill,
                exporting !== null && { opacity: 0.5 },
                pressed && { opacity: 0.7 },
              ]}
              accessibilityLabel="Export transactions as CSV"
            >
              {exporting === "csv" ? (
                <ActivityIndicator
                  color={colors.onSurfaceVariant}
                  size="small"
                />
              ) : (
                <Text style={styles.exportPillText}>CSV</Text>
              )}
            </Pressable>
            <Pressable
              onPress={onExportPdf}
              disabled={exporting !== null}
              style={({ pressed }) => [
                styles.exportPill,
                exporting !== null && { opacity: 0.5 },
                pressed && { opacity: 0.7 },
              ]}
              accessibilityLabel="Export monthly summary as PDF"
            >
              {exporting === "pdf" ? (
                <ActivityIndicator
                  color={colors.onSurfaceVariant}
                  size="small"
                />
              ) : (
                <Text style={styles.exportPillText}>PDF</Text>
              )}
            </Pressable>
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
              <>
                <Text style={[text.sectionTitle, { marginTop: spacing.xxl }]}>
                  Spending trend
                </Text>
                <Text style={[text.meta, { marginTop: 4 }]}>
                  Last {trend.length} months of expenses.
                </Text>
                <SpendingTrendChart trend={trend} currency={currency} />
              </>
            ) : null}

            {breakdown.length > 0 ? (
              <>
                <Text style={[text.sectionTitle, { marginTop: spacing.xxl }]}>
                  Category breakdown
                </Text>
                <Text style={[text.meta, { marginTop: 4 }]}>
                  Where this month's expenses went.
                </Text>
                <CategoryBreakdownList items={breakdown} currency={currency} />
              </>
            ) : null}

            <Text style={[text.sectionTitle, { marginTop: spacing.xxl }]}>
              Budget vs actual
            </Text>
            {budgets.length === 0 ? (
              <Text style={[text.meta, { marginTop: spacing.lg }]}>
                No active budgets for this month yet.
              </Text>
            ) : (
              <View style={{ gap: spacing.md, marginTop: spacing.lg }}>
                {budgets.map((b) => (
                  <BudgetRow
                    key={b.budget_id}
                    item={b}
                    month={month}
                    currency={currency}
                  />
                ))}
              </View>
            )}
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
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  // Normalize bars against the max expense across the window. We render
  // pure-RN <View>s scaled by % of max — avoids pulling in a chart lib
  // and matches the "minimal bar chart" feel the web uses.
  const maxExpense = Math.max(1, ...trend.map((t) => t.expense));
  return (
    <View style={styles.trendCard}>
      <View style={styles.trendBars}>
        {trend.map((t) => {
          const pct = t.expense / maxExpense;
          const heightPct = Math.max(4, pct * 100); // floor so 0 still draws a sliver
          return (
            <View key={t.month} style={styles.trendCol}>
              <View style={styles.trendBarTrack}>
                <View
                  style={[
                    styles.trendBarFill,
                    { height: `${heightPct}%` },
                  ]}
                />
              </View>
              <Text style={styles.trendMonthLabel}>{monthShort(t.month)}</Text>
              <Text style={styles.trendAmount}>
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
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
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
    <View style={{ marginTop: spacing.lg, gap: spacing.md }}>
      {rows.map((r) => (
        <View key={r.key} style={styles.breakdownRow}>
          <View style={styles.breakdownHeader}>
            <Text style={styles.breakdownName} numberOfLines={1}>
              {r.name}
            </Text>
            <Text style={styles.breakdownAmount}>
              {formatCurrency(r.amount, currency)}
            </Text>
          </View>
          <View style={styles.barTrack}>
            <View
              style={[
                styles.barFill,
                {
                  width: `${Math.min(100, r.pct)}%`,
                  backgroundColor: colors.primary,
                },
              ]}
            />
          </View>
          <Text style={styles.breakdownPct}>{r.pct.toFixed(0)}%</Text>
        </View>
      ))}
    </View>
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
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.bentoRow}>
      <View style={styles.bentoCard}>
        <Text style={text.label}>Income</Text>
        <Text style={styles.bentoAmount}>
          {formatCurrency(summary.income, currency, true)}
        </Text>
      </View>
      <View style={styles.bentoCard}>
        <Text style={text.label}>Expenses</Text>
        <Text style={styles.bentoAmount}>
          {formatCurrency(summary.expense, currency, true)}
        </Text>
      </View>
    </View>
  );
}

function BudgetRow({
  item,
  month,
  currency,
}: {
  item: BudgetVsActualItem;
  month: string;
  currency: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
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
    <View style={styles.budgetCard}>
      <Pressable
        onPress={() => setExpanded((v) => !v)}
        style={styles.budgetHeader}
      >
        <View style={{ flex: 1 }}>
          <View style={styles.budgetTitleRow}>
            <SymbolView
              name={{
                ios: expanded ? "chevron.down" : "chevron.right",
                android: expanded ? "expand_more" : "chevron_right",
                web: expanded ? "expand_more" : "chevron_right",
              }}
              tintColor={colors.onSurfaceVariant}
              size={14}
            />
            <Text style={styles.budgetCategory}>{item.category_name}</Text>
          </View>
          <Text
            style={[
              styles.budgetAmounts,
              { color: over ? colors.error : colors.onSurfaceVariant },
            ]}
          >
            {formatCurrency(item.actual, currency)} /{" "}
            {formatCurrency(item.budgeted, currency)} ·{" "}
            {item.utilization_pct.toFixed(0)}%
          </Text>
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
            <ActivityIndicator color={colors.primary} size="small" />
          ) : contrib && contrib.items.length > 0 ? (
            <View style={{ gap: spacing.sm }}>
              {contrib.items.map((c) => (
                <View
                  key={`${c.transaction_id}-${c.is_distributed ? "d" : "n"}`}
                  style={styles.contribRow}
                >
                  <View style={{ flex: 1 }}>
                    <Text style={styles.contribMerchant} numberOfLines={1}>
                      {c.merchant_name}
                    </Text>
                    {c.is_distributed ? (
                      <Text style={styles.contribDist} numberOfLines={1}>
                        {formatCurrency(c.contribution, currency)} of{" "}
                        {formatCurrency(c.source_amount, currency)} ·{" "}
                        {c.distribution_months} mo
                      </Text>
                    ) : null}
                  </View>
                  <Text style={styles.contribAmount}>
                    {formatCurrency(c.contribution, currency)}
                  </Text>
                </View>
              ))}
            </View>
          ) : (
            <Text style={text.meta}>No contributions yet.</Text>
          )}
        </View>
      ) : null}
    </View>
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

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.background },
  scroll: { padding: spacing.xl, paddingBottom: 120 },

  header: { marginBottom: spacing.xl },
  headerRow: { flexDirection: "row", alignItems: "flex-start" },
  exportGroup: {
    flexDirection: "row",
    gap: 6,
    marginTop: 4,
  },
  exportPill: {
    minWidth: 48,
    height: 32,
    paddingHorizontal: spacing.sm,
    borderRadius: radius.pill,
    backgroundColor: colors.surfaceContainerHigh,
    alignItems: "center",
    justifyContent: "center",
  },
  exportPillText: {
    color: colors.onSurfaceVariant,
    fontSize: 11,
    fontWeight: "800",
    letterSpacing: 1.2,
  },

  bentoRow: { flexDirection: "row", gap: spacing.md },
  bentoCard: {
    flex: 1,
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.lg,
    padding: spacing.lg,
    gap: spacing.sm,
  },
  bentoAmount: {
    fontSize: 22,
    fontWeight: "800",
    color: colors.onSurface,
    letterSpacing: -0.3,
  },

  budgetCard: {
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  budgetHeader: {},
  budgetTitleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
  },
  budgetCategory: {
    fontSize: 14,
    fontWeight: "700",
    color: colors.onSurface,
  },
  budgetAmounts: {
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 0.4,
    marginTop: 4,
    marginLeft: 18,
  },
  barTrack: {
    height: 6,
    borderRadius: radius.pill,
    backgroundColor: colors.surfaceContainerHigh,
    marginTop: spacing.md,
    overflow: "hidden",
  },
  barFill: { height: "100%" },

  expandWrap: {
    marginTop: spacing.md,
    paddingTop: spacing.md,
    borderTopColor: colors.outlineVariant + "44",
    borderTopWidth: 1,
  },
  contribRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
  },
  contribMerchant: {
    fontSize: 13,
    color: colors.onSurface,
    fontWeight: "600",
  },
  contribDist: { ...text.meta, fontSize: 10, marginTop: 2 },
  contribAmount: {
    fontSize: 13,
    fontWeight: "700",
    color: colors.onSurface,
  },

  errorText: { color: colors.error, textAlign: "center", marginTop: 80 },

  trendCard: {
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radius.lg,
    padding: spacing.lg,
    marginTop: spacing.lg,
  },
  trendBars: {
    flexDirection: "row",
    alignItems: "flex-end",
    justifyContent: "space-between",
    height: 120,
    gap: spacing.sm,
  },
  trendCol: { flex: 1, alignItems: "center", gap: 6 },
  trendBarTrack: {
    width: "100%",
    flex: 1,
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.sm,
    justifyContent: "flex-end",
    overflow: "hidden",
  },
  trendBarFill: {
    width: "100%",
    backgroundColor: colors.primary,
    borderRadius: radius.sm,
  },
  trendMonthLabel: {
    fontSize: 9,
    fontWeight: "700",
    letterSpacing: 0.6,
    color: colors.onSurfaceVariant,
    textTransform: "uppercase",
  },
  trendAmount: {
    fontSize: 10,
    fontWeight: "700",
    color: colors.onSurface,
  },

  breakdownRow: { gap: 6 },
  breakdownHeader: {
    flexDirection: "row",
    alignItems: "baseline",
    justifyContent: "space-between",
  },
  breakdownName: {
    fontSize: 13,
    fontWeight: "700",
    color: colors.onSurface,
    flex: 1,
    marginRight: spacing.sm,
  },
  breakdownAmount: {
    fontSize: 13,
    fontWeight: "800",
    color: colors.onSurface,
  },
  breakdownPct: {
    fontSize: 10,
    fontWeight: "700",
    color: colors.onSurfaceVariant,
    letterSpacing: 0.4,
    textAlign: "right",
  },
});
