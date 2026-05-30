import { ApiError, completeOnboarding } from "@fivo/api";
import { useRefreshStore } from "@fivo/store";
import { useRouter } from "expo-router";
import { useMemo, useState } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { setCachedInitial } from "@/components/ScreenHeader";
import { markOnboarded } from "@/lib/onboarding-gate";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

const CURRENCIES = ["INR", "USD", "EUR", "GBP", "JPY", "AUD", "CAD", "SGD"];

// First-launch flow shown when user.onboarded_at is null. Mirrors the
// web's 3-step OnboardingModal: currency → opening balance → optional
// monthly budget. Each step is skippable except Step 1 (currency is
// always submitted, defaulting to user.preferred_currency).
//
// Rendered as a full-screen route rather than a modal-over-tabs because
// we don't want the tab bar peeking under it. Auth-gated via _layout.tsx
// where we route here if onboarded_at is null.
export default function OnboardingScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
  const bumpRefresh = useRefreshStore((s) => s.bump);
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [currency, setCurrency] = useState("INR");
  const [openingBalance, setOpeningBalance] = useState("");
  const [wantsBudget, setWantsBudget] = useState(false);
  const [monthlyBudget, setMonthlyBudget] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [currencyPickerOpen, setCurrencyPickerOpen] = useState(false);

  async function submit() {
    setSubmitting(true);
    setError(null);
    const payload: {
      preferred_currency: string;
      opening_balance?: number;
      monthly_budget_amount?: number;
    } = { preferred_currency: currency };

    if (openingBalance.trim()) {
      const n = Number(openingBalance);
      if (Number.isFinite(n) && n >= 0) payload.opening_balance = n;
    }
    if (wantsBudget && monthlyBudget.trim()) {
      const n = Number(monthlyBudget);
      if (Number.isFinite(n) && n > 0) payload.monthly_budget_amount = n;
    }

    try {
      const updated = await completeOnboarding(payload);
      setCachedInitial((updated.first_name?.[0] ?? "?").toUpperCase());
      markOnboarded();
      bumpRefresh();
      router.replace("/(tabs)" as never);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Couldn't complete setup",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <SafeAreaView style={styles.container} edges={["top", "bottom"]}>
      <KeyboardAvoidingView
        behavior={Platform.OS === "ios" ? "padding" : undefined}
        style={{ flex: 1 }}
      >
        <ScrollView contentContainerStyle={styles.scroll}>
          <View style={styles.topRow}>
            <Text style={styles.stepLabel}>Step {step} of 3</Text>
            <View style={styles.progressRow}>
              {[1, 2, 3].map((n) => (
                <View
                  key={n}
                  style={[
                    styles.progressDot,
                    n <= step && styles.progressDotActive,
                  ]}
                />
              ))}
            </View>
          </View>

          {step === 1 ? (
            <View style={styles.stepWrap}>
              <Text style={styles.title}>What currency do you use?</Text>
              <Text style={styles.body}>
                This sets the currency for your account and all transactions.
                Once you record transactions, it's locked.
              </Text>
              <Pressable
                onPress={() => setCurrencyPickerOpen(true)}
                style={({ pressed }) => [
                  styles.selectBox,
                  pressed && { opacity: 0.7 },
                ]}
              >
                <Text style={styles.selectValue}>{currency}</Text>
                <Text style={styles.selectHint}>Tap to change</Text>
              </Pressable>
            </View>
          ) : null}

          {step === 2 ? (
            <View style={styles.stepWrap}>
              <Text style={styles.title}>Opening balance?</Text>
              <Text style={styles.body}>
                How much money is in your account today? Skip to start at
                zero — you can edit this from Settings later.
              </Text>
              <View style={styles.amountRow}>
                <Text style={styles.currencyTag}>{currency}</Text>
                <TextInput
                  value={openingBalance}
                  onChangeText={setOpeningBalance}
                  placeholder="0.00"
                  placeholderTextColor={colors.outline}
                  keyboardType="decimal-pad"
                  style={styles.amountInput}
                />
              </View>
            </View>
          ) : null}

          {step === 3 ? (
            <View style={styles.stepWrap}>
              <Text style={styles.title}>Set a monthly budget?</Text>
              <Text style={styles.body}>
                Optional. We'll show your spend vs this number on the home
                screen. You can add per-category budgets later.
              </Text>
              <Pressable
                onPress={() => setWantsBudget((v) => !v)}
                style={styles.toggleRow}
              >
                <View
                  style={[styles.checkbox, wantsBudget && styles.checkboxOn]}
                >
                  {wantsBudget ? <Text style={styles.checkMark}>✓</Text> : null}
                </View>
                <Text style={styles.toggleText}>
                  Yes, set a monthly budget
                </Text>
              </Pressable>
              {wantsBudget ? (
                <View style={[styles.amountRow, { marginTop: spacing.md }]}>
                  <Text style={styles.currencyTag}>{currency}</Text>
                  <TextInput
                    value={monthlyBudget}
                    onChangeText={setMonthlyBudget}
                    placeholder="e.g. 30000"
                    placeholderTextColor={colors.outline}
                    keyboardType="decimal-pad"
                    style={styles.amountInput}
                    autoFocus
                  />
                </View>
              ) : null}
            </View>
          ) : null}

          {error ? <Text style={styles.errorText}>{error}</Text> : null}

          <View style={styles.navRow}>
            <Pressable
              disabled={step === 1}
              onPress={() => setStep((s) => (s > 1 ? ((s - 1) as 1 | 2) : s))}
              style={({ pressed }) => [
                styles.navBack,
                step === 1 && { opacity: 0.3 },
                pressed && { opacity: 0.6 },
              ]}
            >
              <Text style={styles.navBackText}>← Back</Text>
            </Pressable>
            {step < 3 ? (
              <Pressable
                onPress={() => setStep((s) => ((s + 1) as 2 | 3))}
                style={({ pressed }) => [
                  styles.navNext,
                  pressed && { opacity: 0.8 },
                ]}
              >
                <Text style={styles.navNextText}>Next →</Text>
              </Pressable>
            ) : (
              <Pressable
                onPress={submit}
                disabled={submitting}
                style={({ pressed }) => [
                  styles.navNext,
                  submitting && { opacity: 0.5 },
                  pressed && { opacity: 0.8 },
                ]}
              >
                {submitting ? (
                  <ActivityIndicator color={colors.onPrimary} size="small" />
                ) : (
                  <Text style={styles.navNextText}>Get started</Text>
                )}
              </Pressable>
            )}
          </View>
        </ScrollView>
      </KeyboardAvoidingView>

      <Modal
        visible={currencyPickerOpen}
        transparent
        animationType="fade"
        onRequestClose={() => setCurrencyPickerOpen(false)}
      >
        <Pressable
          style={styles.modalBackdrop}
          onPress={() => setCurrencyPickerOpen(false)}
        >
          <Pressable style={styles.pickerSheet}>
            <Text style={styles.pickerTitle}>Currency</Text>
            <ScrollView style={{ maxHeight: 360 }}>
              {CURRENCIES.map((c) => {
                const selected = currency === c;
                return (
                  <Pressable
                    key={c}
                    onPress={() => {
                      setCurrency(c);
                      setCurrencyPickerOpen(false);
                    }}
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
                      {c}
                    </Text>
                  </Pressable>
                );
              })}
            </ScrollView>
          </Pressable>
        </Pressable>
      </Modal>
    </SafeAreaView>
  );
}

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.background },
  scroll: {
    padding: spacing.xl,
    paddingBottom: spacing.xxl,
    gap: spacing.lg,
  },

  topRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: spacing.md,
  },
  stepLabel: {
    color: colors.primary,
    fontSize: 10,
    fontWeight: "800",
    letterSpacing: 1.4,
    textTransform: "uppercase",
  },
  progressRow: { flexDirection: "row", gap: 4 },
  progressDot: {
    height: 4,
    width: 32,
    borderRadius: 2,
    backgroundColor: colors.outlineVariant + "44",
  },
  progressDotActive: { backgroundColor: colors.primary },

  stepWrap: { gap: spacing.md },
  title: {
    fontSize: 26,
    fontWeight: "800",
    color: colors.onSurface,
    letterSpacing: -0.4,
  },
  body: {
    ...text.meta,
    fontSize: 14,
    lineHeight: 20,
    marginBottom: spacing.md,
  },

  selectBox: {
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.lg,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  selectValue: { color: colors.onSurface, fontSize: 22, fontWeight: "800" },
  selectHint: {
    color: colors.onSurfaceVariant,
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 0.6,
    textTransform: "uppercase",
  },

  amountRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
  },
  currencyTag: {
    fontSize: 18,
    fontWeight: "800",
    color: colors.onSurfaceVariant,
    minWidth: 48,
    textAlign: "center",
  },
  amountInput: {
    flex: 1,
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.md,
    fontSize: 18,
    color: colors.onSurface,
  },

  toggleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    paddingVertical: spacing.sm,
  },
  checkbox: {
    width: 22,
    height: 22,
    borderRadius: 4,
    borderWidth: 2,
    borderColor: colors.outline,
    alignItems: "center",
    justifyContent: "center",
  },
  checkboxOn: {
    backgroundColor: colors.primary,
    borderColor: colors.primary,
  },
  checkMark: { color: colors.onPrimary, fontSize: 14, fontWeight: "900" },
  toggleText: { fontSize: 14, color: colors.onSurface, fontWeight: "500" },

  errorText: {
    color: colors.error,
    fontSize: 12,
    marginTop: spacing.md,
  },

  navRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    marginTop: spacing.xl,
  },
  navBack: { paddingVertical: spacing.sm, paddingHorizontal: spacing.md },
  navBackText: {
    color: colors.onSurfaceVariant,
    fontSize: 12,
    fontWeight: "800",
    letterSpacing: 1.2,
    textTransform: "uppercase",
  },
  navNext: {
    backgroundColor: colors.primary,
    paddingHorizontal: spacing.xl,
    paddingVertical: 12,
    borderRadius: radius.md,
    minWidth: 120,
    alignItems: "center",
  },
  navNextText: {
    color: colors.onPrimary,
    fontSize: 12,
    fontWeight: "800",
    letterSpacing: 1.2,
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
    paddingHorizontal: spacing.md,
    paddingVertical: 14,
    borderRadius: radius.sm,
  },
  pickerRowText: { color: colors.onSurface, fontSize: 14 },
  });
