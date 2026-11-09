import {
  ApiError,
  clearTransactionDistribution,
  deleteTransaction,
  getTransaction,
  listCategories,
  setTransactionDistribution,
  updateTransaction,
  type CategoryResponse,
  type PaymentMethod,
  type TransactionResponse,
} from "@fivo/api";
import { useRefreshStore } from "@fivo/store";
import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useEffect, useMemo, useState, type ComponentProps } from "react";
import {
  ActivityIndicator,
  Alert,
  Keyboard,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { Button, Chip, Label, Meta, Panel, Row } from "@/components/ui";
import { callHref } from "@/lib/calls";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

const PAYMENT_METHODS: { id: PaymentMethod; label: string }[] = [
  { id: "card", label: "Card" },
  { id: "upi", label: "UPI" },
  { id: "bank_transfer", label: "Bank transfer" },
  { id: "cash", label: "Cash" },
  { id: "wallet", label: "Wallet" },
];

export default function TransactionDetailScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const bumpRefresh = useRefreshStore((s) => s.bump);

  const [txn, setTxn] = useState<TransactionResponse | null>(null);
  const [categories, setCategories] = useState<CategoryResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Edit form buffers
  const [editing, setEditing] = useState(false);
  const [merchant, setMerchant] = useState("");
  const [amount, setAmount] = useState("");
  const [categoryId, setCategoryId] = useState<string | null>(null);
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>("card");
  const [description, setDescription] = useState("");
  const [catPickerOpen, setCatPickerOpen] = useState(false);
  const [methodPickerOpen, setMethodPickerOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  // Distribution form
  const [distributing, setDistributing] = useState(false);
  const [distMonths, setDistMonths] = useState("3");
  const [distStart, setDistStart] = useState(""); // YYYY-MM-01
  const [distSaving, setDistSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (!id) return;
    Promise.all([getTransaction(id), listCategories()])
      .then(([t, cats]) => {
        setTxn(t);
        setCategories(cats);
        hydrateForm(t);
      })
      .catch((e) =>
        setError(e instanceof ApiError ? e.message : "Couldn't load transaction"),
      )
      .finally(() => setLoading(false));
  }, [id]);

  function hydrateForm(t: TransactionResponse) {
    setMerchant(t.merchant_name);
    setAmount(String(t.amount));
    setCategoryId(t.category?.id ?? null);
    setPaymentMethod((t.payment_method as PaymentMethod) || "card");
    setDescription(t.description ?? "");
    // Distribute form defaults: 3 months from the txn's occurred month.
    const occurred = new Date(t.occurred_at);
    setDistStart(toStartOfMonth(occurred));
    setDistMonths(String(t.distribution?.months ?? 3));
  }

  async function onSaveEdit() {
    if (!txn) return;
    Keyboard.dismiss();
    const amountNum = Number(amount);
    if (!merchant.trim() || !(amountNum > 0)) {
      setError("Merchant and a positive amount are required.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const updated = await updateTransaction(txn.id, {
        merchant_name: merchant.trim(),
        amount: amountNum,
        category_id: categoryId,
        payment_method: paymentMethod,
        description: description.trim() || null,
      });
      setTxn(updated);
      hydrateForm(updated);
      setEditing(false);
      bumpRefresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save");
    } finally {
      setSaving(false);
    }
  }

  async function onApplyDistribution() {
    if (!txn) return;
    const months = parseInt(distMonths, 10);
    if (!Number.isFinite(months) || months < 1 || months > 120) {
      setError("Months must be between 1 and 120.");
      return;
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(distStart)) {
      setError("Pick a valid start month.");
      return;
    }
    setDistSaving(true);
    setError(null);
    try {
      const updated = await setTransactionDistribution(txn.id, {
        months,
        start_month: distStart,
      });
      setTxn(updated);
      setDistributing(false);
      bumpRefresh();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Couldn't apply distribution",
      );
    } finally {
      setDistSaving(false);
    }
  }

  async function onClearDistribution() {
    if (!txn) return;
    setDistSaving(true);
    setError(null);
    try {
      const updated = await clearTransactionDistribution(txn.id);
      setTxn(updated);
      bumpRefresh();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Couldn't clear distribution",
      );
    } finally {
      setDistSaving(false);
    }
  }

  function onConfirmDelete() {
    if (!txn) return;
    Alert.alert(
      "Delete transaction?",
      `"${txn.merchant_name}" will be permanently removed.`,
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "Delete",
          style: "destructive",
          onPress: async () => {
            setDeleting(true);
            try {
              await deleteTransaction(txn.id);
              bumpRefresh();
              router.back();
            } catch (err) {
              setError(
                err instanceof ApiError ? err.message : "Couldn't delete",
              );
              setDeleting(false);
            }
          },
        },
      ],
    );
  }

  const selectedCategory = categories.find((c) => c.id === categoryId);
  const selectedMethodLabel =
    PAYMENT_METHODS.find((m) => m.id === paymentMethod)?.label ?? paymentMethod;

  return (
    <>
      <Stack.Screen
        options={{
          headerStyle: { backgroundColor: colors.background },
          headerTintColor: colors.onSurface,
          headerTitleStyle: { fontSize: 16, fontWeight: "600" },
          headerLeft: () => (
            <Button
              variant="ghost"
              size="sm"
              title="Back"
              onPress={() => router.back()}
              icon={
                <SymbolView
                  name={{
                    ios: "chevron.left",
                    android: "arrow_back",
                    web: "arrow_back",
                  }}
                  tintColor={colors.onSurfaceVariant}
                  size={14}
                />
              }
              style={styles.backBtn}
            />
          ),
        }}
      />
      <SafeAreaView style={styles.container} edges={["bottom"]}>
        <ScrollView
          contentContainerStyle={styles.scroll}
          keyboardShouldPersistTaps="handled"
        >
          {loading ? (
            <ActivityIndicator
              color={colors.onSurfaceVariant}
              style={{ marginTop: 80 }}
            />
          ) : !txn ? (
            <Text style={styles.errorText}>
              {error ?? "Transaction not found"}
            </Text>
          ) : (
            <>
              <Panel style={styles.summary}>
                <Text style={styles.merchantHeader} numberOfLines={2}>
                  {txn.merchant_name}
                </Text>
                <Text
                  style={[
                    styles.amountHeader,
                    {
                      color:
                        txn.transaction_type === "income"
                          ? colors.primary
                          : colors.onSurface,
                    },
                  ]}
                  numberOfLines={1}
                  adjustsFontSizeToFit
                >
                  {txn.transaction_type === "income" ? "+" : "−"}
                  {formatAmount(txn.amount)}
                </Text>
                <Meta>
                  {formatDateTime(txn.occurred_at)} ·{" "}
                  {txn.category?.name ?? "Uncategorized"}
                </Meta>
                <View style={styles.badgesRow}>
                  {txn.recurring_transaction_id ? <Chip>Recurring</Chip> : null}
                  {txn.distribution ? (
                    <Chip>{`Distributed · ${txn.distribution.months} mo`}</Chip>
                  ) : null}
                  {txn.voice_call_id ? (
                    <Pressable
                      onPress={() => router.push(callHref(txn.voice_call_id!) as never)}
                      accessibilityRole="link"
                      accessibilityLabel="Logged on a Fivo call. Open the call"
                      hitSlop={6}
                    >
                      <Chip>Call ›</Chip>
                    </Pressable>
                  ) : null}
                  <Chip>{labelOf(txn.status)}</Chip>
                </View>
              </Panel>

              {error ? (
                <View style={styles.errorBanner}>
                  <Text style={styles.errorBannerText}>{error}</Text>
                </View>
              ) : null}

              {!editing ? (
                <>
                  <Panel>
                    <Detail
                      first
                      label="Category"
                      value={txn.category?.name ?? "Uncategorized"}
                    />
                    <Detail
                      label="Payment method"
                      value={labelOf(txn.payment_method)}
                    />
                    {txn.description ? (
                      <Detail label="Description" value={txn.description} />
                    ) : null}
                  </Panel>
                  <View style={styles.actions}>
                    <View style={styles.actionsRow}>
                      <Button
                        variant="secondary"
                        title="Edit"
                        onPress={() => setEditing(true)}
                        icon={
                          <SymbolView
                            name={{ ios: "pencil", android: "edit", web: "edit" }}
                            tintColor={colors.onSurfaceVariant}
                            size={15}
                          />
                        }
                        style={styles.flexBtn}
                      />
                      <Button
                        variant="secondary"
                        title={txn.distribution ? "Re-distribute" : "Distribute"}
                        onPress={() => setDistributing(true)}
                        icon={
                          <SymbolView
                            name={{
                              ios: "calendar.badge.clock",
                              android: "calendar_month",
                              web: "calendar_month",
                            }}
                            tintColor={colors.onSurfaceVariant}
                            size={15}
                          />
                        }
                        style={styles.flexBtn}
                      />
                    </View>
                    <Button
                      variant="danger"
                      title="Delete"
                      onPress={onConfirmDelete}
                      disabled={deleting}
                      icon={
                        <SymbolView
                          name={{
                            ios: "trash",
                            android: "delete",
                            web: "delete",
                          }}
                          tintColor={colors.error}
                          size={15}
                        />
                      }
                    />
                  </View>
                </>
              ) : (
                <View style={styles.form}>
                  <Field label="Merchant">
                    <Input
                      value={merchant}
                      onChangeText={setMerchant}
                      maxLength={200}
                    />
                  </Field>
                  <Field label="Amount">
                    <Input
                      value={amount}
                      onChangeText={setAmount}
                      keyboardType="decimal-pad"
                      style={styles.numInput}
                    />
                  </Field>
                  <Field label="Category">
                    <SelectBox
                      value={selectedCategory?.name ?? "Uncategorized"}
                      onPress={() => setCatPickerOpen(true)}
                    />
                  </Field>
                  <Field label="Payment method">
                    <SelectBox
                      value={selectedMethodLabel}
                      onPress={() => setMethodPickerOpen(true)}
                    />
                  </Field>
                  <Field label="Description">
                    <Input
                      value={description}
                      onChangeText={setDescription}
                      style={styles.multiline}
                      multiline
                      textAlignVertical="top"
                    />
                  </Field>
                  <View style={styles.actionsRow}>
                    <Button
                      variant="secondary"
                      title="Cancel"
                      onPress={() => {
                        if (txn) hydrateForm(txn);
                        setEditing(false);
                        setError(null);
                      }}
                      style={styles.flexBtn}
                    />
                    <Button
                      variant="primary"
                      title={saving ? "Saving…" : "Save changes"}
                      onPress={onSaveEdit}
                      disabled={saving}
                      style={styles.flexBtn}
                    />
                  </View>
                </View>
              )}

              {distributing ? (
                <View style={styles.form}>
                  <View style={styles.sectionHead}>
                    <Text style={text.sectionTitle}>
                      Distribute across months
                    </Text>
                    <Meta style={{ marginTop: 2 }}>
                      Splits the amount evenly into per-month slices. Affects
                      budget views; doesn't change the original transaction.
                    </Meta>
                  </View>
                  <Field label="Start month (YYYY-MM-01)">
                    <Input
                      value={distStart}
                      onChangeText={setDistStart}
                      placeholder="2026-05-01"
                      autoCapitalize="none"
                    />
                  </Field>
                  <Field label="Number of months">
                    <Input
                      value={distMonths}
                      onChangeText={setDistMonths}
                      keyboardType="number-pad"
                      maxLength={3}
                      style={styles.numInput}
                    />
                  </Field>
                  <View style={[styles.actionsRow, styles.actionsWrap]}>
                    <Button
                      variant="secondary"
                      title="Cancel"
                      onPress={() => {
                        setDistributing(false);
                        setError(null);
                      }}
                      style={styles.growBtn}
                    />
                    {txn.distribution ? (
                      <Button
                        variant="danger"
                        title="Clear current"
                        onPress={onClearDistribution}
                        disabled={distSaving}
                        style={styles.growBtn}
                      />
                    ) : null}
                    <Button
                      variant="primary"
                      title={distSaving ? "Applying…" : "Apply"}
                      onPress={onApplyDistribution}
                      disabled={distSaving}
                      style={styles.growBtn}
                    />
                  </View>
                </View>
              ) : null}
            </>
          )}
        </ScrollView>

        {/* Category picker */}
        <Modal
          visible={catPickerOpen}
          transparent
          animationType="fade"
          onRequestClose={() => setCatPickerOpen(false)}
        >
          <Pressable
            style={styles.modalBackdrop}
            onPress={() => setCatPickerOpen(false)}
          >
            <Pressable style={styles.pickerSheet}>
              <Text style={styles.pickerTitle}>Category</Text>
              <ScrollView style={{ maxHeight: 380 }}>
                <PickerRow
                  label="Uncategorized"
                  selected={categoryId === null}
                  onPress={() => {
                    setCategoryId(null);
                    setCatPickerOpen(false);
                  }}
                />
                {categories.map((c) => (
                  <PickerRow
                    key={c.id}
                    label={c.name}
                    selected={categoryId === c.id}
                    onPress={() => {
                      setCategoryId(c.id);
                      setCatPickerOpen(false);
                    }}
                  />
                ))}
              </ScrollView>
            </Pressable>
          </Pressable>
        </Modal>

        {/* Payment method picker */}
        <Modal
          visible={methodPickerOpen}
          transparent
          animationType="fade"
          onRequestClose={() => setMethodPickerOpen(false)}
        >
          <Pressable
            style={styles.modalBackdrop}
            onPress={() => setMethodPickerOpen(false)}
          >
            <Pressable style={styles.pickerSheet}>
              <Text style={styles.pickerTitle}>Payment method</Text>
              {PAYMENT_METHODS.map((m) => (
                <PickerRow
                  key={m.id}
                  label={m.label}
                  selected={paymentMethod === m.id}
                  onPress={() => {
                    setPaymentMethod(m.id);
                    setMethodPickerOpen(false);
                  }}
                />
              ))}
            </Pressable>
          </Pressable>
        </Modal>
      </SafeAreaView>
    </>
  );
}

