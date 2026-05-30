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
          headerTitleStyle: { fontWeight: "700" },
        }}
      />
      <SafeAreaView style={styles.container} edges={["bottom"]}>
        <ScrollView contentContainerStyle={styles.scroll}>
          {loading ? (
            <ActivityIndicator
              color={colors.primary}
              style={{ marginTop: 80 }}
            />
          ) : !txn ? (
            <Text style={styles.errorText}>
              {error ?? "Transaction not found"}
            </Text>
          ) : (
            <>
              <View style={styles.header}>
                <Text style={styles.merchantHeader}>{txn.merchant_name}</Text>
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
                >
                  {txn.transaction_type === "income" ? "+" : "−"}
                  {formatAmount(txn.amount)}
                </Text>
                <Text style={text.meta}>
                  {formatDateTime(txn.occurred_at)} · {labelOf(txn.payment_method)}
                </Text>
                <View style={styles.badgesRow}>
                  {txn.recurring_transaction_id ? (
                    <Badge label="Recurring" tone="info" />
                  ) : null}
                  {txn.distribution ? (
                    <Badge
                      label={`Distributed · ${txn.distribution.months} mo`}
                      tone="info"
                    />
                  ) : null}
                  <Badge label={labelOf(txn.status)} tone="muted" />
                </View>
              </View>

              {error ? <Text style={styles.errorBanner}>{error}</Text> : null}

              {!editing ? (
                <>
                  <View style={styles.card}>
                    <Detail label="Category" value={txn.category?.name ?? "—"} />
                    <Detail label="Payment method" value={labelOf(txn.payment_method)} />
                    {txn.description ? (
                      <Detail label="Description" value={txn.description} />
                    ) : null}
                    {txn.balance_after !== null &&
                    txn.balance_after !== undefined ? (
                      <Detail
                        label="Balance after"
                        value={formatAmount(txn.balance_after)}
                      />
                    ) : null}
                  </View>
                  <View style={styles.actionsRow}>
                    <ActionButton
                      icon={{ ios: "pencil", android: "edit", web: "edit" }}
                      label="Edit"
                      onPress={() => setEditing(true)}
                    />
                    <ActionButton
                      icon={{
                        ios: "calendar.badge.clock",
                        android: "calendar_month",
                        web: "calendar_month",
                      }}
                      label={txn.distribution ? "Re-distribute" : "Distribute"}
                      onPress={() => setDistributing(true)}
                    />
                    <ActionButton
                      icon={{
                        ios: "trash",
                        android: "delete",
                        web: "delete",
                      }}
                      label="Delete"
                      destructive
                      onPress={onConfirmDelete}
                      disabled={deleting}
                    />
                  </View>
                </>
              ) : (
                <View style={styles.card}>
                  <Field label="Merchant">
                    <TextInput
                      value={merchant}
                      onChangeText={setMerchant}
                      style={styles.input}
                      placeholderTextColor={colors.onSurfaceVariant}
                      maxLength={200}
                    />
                  </Field>
                  <Field label="Amount">
                    <TextInput
                      value={amount}
                      onChangeText={setAmount}
                      style={styles.input}
                      placeholderTextColor={colors.onSurfaceVariant}
                      keyboardType="decimal-pad"
                    />
                  </Field>
                  <Field label="Category">
                    <Pressable
                      onPress={() => setCatPickerOpen(true)}
                      style={({ pressed }) => [
                        styles.selectBox,
                        pressed && { opacity: 0.7 },
                      ]}
                    >
                      <Text style={styles.selectValue}>
                        {selectedCategory?.name ?? "Uncategorized"}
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
                  </Field>
                  <Field label="Payment method">
                    <Pressable
                      onPress={() => setMethodPickerOpen(true)}
                      style={({ pressed }) => [
                        styles.selectBox,
                        pressed && { opacity: 0.7 },
                      ]}
                    >
                      <Text style={styles.selectValue}>{selectedMethodLabel}</Text>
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
                  </Field>
                  <Field label="Description">
                    <TextInput
                      value={description}
                      onChangeText={setDescription}
                      style={[styles.input, { height: 80 }]}
                      placeholderTextColor={colors.onSurfaceVariant}
                      multiline
                      textAlignVertical="top"
                    />
                  </Field>
                  <View style={styles.formActions}>
                    <Pressable
                      onPress={() => {
                        if (txn) hydrateForm(txn);
                        setEditing(false);
                        setError(null);
                      }}
                      style={({ pressed }) => [
                        styles.btnGhost,
                        pressed && { opacity: 0.6 },
                      ]}
                    >
                      <Text style={styles.btnGhostText}>Cancel</Text>
                    </Pressable>
                    <Pressable
                      onPress={onSaveEdit}
                      disabled={saving}
                      style={({ pressed }) => [
                        styles.btnPrimary,
                        saving && { opacity: 0.4 },
                        pressed && { opacity: 0.8 },
                      ]}
                    >
                      <Text style={styles.btnPrimaryText}>
                        {saving ? "Saving…" : "Save changes"}
                      </Text>
                    </Pressable>
                  </View>
                </View>
              )}

              {distributing ? (
                <>
                  <Text style={[text.sectionTitle, { marginTop: spacing.xl }]}>
                    Distribute across months
                  </Text>
                  <Text style={[text.meta, { marginTop: 4, marginBottom: spacing.md }]}>
                    Splits the amount evenly into per-month slices. Affects
                    budget views; doesn't change the original transaction.
                  </Text>
                  <View style={styles.card}>
                    <Field label="Start month (YYYY-MM-01)">
                      <TextInput
                        value={distStart}
                        onChangeText={setDistStart}
                        style={styles.input}
                        placeholder="2026-05-01"
                        placeholderTextColor={colors.onSurfaceVariant}
                        autoCapitalize="none"
                      />
                    </Field>
                    <Field label="Number of months">
                      <TextInput
                        value={distMonths}
                        onChangeText={setDistMonths}
                        style={styles.input}
                        keyboardType="number-pad"
                        maxLength={3}
                      />
                    </Field>
                    <View style={styles.formActions}>
                      <Pressable
                        onPress={() => {
                          setDistributing(false);
                          setError(null);
                        }}
                        style={({ pressed }) => [
                          styles.btnGhost,
                          pressed && { opacity: 0.6 },
                        ]}
                      >
                        <Text style={styles.btnGhostText}>Cancel</Text>
                      </Pressable>
                      {txn.distribution ? (
                        <Pressable
                          onPress={onClearDistribution}
                          disabled={distSaving}
                          style={({ pressed }) => [
                            styles.btnDanger,
                            distSaving && { opacity: 0.4 },
                            pressed && { opacity: 0.8 },
                          ]}
                        >
                          <Text style={styles.btnDangerText}>
                            Clear current
                          </Text>
                        </Pressable>
                      ) : null}
                      <Pressable
                        onPress={onApplyDistribution}
                        disabled={distSaving}
                        style={({ pressed }) => [
                          styles.btnPrimary,
                          distSaving && { opacity: 0.4 },
                          pressed && { opacity: 0.8 },
                        ]}
                      >
                        <Text style={styles.btnPrimaryText}>
                          {distSaving ? "Applying…" : "Apply"}
                        </Text>
                      </Pressable>
                    </View>
                  </View>
                </>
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
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={{ gap: spacing.sm }}>
      <Text style={text.label}>{label}</Text>
      {children}
    </View>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.detailRow}>
      <Text style={text.label}>{label}</Text>
      <Text style={styles.detailValue}>{value}</Text>
    </View>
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
          selected && { color: colors.primary, fontWeight: "700" },
        ]}
      >
        {label}
      </Text>
      {selected ? (
        <SymbolView
          name={{ ios: "checkmark", android: "check", web: "check" }}
          tintColor={colors.primary}
          size={16}
        />
      ) : null}
    </Pressable>
  );
}

