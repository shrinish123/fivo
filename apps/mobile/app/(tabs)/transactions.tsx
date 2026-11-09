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
import { Button, Chip, Label, Meta, Panel, Row } from "@/components/ui";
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

const HAIRLINE = StyleSheet.hairlineWidth;

export default function TransactionsScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [groups, setGroups] = useState<TransactionGroup[]>([]);
  const [currency, setCurrency] = useState("USD");
  const [filter, setFilter] = useState<TypeFilter>("all");
  const [search, setSearch] = useState("");
  const [searchFocused, setSearchFocused] = useState(false);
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
          <Meta style={{ marginTop: 2 }}>Every move across your money.</Meta>
        </View>

        <View style={styles.searchRow}>
          <View
            style={[styles.searchWrap, searchFocused && styles.inputFocused]}
          >
            <SymbolView
              name={{
                ios: "magnifyingglass",
                android: "search",
                web: "search",
              }}
              tintColor={colors.onSurfaceVariant}
              size={16}
            />
            <TextInput
              value={search}
              onChangeText={setSearch}
              onFocus={() => setSearchFocused(true)}
              onBlur={() => setSearchFocused(false)}
              placeholder="Search transactions"
              placeholderTextColor={colors.onSurfaceMuted}
              style={styles.searchInput}
            />
          </View>
          <Button
            variant="secondary"
            onPress={() => setFiltersOpen(true)}
            accessibilityLabel="Advanced filters"
            title={activeAdvCount > 0 ? String(activeAdvCount) : undefined}
            icon={
              <SymbolView
                name={{
                  ios: "slider.horizontal.3",
                  android: "tune",
                  web: "tune",
                }}
                tintColor={
                  activeAdvCount > 0 ? colors.onSurface : colors.onSurfaceVariant
                }
                size={16}
              />
            }
            style={
              activeAdvCount > 0
                ? [styles.iconBtnWithCount, styles.selected]
                : styles.iconBtn
            }
          />
          <Button
            variant="secondary"
            onPress={onExportCsv}
            loading={exporting}
            accessibilityLabel="Export transactions as CSV"
            icon={
              <SymbolView
                name={{
                  ios: "square.and.arrow.down",
                  android: "file_download",
                  web: "file_download",
                }}
                tintColor={colors.onSurfaceVariant}
                size={16}
              />
            }
            style={styles.iconBtn}
          />
        </View>

        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.chipsRow}
        >
          {FILTERS.map((f) => {
            const active = f.id === filter;
            return (
              <Button
                key={f.id}
                size="sm"
                variant="secondary"
                title={f.label}
                onPress={() => setFilter(f.id)}
                style={active && styles.selected}
              />
            );
          })}
        </ScrollView>

        {loading ? (
          <ActivityIndicator
            color={colors.onSurfaceVariant}
            style={{ marginTop: 80 }}
          />
        ) : error ? (
          <Text style={styles.errorText}>{error}</Text>
        ) : groups.length === 0 ? (
          <Panel style={styles.emptyPanel}>
            <Meta style={{ textAlign: "center" }}>
              Nothing yet. Try the voice mic.
            </Meta>
          </Panel>
        ) : (
          <View style={styles.groups}>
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
          <ScrollView
            contentContainerStyle={styles.sheetScroll}
            keyboardShouldPersistTaps="handled"
          >
            <Text style={text.sectionTitle}>Filters</Text>

            <View style={styles.field}>
              <Label>Date range</Label>
              <View style={styles.row2}>
                <Input
                  value={draft.date_from ?? ""}
                  onChangeText={(v) =>
                    setDraft((d) => ({ ...d, date_from: v }))
                  }
                  placeholder="From (YYYY-MM-DD)"
                  style={{ flex: 1 }}
                  autoCapitalize="none"
                />
                <Input
                  value={draft.date_to ?? ""}
                  onChangeText={(v) => setDraft((d) => ({ ...d, date_to: v }))}
                  placeholder="To (YYYY-MM-DD)"
                  style={{ flex: 1 }}
                  autoCapitalize="none"
                />
              </View>
            </View>

            <View style={styles.field}>
              <Label>Amount range</Label>
              <View style={styles.row2}>
                <Input
                  value={draft.amount_min ?? ""}
                  onChangeText={(v) =>
                    setDraft((d) => ({ ...d, amount_min: v }))
                  }
                  placeholder="Min"
                  style={{ flex: 1 }}
                  keyboardType="decimal-pad"
                />
                <Input
                  value={draft.amount_max ?? ""}
                  onChangeText={(v) =>
                    setDraft((d) => ({ ...d, amount_max: v }))
                  }
                  placeholder="Max"
                  style={{ flex: 1 }}
                  keyboardType="decimal-pad"
                />
              </View>
            </View>

            <View style={styles.field}>
              <Label>Payment method</Label>
              <ChipPicker
                options={methods}
                value={draft.payment_method}
                onChange={(v) =>
                  setDraft((d) => ({ ...d, payment_method: v ?? undefined }))
                }
              />
            </View>

            <View style={styles.field}>
              <Label>Status</Label>
              <ChipPicker
                options={statuses}
                value={draft.status}
                onChange={(v) =>
                  setDraft((d) => ({ ...d, status: v ?? undefined }))
                }
              />
            </View>

            <View style={styles.sheetActions}>
              <Button
                variant="secondary"
                title="Clear all"
                onPress={onClear}
                style={{ flex: 1 }}
              />
              <Button
                variant="primary"
                title="Apply"
                onPress={() => onApply(draft)}
                style={{ flex: 1 }}
              />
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
          <Button
            key={o.id}
            size="sm"
            variant="secondary"
            title={o.label}
            onPress={() => onChange(active ? null : o.id)}
            style={active && styles.selected}
          />
        );
      })}
    </View>
  );
}

