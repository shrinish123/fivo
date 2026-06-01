import {
  ApiError,
  getAccountsSummary,
  getInsightsFeed,
  getMe,
  getMonthlySummary,
  getOverallBudgetProgress,
  getRecentTransactions,
  listRecurring,
  type AccountSummaryResponse,
  type BudgetOverallProgressResponse,
  type InsightResponse,
  type MonthlySummaryResponse,
  type RecurringResponse,
  type TransactionResponse,
  type UserResponse,
} from "@fivo/api";
import { useRefreshStore } from "@fivo/store";
import { useFocusEffect, useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useCallback, useEffect, useMemo, useState, type ComponentProps } from "react";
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

interface HomeData {
  user: UserResponse;
  summary: AccountSummaryResponse;
  month: MonthlySummaryResponse;
  recent: TransactionResponse[];
  recurring: RecurringResponse[];
  topInsight: InsightResponse | null;
  budget: BudgetOverallProgressResponse | null;
}

export default function HomeScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
  const [data, setData] = useState<HomeData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refreshTick = useRefreshStore((s) => s.tick);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [user, summary, month, recent, recurring, insightsFeed, budget] =
        await Promise.all([
          getMe(),
          getAccountsSummary(),
          getMonthlySummary(),
          getRecentTransactions(5),
          listRecurring(),
          // Insights are a "nice to have" — if the endpoint hiccups don't
          // block the whole dashboard. Swallow individually.
          getInsightsFeed(1).catch(
            () =>
              ({ items: [], refreshing: false }) as {
                items: InsightResponse[];
                refreshing: boolean;
              },
          ),
          // Same soft-fail for the budget summary so a transient 500
          // doesn't crater the whole home screen.
          getOverallBudgetProgress().catch(() => null),
        ]);
      setData({
        user,
        summary,
        month,
        recent,
        recurring,
        topInsight: insightsFeed.items[0] ?? null,
        budget,
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't load");
    }
  }, []);

  // Refetch every time the screen comes into focus — covers both
  // navigation back from txn detail / voice / settings AND tab switches.
  // The tabs in expo-router stay mounted, so a plain useEffect wouldn't
  // re-run on tab focus. `refreshTick` is kept as a fallback trigger for
  // in-page mutations that don't change focus (none today, but cheap).
  useFocusEffect(
    useCallback(() => {
      load().finally(() => setLoading(false));
    }, [load]),
  );
  useEffect(() => {
    if (refreshTick > 0) load();
  }, [load, refreshTick]);

  return (
    <SafeAreaView style={styles.container} edges={["top"]}>
      <ScreenHeader showSettings />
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
        {loading ? (
          <ActivityIndicator
            color={colors.primary}
            style={{ marginTop: 80 }}
          />
        ) : error ? (
          <Text style={styles.error}>{error}</Text>
        ) : data ? (
          <>
            <BalanceHero summary={data.summary} />
            {data.topInsight ? <InsightTile insight={data.topInsight} /> : null}
            <IncomeExpenseBento month={data.month} currency={data.summary.currency} />
            {data.budget ? (
              <BudgetTile
                budget={data.budget}
                fallbackCurrency={data.summary.currency}
              />
            ) : null}
            <RecurringTile
              recurring={data.recurring}
              currency={data.summary.currency}
            />
            <RecentActivity
              transactions={data.recent}
              currency={data.summary.currency}
            />
          </>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
}

// -- Balance hero -----------------------------------------------------------

function BalanceHero({ summary }: { summary: AccountSummaryResponse }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [whole, fraction] = formatBalanceParts(
    summary.total_balance,
    summary.currency,
  );
  const change = summary.change_percentage;
  const showChange = typeof change === "number";
  const positive = showChange && change >= 0;
  return (
    <View style={styles.heroBlock}>
      <View style={styles.heroLabelRow}>
        <Text style={text.label}>Current balance</Text>
        {showChange ? (
          <View
            style={[
              styles.trendBadge,
              {
                backgroundColor: positive
                  ? colors.primary + "1F"
                  : colors.error + "1A",
              },
            ]}
          >
            <SymbolView
              name={{
                ios: positive ? "arrow.up.right" : "arrow.down.right",
                android: positive ? "trending_up" : "trending_down",
                web: positive ? "trending_up" : "trending_down",
              }}
              tintColor={positive ? colors.primary : colors.error}
              size={11}
            />
            <Text
              style={[
                styles.trendBadgeText,
                { color: positive ? colors.primary : colors.error },
              ]}
            >
              {positive ? "+" : ""}
              {change.toFixed(1)}%
            </Text>
          </View>
        ) : null}
      </View>
      <View style={styles.heroAmountRow}>
        <Text style={text.hero}>{whole}</Text>
        <Text style={styles.heroFraction}>.{fraction}</Text>
      </View>
      <Text style={styles.heroMeta}>
        Across {summary.total_accounts}{" "}
        {summary.total_accounts === 1 ? "account" : "accounts"}
        {showChange ? " · vs last month" : ""}
      </Text>
    </View>
  );
}

function InsightTile({ insight }: { insight: InsightResponse }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.insightCard}>
      <View style={styles.insightIconWrap}>
        <SymbolView
          name={{
            ios: "sparkles",
            android: "auto_awesome",
            web: "auto_awesome",
          }}
          tintColor={colors.primary}
          size={16}
        />
      </View>
      <View style={{ flex: 1 }}>
        <Text style={styles.insightLabel}>Insight</Text>
        <Text style={styles.insightTitle} numberOfLines={2}>
          {insight.title}
        </Text>
        <Text style={styles.insightDesc} numberOfLines={3}>
          {insight.description}
        </Text>
      </View>
    </View>
  );
}

