import {
  ApiError,
  createLoan,
  getMe,
  listLoans,
  payLoan,
  type LoanFrequency,
  type LoanKind,
  type LoanResponse,
} from "@fivo/api";
import { Stack } from "expo-router";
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

import { TextField } from "@/components/PasswordInput";
import { Button, Chip, Label, Meta, Panel, PanelHeader, Row } from "@/components/ui";
import { dueLabel, formatLoanAmount, shortDate } from "@/lib/loans";
import { spacing, useTheme, type ColorPalette } from "@/lib/theme";

const FREQUENCIES: LoanFrequency[] = ["weekly", "fortnightly", "monthly"];

function isoIn(days: number): string {
  return new Date(Date.now() + days * 86400000).toISOString().slice(0, 10);
}

/** EMIs and credit-card bills: what's due, mark paid, add one. */
export default function LoansScreen() {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [loans, setLoans] = useState<LoanResponse[] | null>(null);
  const [currency, setCurrency] = useState("INR");
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [adding, setAdding] = useState(false);

  const load = useCallback(async () => {
    try {
      setLoans(await listLoans());
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load loans");
    }
  }, []);

  useEffect(() => {
    void load();
    getMe()
      .then((u) => setCurrency(u.preferred_currency || "INR"))
      .catch(() => {});
  }, [load]);

  async function pay(loan: LoanResponse, amount?: number) {
    try {
      await payLoan(loan.id, amount ? { amount } : {});
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't mark it paid");
    }
  }

  const active = loans?.filter((l) => l.is_active) ?? [];
  const closed = loans?.filter((l) => !l.is_active) ?? [];

  return (
    <>
      <Stack.Screen
        options={{
          title: "Loans & cards",
          headerStyle: { backgroundColor: colors.background },
          headerTintColor: colors.onSurface,
          headerTitleStyle: { fontWeight: "600" },
        }}
      />
      <SafeAreaView style={styles.container} edges={["bottom"]}>
        <ScrollView
          contentContainerStyle={styles.scroll}
          keyboardShouldPersistTaps="handled"
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={async () => {
                setRefreshing(true);
                await load();
                setRefreshing(false);
              }}
              tintColor={colors.onSurfaceVariant}
            />
          }
        >
          <Meta>
            EMIs and card bills with their due dates. Fivo brings up what&apos;s due on your call;
            say &ldquo;paid it&rdquo; to mark it.
          </Meta>
          {error ? <Text style={styles.error}>{error}</Text> : null}

          {adding ? (
            <AddLoan
              onCancel={() => setAdding(false)}
              onSaved={async () => {
                setAdding(false);
                await load();
              }}
            />
          ) : (
            <Button
              title="Add loan or card"
              variant="primary"
              onPress={() => setAdding(true)}
              testID="loan-add"
            />
          )}

          {loans == null ? (
            <ActivityIndicator color={colors.onSurfaceVariant} style={{ marginTop: 48 }} />
          ) : active.length === 0 ? (
            <Panel style={styles.empty}>
              <Text style={styles.rowTitle}>No loans or cards yet</Text>
              <Meta style={{ textAlign: "center" }}>
                Add your EMIs and card bills so Fivo can remind you before they&apos;re due.
              </Meta>
            </Panel>
          ) : (
            <Panel>
              <PanelHeader title={`Active (${active.length})`} />
              {active.map((loan, i) => (
                <LoanRow
                  key={loan.id}
                  loan={loan}
                  currency={currency}
                  first={i === 0}
                  onPay={(amount) => pay(loan, amount)}
                />
              ))}
            </Panel>
          )}
          {closed.length > 0 ? (
            <Panel>
              <PanelHeader title={`Paid off (${closed.length})`} />
              {closed.map((loan, i) => (
                <LoanRow key={loan.id} loan={loan} currency={currency} first={i === 0} />
              ))}
            </Panel>
          ) : null}
        </ScrollView>
      </SafeAreaView>
    </>
  );
}

