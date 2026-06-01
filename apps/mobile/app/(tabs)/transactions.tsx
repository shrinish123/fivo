import {
  ApiError,
  getAccountsSummary,
  listTransactions,
  type ListTransactionsParams,
  type PaymentMethod,
  type TransactionGroup,
  type TransactionResponse,
  type TransactionStatus,
} from "@fivo/api";
import { useRefreshStore } from "@fivo/store";
import { useFocusEffect, useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ComponentProps,
} from "react";
import {
  ActivityIndicator,
  Modal,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import ScreenHeader from "@/components/ScreenHeader";
import {
  downloadAndShare,
  transactionsCsvFilename,
} from "@/lib/exports";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

type TypeFilter = "all" | "expense" | "income";

const FILTERS: { id: TypeFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "expense", label: "Expenses" },
  { id: "income", label: "Income" },
];

interface AdvancedFilters {
  date_from?: string;
  date_to?: string;
  amount_min?: string; // string in form, parsed at apply
  amount_max?: string;
  payment_method?: PaymentMethod;
  status?: TransactionStatus;
}

const EMPTY_ADVANCED: AdvancedFilters = {};

export default function TransactionsScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [groups, setGroups] = useState<TransactionGroup[]>([]);
  const [currency, setCurrency] = useState("USD");
  const [filter, setFilter] = useState<TypeFilter>("all");
  const [search, setSearch] = useState("");
  const [advanced, setAdvanced] = useState<AdvancedFilters>(EMPTY_ADVANCED);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refreshTick = useRefreshStore((s) => s.tick);

  const debounced = useDebounce(search, 250);

  const load = useCallback(async () => {
    setError(null);
    try {
      const params: ListTransactionsParams = {
        per_page: 100,
        group_by: "date",
        q: debounced.trim() || undefined,
        transaction_type: filter === "all" ? undefined : filter,
        date_from: advanced.date_from || undefined,
        date_to: advanced.date_to || undefined,
        payment_method: advanced.payment_method,
        status: advanced.status,
      };
      // Parse amount inputs late so empty strings stay omitted.
      const aMin = advanced.amount_min
        ? Number(advanced.amount_min)
        : undefined;
      const aMax = advanced.amount_max
        ? Number(advanced.amount_max)
        : undefined;
      if (aMin !== undefined && Number.isFinite(aMin)) params.amount_min = aMin;
      if (aMax !== undefined && Number.isFinite(aMax)) params.amount_max = aMax;

      const [list, summary] = await Promise.all([
        listTransactions(params),
        getAccountsSummary(),
      ]);
      setGroups(list.groups);
      setCurrency(summary.currency);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't load");
    }
  }, [debounced, filter, advanced]);

  const activeAdvCount = countActive(advanced);
  const [exporting, setExporting] = useState(false);

  async function onExportCsv() {
    if (exporting) return;
    setExporting(true);
    setError(null);
    try {
      // Honor whatever date range the user already filtered to — that
      // way the CSV matches what they're looking at on screen rather
      // than dumping all-time data.
      await downloadAndShare({
        path: "/exports/transactions.csv",
        filename: transactionsCsvFilename(),
        mimeType: "text/csv",
        query: {
          date_from: advanced.date_from,
          date_to: advanced.date_to,
        },
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't export");
    } finally {
      setExporting(false);
    }
  }

  // Refetch every time the screen comes into focus. Tabs in expo-router
  // stay mounted, so without this a plain useEffect wouldn't re-run when
  // the user navigates back from txn detail or settings. `refreshTick`
  // is kept as a fallback trigger for any in-page mutations.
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
      <ScreenHeader />
      <ScrollView
        contentContainerStyle={styles.scroll}
        keyboardShouldPersistTaps="handled"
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
          <Text style={text.pageTitle}>Activity</Text>
          <Text style={[text.meta, { marginTop: 4 }]}>
            Every move across your money.
          </Text>
        </View>

        <View style={styles.searchRow}>
          <View style={styles.searchWrap}>
            <SymbolView
              name={{
                ios: "magnifyingglass",
                android: "search",
                web: "search",
              }}
              tintColor={colors.outline}
              size={18}
            />
            <TextInput
              value={search}
              onChangeText={setSearch}
              placeholder="Search transactions"
              placeholderTextColor={colors.outline}
              style={styles.searchInput}
            />
          </View>
          <Pressable
            onPress={() => setFiltersOpen(true)}
            style={({ pressed }) => [
              styles.filterBtn,
              activeAdvCount > 0 && styles.filterBtnActive,
              pressed && { opacity: 0.7 },
            ]}
            accessibilityLabel="Advanced filters"
          >
            <SymbolView
              name={{
                ios: "slider.horizontal.3",
                android: "tune",
                web: "tune",
              }}
              tintColor={
                activeAdvCount > 0 ? colors.onPrimary : colors.onSurfaceVariant
              }
              size={18}
            />
            {activeAdvCount > 0 ? (
              <Text style={styles.filterBtnCount}>{activeAdvCount}</Text>
            ) : null}
          </Pressable>
          <Pressable
            onPress={onExportCsv}
            disabled={exporting}
            style={({ pressed }) => [
              styles.filterBtn,
              exporting && { opacity: 0.5 },
              pressed && { opacity: 0.7 },
            ]}
            accessibilityLabel="Export transactions as CSV"
          >
            {exporting ? (
              <ActivityIndicator color={colors.onSurfaceVariant} size="small" />
            ) : (
              <SymbolView
                name={{
                  ios: "square.and.arrow.down",
                  android: "file_download",
                  web: "file_download",
                }}
                tintColor={colors.onSurfaceVariant}
                size={18}
              />
            )}
          </Pressable>
        </View>

        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.chipsRow}
        >
          {FILTERS.map((f) => {
            const active = f.id === filter;
            return (
              <Pressable
                key={f.id}
                onPress={() => setFilter(f.id)}
                style={[
                  styles.chip,
                  active ? styles.chipActive : styles.chipInactive,
                ]}
              >
                <Text
                  style={[
                    styles.chipText,
                    active ? styles.chipTextActive : styles.chipTextInactive,
                  ]}
                >
                  {f.label}
                </Text>
              </Pressable>
            );
          })}
        </ScrollView>

        {loading ? (
          <ActivityIndicator
            color={colors.primary}
            style={{ marginTop: 80 }}
          />
        ) : error ? (
          <Text style={styles.errorText}>{error}</Text>
        ) : groups.length === 0 ? (
          <Text style={styles.emptyText}>
            Nothing yet. Try the voice mic.
          </Text>
        ) : (
          <View style={{ gap: spacing.xxl, marginTop: spacing.lg }}>
            {groups.map((g) => (
              <DateGroup key={g.date} group={g} currency={currency} />
            ))}
          </View>
        )}
      </ScrollView>

      <FiltersSheet
        visible={filtersOpen}
        initial={advanced}
        onApply={(next) => {
          setAdvanced(next);
          setFiltersOpen(false);
        }}
        onClear={() => {
          setAdvanced(EMPTY_ADVANCED);
          setFiltersOpen(false);
        }}
        onClose={() => setFiltersOpen(false)}
      />
    </SafeAreaView>
  );
}