// -- Income / Expense bento -------------------------------------------------

function IncomeExpenseBento({
  month,
  currency,
}: {
  month: MonthlySummaryResponse;
  currency: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.bentoRow}>
      <View style={styles.bentoCard}>
        <View
          style={[
            styles.bentoIconWrap,
            { backgroundColor: colors.primary + "1F" },
          ]}
        >
          <SymbolView
            name={{
              ios: "arrow.down",
              android: "arrow_downward",
              web: "arrow_downward",
            }}
            tintColor={colors.primary}
            size={14}
          />
        </View>
        <Text style={text.label}>Income</Text>
        <Text style={styles.bentoAmount}>
          {formatCurrency(month.income, currency, true)}
        </Text>
      </View>
      <View style={styles.bentoCard}>
        <View
          style={[
            styles.bentoIconWrap,
            { backgroundColor: colors.errorContainer + "33" },
          ]}
        >
          <SymbolView
            name={{
              ios: "arrow.up",
              android: "arrow_upward",
              web: "arrow_upward",
            }}
            tintColor={colors.error}
            size={14}
          />
        </View>
        <Text style={text.label}>Expenses</Text>
        <Text style={styles.bentoAmount}>
          {formatCurrency(month.expense, currency, true)}
        </Text>
      </View>
    </View>
  );
}

// -- Budget tile ------------------------------------------------------------