function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <View style={{ gap: 6 }}>
      <Label>{label}</Label>
      {children}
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

function SelectBox({ value, onPress }: { value: string; onPress: () => void }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => [
        styles.input,
        styles.selectBox,
        pressed && styles.inputFocused,
      ]}
    >
      <Text style={styles.selectValue} numberOfLines={1}>
        {value}
      </Text>
      <SymbolView
        name={{
          ios: "chevron.up.chevron.down",
          android: "unfold_more",
          web: "unfold_more",
        }}
        tintColor={colors.onSurfaceVariant}
        size={14}
      />
    </Pressable>
  );
}

function Detail({
  label,
  value,
  first = false,
}: {
  label: string;
  value: string;
  first?: boolean;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <Row first={first} style={styles.detailRow}>
      <Label>{label}</Label>
      <Text style={styles.detailValue}>{value}</Text>
    </Row>
  );
}

function PickerRow({
  label,
  selected,
  onPress,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => [
        styles.pickerRow,
        pressed && { backgroundColor: colors.surfaceContainerHigh },
      ]}
    >
      <Text
        style={[
          styles.pickerRowText,
          selected && { fontWeight: "500" },
        ]}
        numberOfLines={1}
      >
        {label}
      </Text>
      {selected ? (
        <SymbolView
          name={{ ios: "checkmark", android: "check", web: "check" }}
          tintColor={colors.primary}
          size={15}
        />
      ) : null}
    </Pressable>
  );
}