function LoanRow({
  loan,
  currency,
  first,
  onPay,
}: {
  loan: LoanResponse;
  currency: string;
  first: boolean;
  onPay?: (amount?: number) => void;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const isCard = loan.kind === "credit_card";
  const meta = [
    loan.lender_name,
    loan.outstanding != null ? `${formatLoanAmount(loan.outstanding, currency)} left` : null,
    loan.last_payment ? `last paid ${shortDate(loan.last_payment.paid_on)}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <Row first={first} testID="loan-row" style={{ flexWrap: "wrap" }}>
      <SymbolView
        name={
          isCard
            ? { ios: "creditcard", android: "credit_card", web: "credit_card" }
            : { ios: "building.columns", android: "account_balance", web: "account_balance" }
        }
        tintColor={colors.onSurfaceVariant}
        size={18}
      />
      <View style={styles.rowMain}>
        <Text style={styles.rowTitle} numberOfLines={1}>
          {loan.name}
        </Text>
        {meta ? <Meta numberOfLines={1}>{meta}</Meta> : null}
        <View style={{ flexDirection: "row", marginTop: 4 }}>
          <Chip tone={loan.status === "overdue" ? "error" : "default"}>{dueLabel(loan)}</Chip>
        </View>
      </View>
      <View style={{ alignItems: "flex-end", gap: 6 }}>
        <Text style={styles.amount}>{formatLoanAmount(loan.amount_due, currency)}</Text>
        {onPay ? (
          <View style={{ flexDirection: "row", gap: 6 }}>
            {loan.min_due != null ? (
              <Button
                title="Min"
                size="sm"
                onPress={() => onPay(loan.min_due ?? undefined)}
                testID="loan-pay-min"
              />
            ) : null}
            <Button title="Paid" size="sm" variant="primary" onPress={() => onPay()} testID="loan-pay" />
          </View>
        ) : null}
      </View>
    </Row>
  );
}

function AddLoan({ onCancel, onSaved }: { onCancel: () => void; onSaved: () => void }) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [kind, setKind] = useState<LoanKind>("loan");
  const [name, setName] = useState("");
  const [lender, setLender] = useState("");
  const [amount, setAmount] = useState("");
  const [minDue, setMinDue] = useState("");
  const [frequency, setFrequency] = useState<LoanFrequency>("monthly");
  const [due, setDue] = useState(isoIn(1));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isCard = kind === "credit_card";

  async function save() {
    const amt = Number.parseFloat(amount);
    if (!name.trim() || !Number.isFinite(amt) || amt <= 0) {
      setError("Add a name and the amount due.");
      return;
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(due)) {
      setError("Due date as YYYY-MM-DD.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const min = Number.parseFloat(minDue);
      await createLoan({
        kind,
        name: name.trim(),
        lender_name: lender.trim() || null,
        amount_due: amt,
        min_due: isCard && Number.isFinite(min) && min > 0 ? min : null,
        frequency: isCard ? "monthly" : frequency,
        next_due_date: due,
      });
      onSaved();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't save it");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel style={{ padding: spacing.lg, gap: spacing.md }}>
      <View style={styles.chips}>
        {(["loan", "credit_card"] as const).map((k) => (
          <Choice
            key={k}
            label={k === "loan" ? "Loan / EMI" : "Credit card"}
            on={kind === k}
            onPress={() => setKind(k)}
            testID={`loan-kind-${k}`}
          />
        ))}
      </View>
      <View style={{ gap: 6 }}>
        <Label>Name</Label>
        <TextField
          value={name}
          onChangeText={setName}
          placeholder={isCard ? "Shakti Platinum card" : "Sahyog group loan"}
          testID="loan-name"
        />
      </View>
      <View style={{ gap: 6 }}>
        <Label>{isCard ? "Bank" : "Lender"}</Label>
        <TextField value={lender} onChangeText={setLender} placeholder="Optional" />
      </View>
      <View style={{ gap: 6 }}>
        <Label>{isCard ? "Bill amount" : "EMI amount"}</Label>
        <TextField
          value={amount}
          onChangeText={setAmount}
          keyboardType="decimal-pad"
          placeholder="1200"
          testID="loan-amount"
        />
      </View>
      {isCard ? (
        <View style={{ gap: 6 }}>
          <Label>Minimum due</Label>
          <TextField value={minDue} onChangeText={setMinDue} keyboardType="decimal-pad" />
        </View>
      ) : (
        <View style={{ gap: 6 }}>
          <Label>Repaid</Label>
          <View style={styles.chips}>
            {FREQUENCIES.map((f) => (
              <Choice
                key={f}
                label={f[0].toUpperCase() + f.slice(1)}
                on={frequency === f}
                onPress={() => setFrequency(f)}
              />
            ))}
          </View>
        </View>
      )}
      <View style={{ gap: 6 }}>
        <Label>Next due date</Label>
        <View style={styles.chips}>
          {[
            ["Today", 0],
            ["Tomorrow", 1],
            ["In a week", 7],
          ].map(([label, days]) => (
            <Choice
              key={label}
              label={String(label)}
              on={due === isoIn(Number(days))}
              onPress={() => setDue(isoIn(Number(days)))}
            />
          ))}
        </View>
        <TextField value={due} onChangeText={setDue} placeholder="YYYY-MM-DD" testID="loan-due-date" />
      </View>
      {error ? <Text style={styles.error}>{error}</Text> : null}
      <View style={{ flexDirection: "row", gap: spacing.sm }}>
        <Button title="Cancel" onPress={onCancel} style={{ flex: 1 }} />
        <Button
          title={saving ? "Saving…" : "Save"}
          variant="primary"
          onPress={save}
          disabled={saving}
          style={{ flex: 1 }}
          testID="loan-save"
        />
      </View>
    </Panel>
  );
}

function Choice({
  label,
  on,
  onPress,
  testID,
}: {
  label: string;
  on: boolean;
  onPress: () => void;
  testID?: string;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="radio"
      accessibilityState={{ checked: on }}
      testID={testID}
      style={[styles.choice, on && styles.choiceOn]}
    >
      <Text style={[styles.choiceText, on && styles.choiceTextOn]}>{label}</Text>
    </Pressable>
  );
}

const makeStyles = (colors: ColorPalette) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.background },
    scroll: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.lg,
      paddingBottom: 120,
      gap: spacing.lg,
    },
    empty: {
      alignItems: "center",
      gap: spacing.xs,
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.xl,
    },
    rowMain: { flex: 1, minWidth: 0, gap: 2 },
    rowTitle: { fontSize: 15, fontWeight: "500", color: colors.onSurface },
    amount: { fontSize: 15, fontWeight: "500", color: colors.onSurface },
    error: { color: colors.error, fontSize: 13, fontWeight: "500" },
    chips: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
    choice: {
      paddingHorizontal: 12,
      height: 34,
      borderRadius: 8,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: colors.outlineVariant,
      justifyContent: "center",
    },
    choiceOn: { borderColor: colors.onSurface, backgroundColor: colors.surfaceContainerHigh },
    choiceText: { fontSize: 13.5, fontWeight: "500", color: colors.onSurfaceVariant },
    choiceTextOn: { color: colors.onSurface },
  });