function BudgetTile({
  budget,
  fallbackCurrency,
}: {
  budget: BudgetOverallProgressResponse;
  fallbackCurrency: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
  const currency = budget.currency || fallbackCurrency;

  if (!budget.has_budget) {
    return (
      <Pressable
        onPress={() => router.push("/(tabs)/analytics" as never)}
        style={({ pressed }) => [
          styles.budgetTile,
          pressed && { opacity: 0.75 },
        ]}
      >
        <View style={styles.budgetIconWrap}>
          <SymbolView
            name={{
              ios: "chart.pie",
              android: "donut_large",
              web: "donut_large",
            }}
            tintColor={colors.primary}
            size={20}
          />
        </View>
        <View style={{ flex: 1 }}>
          <Text style={styles.budgetTitle}>No budget yet</Text>
          <Text style={styles.budgetMeta}>
            Set one to track monthly spend
          </Text>
        </View>
        <SymbolView
          name={{
            ios: "chevron.right",
            android: "chevron_right",
            web: "chevron_right",
          }}
          tintColor={colors.onSurfaceVariant}
          size={16}
        />
      </Pressable>
    );
  }

  const pct = Math.min(100, budget.utilization_pct);
  const over = budget.utilization_pct > 100;
  const barColor = over
    ? colors.error
    : budget.utilization_pct >= 80
      ? colors.error + "CC"
      : colors.primary;

  return (
    <Pressable
      onPress={() => router.push("/(tabs)/analytics" as never)}
      style={({ pressed }) => [
        styles.budgetTile,
        { flexDirection: "column", alignItems: "stretch", gap: spacing.sm },
        pressed && { opacity: 0.85 },
      ]}
    >
      <View style={styles.budgetHeaderRow}>
        <View style={styles.budgetIconWrap}>
          <SymbolView
            name={{
              ios: "chart.pie.fill",
              android: "donut_small",
              web: "donut_small",
            }}
            tintColor={colors.primary}
            size={18}
          />
        </View>
        <View style={{ flex: 1 }}>
          <Text style={styles.budgetTitle}>Monthly budget</Text>
          <Text
            style={[
              styles.budgetMeta,
              { color: over ? colors.error : colors.onSurfaceVariant },
            ]}
          >
            {formatCurrency(budget.spent, currency, true)} of{" "}
            {formatCurrency(budget.amount, currency, true)} · {" "}
            {budget.utilization_pct.toFixed(0)}%
          </Text>
        </View>
        <Text
          style={[
            styles.budgetRemaining,
            { color: over ? colors.error : colors.onSurface },
          ]}
        >
          {over ? "-" : ""}
          {formatCurrency(Math.abs(budget.remaining), currency, true)}
        </Text>
      </View>
      <View style={styles.budgetBarTrack}>
        <View
          style={[
            styles.budgetBarFill,
            { width: `${pct}%`, backgroundColor: barColor },
          ]}
        />
      </View>
    </Pressable>
  );
}

// -- Recurring tile (per the user's call) -----------------------------------

function RecurringTile({
  recurring,
  currency,
}: {
  recurring: RecurringResponse[];
  currency: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const active = recurring.filter((r) => r.is_active);
  if (active.length === 0) return null;

  // Aggregate "per month" so a quarterly rule shows as amount/3, yearly as
  // amount/12. Matches the analytics_service normalization on web.
  const perMonth = active.reduce((sum, r) => {
    const amt = Number(r.amount) || 0;
    const i = Math.max(1, r.interval);
    let monthly = amt;
    if (r.frequency === "monthly") monthly = amt / i;
    else if (r.frequency === "yearly") monthly = amt / (12 * i);
    else if (r.frequency === "weekly") monthly = (amt * 52) / (12 * i);
    else if (r.frequency === "daily") monthly = (amt * 30) / i;
    return sum + monthly;
  }, 0);

  const router = useRouter();
  return (
    <Pressable
      onPress={() => router.push("/(tabs)/recurring" as never)}
      style={({ pressed }) => [
        styles.recurringTile,
        pressed && { opacity: 0.75 },
      ]}
    >
      <View style={styles.recurringIcon}>
        <SymbolView
          name={{
            ios: "arrow.triangle.2.circlepath",
            android: "loop",
            web: "loop",
          }}
          tintColor={colors.primary}
          size={20}
        />
      </View>
      <View style={{ flex: 1 }}>
        <Text style={styles.recurringTitle}>
          {active.length}{" "}
          {active.length === 1 ? "subscription" : "subscriptions"}
        </Text>
        <Text style={styles.recurringMeta}>
          ~{formatCurrency(perMonth, currency)} / month
        </Text>
      </View>
      <SymbolView
        name={{
          ios: "chevron.right",
          android: "chevron_right",
          web: "chevron_right",
        }}
        tintColor={colors.onSurfaceVariant}
        size={16}
      />
    </Pressable>
  );
}

// -- Recent activity --------------------------------------------------------

function RecentActivity({
  transactions,
  currency,
}: {
  transactions: TransactionResponse[];
  currency: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={{ marginTop: spacing.xxl }}>
      <View style={styles.sectionHeader}>
        <Text style={text.sectionTitle}>Recent activity</Text>
      </View>
      {transactions.length === 0 ? (
        <Text style={[text.meta, { textAlign: "center", marginTop: 20 }]}>
          No transactions yet. Try the voice mic.
        </Text>
      ) : (
        <View style={{ gap: spacing.md }}>
          {transactions.map((tx) => (
            <TransactionRow key={tx.id} tx={tx} currency={currency} />
          ))}
        </View>
      )}
    </View>
  );
}

function TransactionRow({
  tx,
  currency,
}: {
  tx: TransactionResponse;
  currency: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
  const isExpense = tx.transaction_type === "expense";
  const sign = isExpense ? "-" : "+";
  return (
    <Pressable
      onPress={() => router.push(`/transaction/${tx.id}` as never)}
      style={({ pressed }) => [styles.txRow, pressed && { opacity: 0.7 }]}
    >
      <View style={styles.txIconWrap}>
        <SymbolView
          name={pickSymbol(tx.category?.name, tx.transaction_type)}
          tintColor={isExpense ? colors.onSurfaceVariant : colors.primary}
          size={20}
        />
      </View>
      <View style={{ flex: 1 }}>
        <Text style={styles.txMerchant} numberOfLines={1}>
          {tx.merchant_name}
        </Text>
        <Text style={styles.txMeta}>
          {tx.category?.name ?? tx.transaction_type} · {relativeTime(tx.occurred_at)}
        </Text>
      </View>
      <Text
        style={[
          styles.txAmount,
          { color: isExpense ? colors.onSurface : colors.primary },
        ]}
      >
        {sign}
        {formatCurrency(Number(tx.amount), currency, true)}
      </Text>
    </Pressable>
  );
}

// -- helpers ----------------------------------------------------------------

function formatBalanceParts(amount: number, currency: string): [string, string] {
  try {
    const formatter = new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    const parts = formatter.formatToParts(amount);
    const fraction = parts.find((p) => p.type === "fraction")?.value ?? "00";
    const whole = parts
      .filter((p) => p.type !== "fraction" && p.type !== "decimal")
      .map((p) => p.value)
      .join("");
    return [whole, fraction];
  } catch {
    return [`${currency} ${amount.toFixed(0)}`, "00"];
  }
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

function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  const now = Date.now();
  const diffH = Math.round((now - then) / 3_600_000);
  if (diffH < 1) return "Just now";
  if (diffH < 24) return `${diffH} ${diffH === 1 ? "hour" : "hours"} ago`;
  const diffD = Math.round(diffH / 24);
  if (diffD === 1) return "Yesterday";
  if (diffD < 7) return `${diffD} days ago`;
  return new Date(iso).toLocaleDateString();
}

// SFSymbols7_0 is a string-literal union of 5000+ SF Symbol names; passing
// arbitrary strings causes a type error. Cast through SymbolViewProps to
// dodge the wide-union narrowing — names below are valid SF Symbols and
// the iOS runtime will silently fall through to the Material name on
// Android / web anyway.
function pickSymbol(
  categoryName: string | null | undefined,
  type: string,
): ComponentProps<typeof SymbolView>["name"] {
  const make = (ios: string, androidWeb: string) =>
    ({ ios, android: androidWeb, web: androidWeb }) as ComponentProps<
      typeof SymbolView
    >["name"];

  if (type === "income") return make("arrow.down.circle", "payments");
  const k = (categoryName ?? "").toLowerCase();
  if (k.includes("food") || k.includes("dining"))
    return make("fork.knife", "restaurant");
  if (k.includes("groc")) return make("cart", "shopping_cart");
  if (k.includes("travel") || k.includes("transport"))
    return make("car", "directions_car");
  if (k.includes("entert") || k.includes("subsc"))
    return make("play.tv", "subscriptions");
  if (k.includes("home") || k.includes("rent") || k.includes("hous"))
    return make("house", "home");
  if (k.includes("coffee")) return make("cup.and.saucer", "coffee");
  return make("creditcard", "receipt_long");
}

// -- styles -----------------------------------------------------------------

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.background },
  scroll: { padding: spacing.xl, paddingBottom: 120 },

  heroBlock: { gap: spacing.sm, marginBottom: spacing.xxl },
  heroLabelRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  trendBadge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: radius.pill,
  },
  trendBadgeText: {
    fontSize: 11,
    fontWeight: "800",
    letterSpacing: 0.2,
  },
  insightCard: {
    flexDirection: "row",
    gap: spacing.md,
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radius.lg,
    padding: spacing.md,
    marginBottom: spacing.xl,
    borderLeftWidth: 3,
    borderLeftColor: colors.primary,
  },
  insightIconWrap: {
    width: 32,
    height: 32,
    borderRadius: radius.sm,
    backgroundColor: colors.primary + "1F",
    alignItems: "center",
    justifyContent: "center",
  },
  insightLabel: {
    fontSize: 9,
    fontWeight: "800",
    letterSpacing: 1.4,
    color: colors.primary,
    textTransform: "uppercase",
    marginBottom: 4,
  },
  insightTitle: {
    fontSize: 14,
    fontWeight: "700",
    color: colors.onSurface,
    marginBottom: 2,
  },
  insightDesc: {
    fontSize: 12,
    color: colors.onSurfaceVariant,
    lineHeight: 16,
  },
  heroAmountRow: { flexDirection: "row", alignItems: "baseline" },
  heroFraction: {
    fontSize: 24,
    fontWeight: "600" as const,
    color: colors.onSurfaceVariant,
    marginLeft: 2,
  },
  heroMeta: { ...text.meta },

  bentoRow: { flexDirection: "row", gap: spacing.md },
  bentoCard: {
    flex: 1,
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.lg,
    padding: spacing.lg,
    gap: spacing.sm,
  },
  bentoIconWrap: {
    width: 28,
    height: 28,
    borderRadius: radius.pill,
    alignItems: "center",
    justifyContent: "center",
  },
  bentoAmount: {
    fontSize: 20,
    fontWeight: "700" as const,
    color: colors.onSurface,
    letterSpacing: -0.3,
  },

  budgetTile: {
    marginTop: spacing.lg,
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.lg,
    padding: spacing.lg,
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
  },
  budgetHeaderRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
  },
  budgetIconWrap: {
    width: 40,
    height: 40,
    borderRadius: radius.md,
    backgroundColor: colors.primary + "1F",
    alignItems: "center",
    justifyContent: "center",
  },
  budgetTitle: {
    fontSize: 14,
    fontWeight: "600" as const,
    color: colors.onSurface,
  },
  budgetMeta: { ...text.meta, marginTop: 2 },
  budgetRemaining: {
    fontSize: 14,
    fontWeight: "800",
    color: colors.onSurface,
  },
  budgetBarTrack: {
    height: 8,
    borderRadius: radius.pill,
    backgroundColor: colors.surfaceContainerHigh,
    overflow: "hidden",
  },
  budgetBarFill: { height: "100%", borderRadius: radius.pill },

  recurringTile: {
    marginTop: spacing.lg,
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.lg,
    padding: spacing.lg,
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
  },
  recurringIcon: {
    width: 40,
    height: 40,
    borderRadius: radius.md,
    backgroundColor: colors.primary + "1F",
    alignItems: "center",
    justifyContent: "center",
  },
  recurringTitle: {
    fontSize: 14,
    fontWeight: "600" as const,
    color: colors.onSurface,
  },
  recurringMeta: { ...text.meta, marginTop: 2 },

  sectionHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "flex-end",
    marginBottom: spacing.lg,
  },

  txRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  txIconWrap: {
    width: 44,
    height: 44,
    borderRadius: radius.md,
    backgroundColor: colors.surfaceContainerHigh,
    alignItems: "center",
    justifyContent: "center",
  },
  txMerchant: {
    ...text.bodySemibold,
  },
  txMeta: {
    ...text.label,
    fontSize: 10,
    letterSpacing: 1.2,
    marginTop: 2,
  },
  txAmount: {
    fontSize: 15,
    fontWeight: "700" as const,
  },

  error: { color: colors.error, marginTop: 60, textAlign: "center" },
});