function labelOf(raw: string): string {
  if (raw === "upi") return "UPI";
  return raw
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatAmount(n: number): string {
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function toStartOfMonth(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  return `${y}-${m}-01`;
}

const HAIRLINE = StyleSheet.hairlineWidth;

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.background },
    scroll: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.lg,
      paddingBottom: 120,
      gap: spacing.lg,
    },

    backBtn: { paddingHorizontal: spacing.sm, gap: 4 },

    summary: { padding: spacing.lg, gap: 4 },
    merchantHeader: {
      fontSize: 20,
      fontWeight: "600",
      color: colors.onSurface,
      letterSpacing: -0.3,
    },
    amountHeader: {
      ...text.hero,
      fontVariant: ["tabular-nums"],
      marginVertical: 2,
    },
    badgesRow: {
      flexDirection: "row",
      gap: 6,
      flexWrap: "wrap",
      marginTop: spacing.sm,
    },

    errorBanner: {
      backgroundColor: colors.errorContainer,
      borderColor: colors.error,
      borderWidth: HAIRLINE,
      borderRadius: radius.md,
      paddingHorizontal: spacing.md,
      paddingVertical: spacing.sm,
    },
    errorBannerText: { color: colors.error, fontSize: 13 },
    errorText: {
      ...text.meta,
      color: colors.error,
      textAlign: "center",
      marginTop: spacing.xxl,
    },

    detailRow: { justifyContent: "space-between", minHeight: 48 },
    detailValue: {
      color: colors.onSurface,
      fontSize: 15,
      fontWeight: "500",
      flexShrink: 1,
      textAlign: "right",
    },

    actions: { gap: spacing.sm },
    actionsRow: { flexDirection: "row", gap: spacing.sm },
    actionsWrap: { flexWrap: "wrap" },
    flexBtn: { flex: 1 },
    growBtn: { flexGrow: 1 },

    form: { gap: spacing.md },
    sectionHead: { marginTop: spacing.sm },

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
    numInput: { fontVariant: ["tabular-nums"] },
    multiline: { height: 88, paddingTop: 10, paddingBottom: 10 },
    selectBox: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      gap: spacing.sm,
    },
    selectValue: { flex: 1, color: colors.onSurface, fontSize: 15 },

    modalBackdrop: {
      flex: 1,
      backgroundColor: "rgba(0,0,0,0.5)",
      justifyContent: "center",
      alignItems: "center",
      padding: spacing.lg,
    },
    pickerSheet: {
      backgroundColor: colors.surfaceContainer,
      borderColor: colors.outlineVariant,
      borderWidth: HAIRLINE,
      borderRadius: radius.xl,
      paddingVertical: spacing.sm,
      width: "100%",
      maxWidth: 380,
      overflow: "hidden",
    },
    pickerTitle: {
      ...text.sectionTitle,
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.sm,
      paddingBottom: spacing.md,
      borderBottomColor: colors.outlineVariant,
      borderBottomWidth: HAIRLINE,
    },
    pickerRow: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      gap: spacing.md,
      paddingHorizontal: spacing.lg,
      minHeight: 48,
    },
    pickerRowText: { flex: 1, color: colors.onSurface, fontSize: 15 },
  });
