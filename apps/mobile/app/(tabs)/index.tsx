import {
  ApiError,
  getAccountsSummary,
  getInsightsFeed,
  getMe,
  getMonthlySummary,
  getOverallBudgetProgress,
  getRecentTransactions,
  getStreak,
  listLoans,
  listRecurring,
  payLoan,
  type AccountSummaryResponse,
  type BudgetOverallProgressResponse,
  type InsightResponse,
  type MonthlySummaryResponse,
  type RecurringResponse,
  type StreakResponse,
  type LoanResponse,
  type TransactionResponse,
  type UserResponse,
} from "@fivo/api";
import { useRefreshStore } from "@fivo/store";
import { useFocusEffect, useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useCallback, useEffect, useMemo, useRef, useState, type ComponentProps } from "react";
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
import {
  Button,
  Chip,
  Meta,
  Panel,
  PanelHeader,
  Row,
  StatStrip,
} from "@/components/ui";
import { dueLabel, formatLoanAmount } from "@/lib/loans";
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
  streak: StreakResponse | null;
  dues: LoanResponse[];
}

// When to ask again for insights the server is still writing.
const INSIGHT_ASK_AGAIN_AFTER_MS = [4000, 4000, 8000, 16000];

export default function HomeScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [data, setData] = useState<HomeData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refreshTick = useRefreshStore((s) => s.tick);

  // The pending re-ask for insights the server is still writing.
  const insightTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelInsightTimer = useCallback(() => {
    if (insightTimer.current) clearTimeout(insightTimer.current);
    insightTimer.current = null;
  }, []);
  useEffect(() => cancelInsightTimer, [cancelInsightTimer]);

  const askForInsightAgain = useCallback((asked: number) => {
    const wait = INSIGHT_ASK_AGAIN_AFTER_MS[asked];
    if (wait === undefined) return;
    insightTimer.current = setTimeout(() => {
      getInsightsFeed(1)
        .then((feed) => {
          const fresh = feed.items[0];
          if (fresh) setData((d) => (d ? { ...d, topInsight: fresh } : d));
          if (feed.refreshing) askForInsightAgain(asked + 1);
        })
        .catch(() => {});
    }, wait);
  }, []);

  const load = useCallback(async () => {
    setError(null);
    cancelInsightTimer(); // a fresh load asks for itself
    try {
      const [user, summary, month, recent, recurring, insightsFeed, budget, streak, loans] =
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
          // Hidden when the user turned the streak off (Settings).
          getStreak().catch(() => null),
          listLoans().catch(() => [] as LoanResponse[]),
        ]);
      setData({
        user,
        summary,
        month,
        recent,
        recurring,
        topInsight: insightsFeed.items[0] ?? null,
        budget,
        streak: (user.streaks_enabled ?? true) ? streak : null,
        dues: loans.filter((l) => l.is_active && l.status !== "upcoming"),
      });
      // The server answers at once and writes new insights in the
      // background. Pick them up without waiting for the next visit.
      if (insightsFeed.refreshing) askForInsightAgain(0);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't load");
    }
  }, [askForInsightAgain, cancelInsightTimer]);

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
            <Greeting user={data.user} summary={data.summary} />
            <SummaryStrip
              summary={data.summary}
              month={data.month}
            />
            <RecentActivity
              transactions={data.recent}
              currency={data.summary.currency}
            />
            {data.dues.length > 0 ? (
              <DuesPanel dues={data.dues} currency={data.summary.currency} onPaid={load} />
            ) : null}
            {data.streak ? <StreakPanel streak={data.streak} /> : null}
            {data.topInsight ? <InsightPanel insight={data.topInsight} /> : null}
            {data.budget ? (
              <BudgetPanel
                budget={data.budget}
                fallbackCurrency={data.summary.currency}
              />
            ) : null}
            <RecurringPanel
              recurring={data.recurring}
              currency={data.summary.currency}
            />
          </>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
}

// -- Greeting ---------------------------------------------------------------