function FiltersSheet({
  visible,
  initial,
  onApply,
  onClear,
  onClose,
}: {
  visible: boolean;
  initial: AdvancedFilters;
  onApply: (next: AdvancedFilters) => void;
  onClear: () => void;
  onClose: () => void;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  // Local working copy so abandoned edits don't pollute parent state.
  const [draft, setDraft] = useState<AdvancedFilters>(initial);

  useEffect(() => {
    if (visible) setDraft(initial);
  }, [visible, initial]);

  const methods: { id: PaymentMethod; label: string }[] = [
    { id: "card", label: "Card" },
    { id: "upi", label: "UPI" },
    { id: "bank_transfer", label: "Bank" },
    { id: "cash", label: "Cash" },
    { id: "wallet", label: "Wallet" },
  ];
  const statuses: { id: TransactionStatus; label: string }[] = [
    { id: "completed", label: "Completed" },
    { id: "pending", label: "Pending" },
    { id: "failed", label: "Failed" },
    { id: "cancelled", label: "Cancelled" },
  ];

  return (
    <Modal
      visible={visible}
      transparent
      animationType="slide"
      onRequestClose={onClose}
    >
      <Pressable style={styles.sheetBackdrop} onPress={onClose}>
        <Pressable style={styles.sheet}>
          <View style={styles.sheetHandle} />
          <ScrollView contentContainerStyle={styles.sheetScroll}>
            <Text style={styles.sheetTitle}>Filters</Text>

            <Text style={[text.label, styles.filterLabel]}>Date range</Text>
            <View style={styles.row2}>
              <TextInput
                value={draft.date_from ?? ""}
                onChangeText={(v) => setDraft((d) => ({ ...d, date_from: v }))}
                placeholder="From (YYYY-MM-DD)"
                placeholderTextColor={colors.outline}
                style={[styles.input, { flex: 1 }]}
                autoCapitalize="none"
              />
              <TextInput
                value={draft.date_to ?? ""}
                onChangeText={(v) => setDraft((d) => ({ ...d, date_to: v }))}
                placeholder="To (YYYY-MM-DD)"
                placeholderTextColor={colors.outline}
                style={[styles.input, { flex: 1 }]}
                autoCapitalize="none"
              />
            </View>

            <Text style={[text.label, styles.filterLabel]}>Amount range</Text>
            <View style={styles.row2}>
              <TextInput
                value={draft.amount_min ?? ""}
                onChangeText={(v) => setDraft((d) => ({ ...d, amount_min: v }))}
                placeholder="Min"
                placeholderTextColor={colors.outline}
                style={[styles.input, { flex: 1 }]}
                keyboardType="decimal-pad"
              />
              <TextInput
                value={draft.amount_max ?? ""}
                onChangeText={(v) => setDraft((d) => ({ ...d, amount_max: v }))}
                placeholder="Max"
                placeholderTextColor={colors.outline}
                style={[styles.input, { flex: 1 }]}
                keyboardType="decimal-pad"
              />
            </View>

            <Text style={[text.label, styles.filterLabel]}>Payment method</Text>
            <ChipPicker
              options={methods}
              value={draft.payment_method}
              onChange={(v) =>
                setDraft((d) => ({ ...d, payment_method: v ?? undefined }))
              }
            />

            <Text style={[text.label, styles.filterLabel]}>Status</Text>
            <ChipPicker
              options={statuses}
              value={draft.status}
              onChange={(v) =>
                setDraft((d) => ({ ...d, status: v ?? undefined }))
              }
            />

            <View style={styles.sheetActions}>
              <Pressable
                onPress={onClear}
                style={({ pressed }) => [
                  styles.btnGhost,
                  pressed && { opacity: 0.6 },
                ]}
              >
                <Text style={styles.btnGhostText}>Clear all</Text>
              </Pressable>
              <Pressable
                onPress={() => onApply(draft)}
                style={({ pressed }) => [
                  styles.btnPrimary,
                  pressed && { opacity: 0.8 },
                ]}
              >
                <Text style={styles.btnPrimaryText}>Apply</Text>
              </Pressable>
            </View>
          </ScrollView>
        </Pressable>
      </Pressable>
    </Modal>
  );
}

function ChipPicker<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { id: T; label: string }[];
  value: T | undefined;
  onChange: (next: T | null) => void;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.chipPickerRow}>
      {options.map((o) => {
        const active = value === o.id;
        return (
          <Pressable
            key={o.id}
            onPress={() => onChange(active ? null : o.id)}
            style={[
              styles.chipSmall,
              active ? styles.chipActive : styles.chipInactive,
            ]}
          >
            <Text
              style={[
                styles.chipText,
                active ? styles.chipTextActive : styles.chipTextInactive,
              ]}
            >
              {o.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

function countActive(a: AdvancedFilters): number {
  let n = 0;
  if (a.date_from) n++;
  if (a.date_to) n++;
  if (a.amount_min) n++;
  if (a.amount_max) n++;
  if (a.payment_method) n++;
  if (a.status) n++;
  return n;
}

function DateGroup({
  group,
  currency,
}: {
  group: TransactionGroup;
  currency: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View>
      <Text style={[text.label, styles.dateLabel]}>{group.label}</Text>
      <View style={{ gap: spacing.md }}>
        {group.transactions.map((tx) => (
          <TransactionRow key={tx.id} tx={tx} currency={currency} />
        ))}
      </View>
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
          tintColor={isExpense ? colors.onSurface : colors.primary}
          size={20}
        />
      </View>
      <View style={{ flex: 1 }}>
        <Text style={styles.txMerchant} numberOfLines={1}>
          {tx.merchant_name}
        </Text>
        <View style={styles.metaRow}>
          <Text style={text.meta} numberOfLines={1}>
            {tx.category?.name ?? tx.transaction_type}
          </Text>
          {tx.recurring_transaction_id ? (
            <View style={styles.pill}>
              <SymbolView
                name={{ ios: "arrow.triangle.2.circlepath", android: "loop", web: "loop" }}
                tintColor={colors.primary}
                size={10}
              />
              <Text style={styles.pillText}>Recurring</Text>
            </View>
          ) : null}
          {tx.distribution ? (
            <View style={styles.pill}>
              <SymbolView
                name={{
                  ios: "rectangle.split.3x1",
                  android: "splitscreen",
                  web: "splitscreen",
                }}
                tintColor={colors.primary}
                size={10}
              />
              <Text style={styles.pillText}>Distributed</Text>
            </View>
          ) : null}
        </View>
      </View>
      <View style={{ alignItems: "flex-end" }}>
        <Text
          style={[
            styles.txAmount,
            { color: isExpense ? colors.onSurface : colors.primary },
          ]}
        >
          {sign}
          {formatCurrency(Number(tx.amount), currency)}
        </Text>
        <Text style={[text.label, { fontSize: 9, marginTop: 2 }]}>
          {formatTime(tx.occurred_at)}
        </Text>
      </View>
    </Pressable>
  );
}

// -- helpers ----------------------------------------------------------------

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

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString(undefined, {
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

function useDebounce<T>(value: T, delay: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(t);
  }, [value, delay]);
  return debounced;
}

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

  header: { marginBottom: spacing.xl },

  searchRow: {
    flexDirection: "row",
    alignItems: "stretch",
    gap: spacing.sm,
    marginBottom: spacing.md,
  },
  searchWrap: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.md,
  },
  filterBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: spacing.md,
    borderRadius: radius.md,
    backgroundColor: colors.surfaceContainerHigh,
  },
  filterBtnActive: { backgroundColor: colors.primary },
  filterBtnCount: {
    color: colors.onPrimary,
    fontSize: 11,
    fontWeight: "800",
  },
  searchInput: {
    flex: 1,
    color: colors.onSurface,
    fontSize: 15,
    padding: 0,
  },

  chipsRow: {
    gap: spacing.sm,
    paddingVertical: spacing.xs,
  },
  chip: {
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.sm,
    borderRadius: radius.pill,
  },
  chipActive: { backgroundColor: colors.primary },
  chipInactive: { backgroundColor: colors.surfaceContainer },
  chipText: { fontSize: 12, fontWeight: "700", letterSpacing: 0.4 },
  chipTextActive: { color: colors.onPrimary },
  chipTextInactive: { color: colors.onSurfaceVariant },

  dateLabel: {
    marginBottom: spacing.md,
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
  txMerchant: { ...text.bodySemibold },
  metaRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    marginTop: 2,
    flexWrap: "wrap",
  },
  txAmount: { fontSize: 15, fontWeight: "700" },
  pill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: radius.sm,
    backgroundColor: colors.primary + "1A",
  },
  pillText: {
    fontSize: 9,
    color: colors.primary,
    fontWeight: "700",
    letterSpacing: 0.6,
    textTransform: "uppercase",
  },

  emptyText: {
    ...text.meta,
    textAlign: "center",
    marginTop: 80,
  },
  errorText: {
    color: colors.error,
    textAlign: "center",
    marginTop: 80,
  },

  // Advanced-filter sheet
  sheetBackdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.6)",
    justifyContent: "flex-end",
  },
  sheet: {
    backgroundColor: colors.surfaceContainer,
    borderTopLeftRadius: radius.lg,
    borderTopRightRadius: radius.lg,
    maxHeight: "85%",
    paddingHorizontal: spacing.xl,
    paddingBottom: spacing.xl,
  },
  sheetHandle: {
    width: 40,
    height: 4,
    borderRadius: 2,
    backgroundColor: colors.outlineVariant + "88",
    alignSelf: "center",
    marginTop: spacing.sm,
    marginBottom: spacing.md,
  },
  sheetScroll: { paddingBottom: spacing.xl, gap: spacing.md },
  sheetTitle: {
    fontSize: 20,
    fontWeight: "800",
    color: colors.onSurface,
    marginBottom: spacing.md,
  },
  filterLabel: { marginTop: spacing.md, marginBottom: spacing.sm },
  row2: { flexDirection: "row", gap: spacing.sm },
  input: {
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: 10,
    color: colors.onSurface,
    fontSize: 14,
  },
  chipPickerRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: spacing.sm,
  },
  chipSmall: {
    paddingHorizontal: spacing.md,
    paddingVertical: 8,
    borderRadius: radius.pill,
  },
  sheetActions: {
    flexDirection: "row",
    justifyContent: "flex-end",
    gap: spacing.sm,
    marginTop: spacing.xl,
  },
  btnPrimary: {
    backgroundColor: colors.primary,
    paddingHorizontal: spacing.xl,
    paddingVertical: 10,
    borderRadius: radius.md,
  },
  btnPrimaryText: {
    color: colors.onPrimary,
    fontWeight: "800",
    fontSize: 12,
    letterSpacing: 1.2,
    textTransform: "uppercase",
  },
  btnGhost: {
    paddingHorizontal: spacing.lg,
    paddingVertical: 10,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.outline,
  },
  btnGhostText: {
    color: colors.onSurfaceVariant,
    fontWeight: "700",
    fontSize: 12,
    letterSpacing: 1,
    textTransform: "uppercase",
  },
  });