function Badge({
  label,
  tone,
}: {
  label: string;
  tone: "info" | "muted";
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View
      style={[
        styles.badge,
        tone === "info"
          ? { backgroundColor: colors.primary + "1F" }
          : { backgroundColor: colors.surfaceContainerHigh },
      ]}
    >
      <Text
        style={[
          styles.badgeText,
          tone === "info"
            ? { color: colors.primary }
            : { color: colors.onSurfaceVariant },
        ]}
      >
        {label.toUpperCase()}
      </Text>
    </View>
  );
}

function ActionButton({
  icon,
  label,
  onPress,
  destructive,
  disabled,
}: {
  icon: ComponentProps<typeof SymbolView>["name"];
  label: string;
  onPress: () => void;
  destructive?: boolean;
  disabled?: boolean;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [
        styles.actionBtn,
        destructive && { backgroundColor: colors.error + "1A" },
        disabled && { opacity: 0.4 },
        pressed && { opacity: 0.7 },
      ]}
    >
      <SymbolView
        name={icon}
        tintColor={destructive ? colors.error : colors.primary}
        size={18}
      />
      <Text
        style={[
          styles.actionBtnText,
          destructive && { color: colors.error },
        ]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

function labelOf(raw: string): string {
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

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.background },
  scroll: { padding: spacing.xl, paddingBottom: 120, gap: spacing.lg },

  header: { gap: 4 },
  merchantHeader: {
    fontSize: 22,
    fontWeight: "800",
    color: colors.onSurface,
    letterSpacing: -0.3,
  },
  amountHeader: {
    fontSize: 32,
    fontWeight: "900",
    letterSpacing: -0.6,
    marginVertical: 4,
  },
  badgesRow: {
    flexDirection: "row",
    gap: 6,
    flexWrap: "wrap",
    marginTop: spacing.sm,
  },
  badge: {
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: radius.pill,
  },
  badgeText: {
    fontSize: 9,
    fontWeight: "800",
    letterSpacing: 1.2,
  },

  errorBanner: {
    color: colors.error,
    backgroundColor: colors.error + "1A",
    padding: spacing.md,
    borderRadius: radius.md,
    fontSize: 13,
  },
  errorText: { color: colors.error, textAlign: "center", marginTop: 80 },

  card: {
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.lg,
    padding: spacing.lg,
    gap: spacing.md,
  },
  detailRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingVertical: 4,
  },
  detailValue: {
    color: colors.onSurface,
    fontSize: 14,
    fontWeight: "600",
    flexShrink: 1,
    textAlign: "right",
    marginLeft: spacing.md,
  },

  actionsRow: {
    flexDirection: "row",
    gap: spacing.sm,
  },
  actionBtn: {
    flex: 1,
    flexDirection: "column",
    alignItems: "center",
    gap: 6,
    paddingVertical: spacing.md,
    backgroundColor: colors.primary + "14",
    borderRadius: radius.md,
  },
  actionBtnText: {
    color: colors.primary,
    fontSize: 11,
    fontWeight: "800",
    letterSpacing: 1,
    textTransform: "uppercase",
  },

  input: {
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: 12,
    color: colors.onSurface,
    fontSize: 15,
  },
  selectBox: {
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: 12,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  selectValue: { color: colors.onSurface, fontSize: 15, fontWeight: "600" },

  formActions: {
    flexDirection: "row",
    justifyContent: "flex-end",
    gap: spacing.sm,
    marginTop: spacing.sm,
    flexWrap: "wrap",
  },
  btnPrimary: {
    backgroundColor: colors.primary,
    paddingHorizontal: spacing.lg,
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
  btnDanger: {
    paddingHorizontal: spacing.lg,
    paddingVertical: 10,
    borderRadius: radius.md,
    backgroundColor: colors.error + "1A",
    borderWidth: 1,
    borderColor: colors.error + "44",
  },
  btnDangerText: {
    color: colors.error,
    fontWeight: "700",
    fontSize: 12,
    letterSpacing: 1,
    textTransform: "uppercase",
  },

  modalBackdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.6)",
    justifyContent: "center",
    alignItems: "center",
    padding: spacing.xl,
  },
  pickerSheet: {
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.lg,
    paddingVertical: spacing.lg,
    paddingHorizontal: spacing.md,
    width: "100%",
    maxWidth: 380,
  },
  pickerTitle: {
    color: colors.onSurface,
    fontSize: 16,
    fontWeight: "800",
    paddingHorizontal: spacing.md,
    paddingBottom: spacing.md,
  },
  pickerRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: spacing.md,
    paddingVertical: 14,
    borderRadius: radius.sm,
  },
  pickerRowText: { color: colors.onSurface, fontSize: 14 },
  });