/** Text input matching the shared form style; border darkens on focus. */
function Input({
  style,
  onFocus,
  onBlur,
  ...props
}: ComponentProps<typeof TextInput>) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [focused, setFocused] = useState(false);
  return (
    <TextInput
      placeholderTextColor={colors.onSurfaceMuted}
      {...props}
      onFocus={(e) => {
        setFocused(true);
        onFocus?.(e);
      }}
      onBlur={(e) => {
        setFocused(false);
        onBlur?.(e);
      }}
      style={[styles.input, focused && styles.inputFocused, style]}
    />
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
      <Label style={styles.dateLabel}>{group.label}</Label>
      <Panel>
        {group.transactions.map((tx, i) => (
          <TransactionRow
            key={tx.id}
            tx={tx}
            currency={currency}
            first={i === 0}
          />
        ))}
      </Panel>
    </View>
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
  const time = formatTime(tx.occurred_at);
  const category = tx.category?.name ?? "Uncategorized";
  return (
    <Row
      first={first}
      onPress={() => router.push(`/transaction/${tx.id}` as never)}
    >
      <SymbolView
        name={pickSymbol(tx.category?.name, tx.transaction_type)}
        tintColor={colors.onSurfaceVariant}
        size={18}
      />
      <View style={styles.txBody}>
        <Text style={styles.txMerchant} numberOfLines={1}>
          {tx.merchant_name}
        </Text>
        <View style={styles.metaRow}>
          <Meta numberOfLines={1} style={styles.metaText}>
            {time ? `${category} · ${time}` : category}
          </Meta>
          {tx.recurring_transaction_id ? <Chip>Recurring</Chip> : null}
          {tx.distribution ? <Chip>Distributed</Chip> : null}
          {tx.voice_call_id ? <Chip>Call</Chip> : null}
        </View>
      </View>
      <Text
        style={[
          styles.txAmount,
          { color: isExpense ? colors.onSurface : colors.primary },
        ]}
        numberOfLines={1}
      >
        {sign}
        {formatCurrency(Number(tx.amount), currency)}
      </Text>
    </Row>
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
    scroll: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.sm,
      paddingBottom: 120,
    },

    header: { marginBottom: spacing.lg },

    searchRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.sm,
      marginBottom: spacing.md,
    },
    searchWrap: {
      flex: 1,
      minWidth: 0,
      height: 44,
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.sm,
      backgroundColor: colors.surfaceContainer,
      borderColor: colors.outlineVariant,
      borderWidth: HAIRLINE,
      borderRadius: radius.md,
      paddingHorizontal: spacing.md,
    },
    searchInput: {
      flex: 1,
      color: colors.onSurface,
      fontSize: 15,
      padding: 0,
    },
    iconBtn: { width: 44, height: 44, paddingHorizontal: 0 },
    iconBtnWithCount: {
      height: 44,
      minWidth: 44,
      paddingHorizontal: spacing.md,
      gap: 6,
    },
    // Selected state for filter buttons / chips: raised fill + ink border.
    selected: {
      backgroundColor: colors.surfaceContainerHigh,
      borderColor: colors.onSurface,
    },

    chipsRow: { gap: spacing.sm },

    groups: { gap: spacing.xl, marginTop: spacing.xl },
    dateLabel: { marginBottom: spacing.sm },

    txBody: { flex: 1, minWidth: 0 },
    txMerchant: { fontSize: 15, fontWeight: "500", color: colors.onSurface },
    metaRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: 6,
      marginTop: 2,
      flexWrap: "wrap",
    },
    metaText: { flexShrink: 1 },
    txAmount: {
      fontSize: 15,
      fontWeight: "500",
      fontVariant: ["tabular-nums"],
      marginLeft: spacing.sm,
    },

    emptyPanel: {
      marginTop: spacing.xl,
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.xl,
    },
    errorText: {
      ...text.meta,
      color: colors.error,
      textAlign: "center",
      marginTop: spacing.xxl,
    },

    // Advanced-filter sheet
    sheetBackdrop: {
      flex: 1,
      backgroundColor: "rgba(0,0,0,0.5)",
      justifyContent: "flex-end",
    },
    sheet: {
      backgroundColor: colors.surfaceContainer,
      borderTopLeftRadius: radius.xl,
      borderTopRightRadius: radius.xl,
      borderColor: colors.outlineVariant,
      borderWidth: HAIRLINE,
      borderBottomWidth: 0,
      maxHeight: "85%",
      paddingHorizontal: spacing.lg,
      paddingBottom: spacing.xl,
    },
    sheetHandle: {
      width: 36,
      height: 4,
      borderRadius: 2,
      backgroundColor: colors.outlineVariant,
      alignSelf: "center",
      marginTop: spacing.sm,
      marginBottom: spacing.md,
    },
    sheetScroll: { paddingBottom: spacing.lg, gap: spacing.lg },
    field: { gap: spacing.sm },
    row2: { flexDirection: "row", gap: spacing.sm },
    input: {
      height: 44,
      backgroundColor: colors.surfaceContainer,
      borderColor: colors.outlineVariant,
      borderWidth: HAIRLINE,
      borderRadius: radius.md,
      paddingHorizontal: spacing.md,
      color: colors.onSurface,
      fontSize: 15,
    },
    inputFocused: { borderColor: colors.outline },
    chipPickerRow: {
      flexDirection: "row",
      flexWrap: "wrap",
      gap: spacing.sm,
    },
    sheetActions: {
      flexDirection: "row",
      gap: spacing.sm,
      marginTop: spacing.sm,
    },
  });