function Greeting({
  user,
  summary,
}: {
  user: UserResponse;
  summary: AccountSummaryResponse;
}) {
  const { text } = useTheme();
  const h = new Date().getHours();
  const greeting =
    h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  const change = summary.change_percentage;
  const showChange = typeof change === "number";
  return (
    <View>
      <Text style={text.pageTitle} numberOfLines={1}>
        {greeting}
        {user.first_name ? `, ${user.first_name}` : ""}
      </Text>
      <Meta style={{ marginTop: 2 }} numberOfLines={1}>
        Across {summary.total_accounts}{" "}
        {summary.total_accounts === 1 ? "account" : "accounts"}
        {showChange
          ? ` · ${change >= 0 ? "+" : ""}${change.toFixed(1)}% vs last month`
          : ""}
      </Meta>
    </View>
  );
}

// -- Summary strip ----------------------------------------------------------

// Three equal cells on a phone are narrow (~80pt of text), so the labels
// stay one word and "this month" moves to the meta line.
function SummaryStrip({
  summary,
  month,
}: {
  summary: AccountSummaryResponse;
  month: MonthlySummaryResponse;
}) {
  const currency = summary.currency;
  return (
    <StatStrip
      items={[
        {
          label: "Balance",
          value: formatCurrency(summary.total_balance, currency),
          meta: "Current",
        },
        {
          label: "Income",
          value: formatCurrency(month.income, currency, true),
          meta: "This month",
          tone: "primary",
        },
        {
          label: "Spent",
          value: formatCurrency(month.expense, currency, true),
          meta: "This month",
        },
      ]}
    />
  );
}

// -- Insight ----------------------------------------------------------------

function DuesPanel({
  dues,
  currency,
  onPaid,
}: {
  dues: LoanResponse[];
  currency: string;
  onPaid: () => void;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
  return (
    <Panel testID="next-dues">
      <PanelHeader
        title="Dues"
        right={<Button title="All" size="sm" onPress={() => router.push("/loans" as never)} />}
      />
      {dues.slice(0, 3).map((loan, i) => (
        <Row key={loan.id} first={i === 0}>
          <View style={styles.rowBody}>
            <Text style={styles.rowTitle} numberOfLines={1}>
              {loan.name}
            </Text>
            <Meta style={loan.status === "overdue" ? { color: colors.error } : undefined}>
              {`${dueLabel(loan)} · ${formatLoanAmount(loan.amount_due, currency)}`}
            </Meta>
          </View>
          <Button
            title="Paid"
            size="sm"
            onPress={async () => {
              await payLoan(loan.id).catch(() => {});
              onPaid();
            }}
            testID="next-dues-pay"
          />
        </Row>
      ))}
    </Panel>
  );
}

const STREAK_LABEL: Record<StreakResponse["days"][number]["status"], string> = {
  done: "logged",
  missed: "missed",
  off: "not a call day",
  today: "today, not logged yet",
  before: "before you joined",
};

function StreakPanel({ streak }: { streak: StreakResponse }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const { current, best, today_done } = streak;
  return (
    <Panel testID="streak">
      <PanelHeader title="Streak" right={<Chip>{`Best ${best}`}</Chip>} />
      <View style={styles.streakBody}>
        <Text style={styles.rowTitle} testID="streak-current">
          <Text style={styles.streakNumber}>{current}</Text>
          {` day${current === 1 ? "" : "s"} in a row`}
        </Text>
        <View style={styles.streakDays}>
          {streak.days.map((d) => (
            <View
              key={d.date}
              accessibilityLabel={`${d.date}: ${STREAK_LABEL[d.status]}`}
              style={[
                styles.streakDay,
                d.status === "done" && { backgroundColor: colors.primary, borderColor: colors.primary },
                d.status === "today" && { borderColor: colors.primary },
                d.status === "off" && { borderStyle: "dashed", opacity: 0.5 },
                d.status === "before" && {
                  borderColor: "transparent",
                  backgroundColor: colors.surfaceContainerHigh,
                  opacity: 0.4,
                },
              ]}
            />
          ))}
        </View>
        <Meta>
          {today_done
            ? "Today's logged. See you tomorrow."
            : current > 0
              ? "Log something today, or take today's call, to keep it going."
              : "Log something today to start one."}
        </Meta>
      </View>
    </Panel>
  );
}

function InsightPanel({ insight }: { insight: InsightResponse }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <Panel>
      <PanelHeader title="Insight" />
      <Row first style={styles.alignTop}>
        <SymbolView
          name={{
            ios: "sparkles",
            android: "auto_awesome",
            web: "auto_awesome",
          }}
          tintColor={colors.primary}
          size={18}
        />
        <View style={styles.rowBody}>
          <Text style={styles.rowTitle} numberOfLines={2}>
            {insight.title}
          </Text>
          <Meta style={styles.rowMeta} numberOfLines={3}>
            {insight.description}
          </Meta>
        </View>
      </Row>
    </Panel>
  );
}

// -- Budget -----------------------------------------------------------------

function BudgetPanel({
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
  const openAnalytics = () => router.push("/(tabs)/analytics" as never);

  if (!budget.has_budget) {
    return (
      <Panel>
        <PanelHeader title="Monthly budget" />
        <Row first onPress={openAnalytics}>
          <SymbolView
            name={{
              ios: "chart.pie",
              android: "donut_large",
              web: "donut_large",
            }}
            tintColor={colors.onSurfaceVariant}
            size={18}
          />
          <View style={styles.rowBody}>
            <Text style={styles.rowTitle}>No budget yet</Text>
            <Meta style={styles.rowMeta}>Set one to track monthly spend</Meta>
          </View>
          <Chevron />
        </Row>
      </Panel>
    );
  }

  const pct = Math.min(100, Math.max(0, budget.utilization_pct));
  const over = budget.utilization_pct > 100;
  const barColor = over
    ? colors.error
    : budget.utilization_pct >= 80
      ? colors.tertiary
      : colors.primary;

  return (
    <Panel>
      <PanelHeader
        title="Monthly budget"
        right={
          <Chip tone={over ? "error" : "default"}>
            {budget.utilization_pct.toFixed(0)}% used
          </Chip>
        }
      />
      <Row first onPress={openAnalytics} style={styles.budgetBody}>
        <View style={styles.budgetAmountRow}>
          <Text style={styles.budgetAmount} numberOfLines={1}>
            {formatCurrency(budget.spent, currency, true)}
          </Text>
          <Meta style={styles.tabular} numberOfLines={1}>
            of {formatCurrency(budget.amount, currency, true)}
          </Meta>
        </View>
        <View style={styles.budgetBarTrack}>
          <View
            style={[
              styles.budgetBarFill,
              { width: `${pct}%`, backgroundColor: barColor },
            ]}
          />
        </View>
        <Meta
          style={[styles.tabular, over && { color: colors.error }]}
          numberOfLines={1}
        >
          {over
            ? `Over by ${formatCurrency(Math.abs(budget.remaining), currency, true)}`
            : `${formatCurrency(budget.remaining, currency, true)} remaining this month`}
        </Meta>
      </Row>
    </Panel>
  );
}

// -- Recurring (per the user's call) ----------------------------------------

function RecurringPanel({
  recurring,
  currency,
}: {
  recurring: RecurringResponse[];
  currency: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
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

  return (
    <Panel>
      <Row first onPress={() => router.push("/(tabs)/recurring" as never)}>
        <SymbolView
          name={{
            ios: "arrow.triangle.2.circlepath",
            android: "loop",
            web: "loop",
          }}
          tintColor={colors.onSurfaceVariant}
          size={18}
        />
        <View style={styles.rowBody}>
          <Text style={styles.rowTitle} numberOfLines={1}>
            {active.length}{" "}
            {active.length === 1 ? "subscription" : "subscriptions"}
          </Text>
          <Meta style={[styles.rowMeta, styles.tabular]} numberOfLines={1}>
            ~{formatCurrency(perMonth, currency)} / month
          </Meta>
        </View>
        <Chevron />
      </Row>
    </Panel>
  );
}

function Chevron() {
  const { colors } = useTheme();
  return (
    <SymbolView
      name={{
        ios: "chevron.right",
        android: "chevron_right",
        web: "chevron_right",
      }}
      tintColor={colors.onSurfaceVariant}
      size={14}
    />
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
  const router = useRouter();
  return (
    <Panel>
      <PanelHeader
        title="Recent activity"
        right={
          <Button
            title="View all"
            variant="ghost"
            size="sm"
            onPress={() => router.push("/(tabs)/transactions" as never)}
          />
        }
      />
      {transactions.length === 0 ? (
        <Meta style={styles.empty}>
          No transactions yet. Try the voice mic.
        </Meta>
      ) : (
        transactions.map((tx, i) => (
          <TransactionRow
            key={tx.id}
            tx={tx}
            currency={currency}
            first={i === 0}
          />
        ))
      )}
    </Panel>
  );
}

function TransactionRow({
  tx,
  currency,
  first,
}: {
  tx: TransactionResponse;
  currency: string;
  first: boolean;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
  const isExpense = tx.transaction_type === "expense";
  const sign = isExpense ? "-" : "+";
  return (
    <Row first={first} onPress={() => router.push(`/transaction/${tx.id}` as never)}>
      <SymbolView
        name={pickSymbol(tx.category?.name, tx.transaction_type)}
        tintColor={colors.onSurfaceVariant}
        size={18}
      />
      <View style={styles.rowBody}>
        <Text style={styles.rowTitle} numberOfLines={1}>
          {tx.merchant_name}
        </Text>
        <Meta style={styles.rowMeta} numberOfLines={1}>
          {tx.category?.name ?? "Uncategorized"} · {relativeTime(tx.occurred_at)}
        </Meta>
      </View>
      <Text
        style={[
          styles.amount,
          { color: isExpense ? colors.onSurface : colors.primary },
        ]}
        numberOfLines={1}
      >
        {sign}
        {formatCurrency(Number(tx.amount), currency, true)}
      </Text>
    </Row>
  );
}

// -- helpers ----------------------------------------------------------------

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
    scroll: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.lg,
      paddingBottom: spacing.xxl,
      gap: spacing.lg,
    },

    // Shared row content: title 15/500 over a Meta line.
    rowBody: { flex: 1, minWidth: 0 },
    rowTitle: { ...text.body, fontWeight: "500" },
    streakBody: { gap: spacing.sm, paddingHorizontal: spacing.lg, paddingBottom: spacing.lg },
    streakNumber: { fontSize: 22, fontWeight: "600", color: colors.onSurface },
    streakDays: { flexDirection: "row", gap: 4 },
    streakDay: {
      flex: 1,
      height: 12,
      borderRadius: 3,
      borderWidth: 1,
      borderColor: colors.outlineVariant,
    },
    rowMeta: { marginTop: 2 },
    alignTop: { alignItems: "flex-start" },
    amount: {
      fontSize: 15,
      fontWeight: "500",
      fontVariant: ["tabular-nums"],
    },
    tabular: { fontVariant: ["tabular-nums"] },
    empty: {
      textAlign: "center",
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.xl,
    },

    budgetBody: {
      flexDirection: "column",
      alignItems: "stretch",
      gap: spacing.sm,
    },
    budgetAmountRow: {
      flexDirection: "row",
      alignItems: "baseline",
      gap: spacing.sm,
    },
    budgetAmount: {
      fontSize: 20,
      fontWeight: "600",
      letterSpacing: -0.3,
      color: colors.onSurface,
      fontVariant: ["tabular-nums"],
      flexShrink: 1,
    },
    budgetBarTrack: {
      height: 6,
      borderRadius: radius.pill,
      backgroundColor: colors.surfaceContainerHigh,
      overflow: "hidden",
    },
    budgetBarFill: { height: "100%", borderRadius: radius.pill },

    error: { color: colors.error, marginTop: 60, textAlign: "center" },
  });
