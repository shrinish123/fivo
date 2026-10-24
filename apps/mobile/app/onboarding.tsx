import { ApiError, completeOnboarding } from "@fivo/api";
import { useRefreshStore } from "@fivo/store";
import { useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useMemo, useState } from "react";
import {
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

import { FormError } from "@/components/FormError";
import { setCachedInitial } from "@/components/ScreenHeader";
import { Button, Label, Meta, PanelHeader } from "@/components/ui";
import { markOnboarded } from "@/lib/onboarding-gate";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette } from "@/lib/theme";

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
  const styles = useMemo(() => makeStyles(colors), [colors]);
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
        <ScrollView
          contentContainerStyle={styles.scroll}
          keyboardShouldPersistTaps="handled"
        >
          <View style={styles.stepHeader}>
            <Meta>Step {step} of 3</Meta>
            <View style={styles.progressTrack}>
              <View
                style={[styles.progressFill, { width: `${(step / 3) * 100}%` }]}
              />
            </View>
          </View>

          {step === 1 ? (
            <View style={styles.stepWrap}>
              <Text style={text.pageTitle}>What currency do you use?</Text>
              <Meta style={styles.body}>
                This sets the currency for your account and all transactions.
                Once you record transactions, it's locked.
              </Meta>
              <View style={styles.field}>
                <Label>Currency</Label>
                <Pressable
                  onPress={() => setCurrencyPickerOpen(true)}
                  accessibilityRole="button"
                  accessibilityHint="Tap to change"
                  style={({ pressed }) => [
                    styles.selectBox,
                    pressed && { borderColor: colors.outline },
                  ]}
                >
                  <Text style={styles.selectValue}>{currency}</Text>
                  <View style={styles.selectRight}>
                    <Meta>Tap to change</Meta>
                    <SymbolView
                      name={{
                        ios: "chevron.up.chevron.down",
                        android: "unfold_more",
                        web: "unfold_more",
                      }}
                      tintColor={colors.onSurfaceVariant}
                      size={13}
                    />
                  </View>
                </Pressable>
              </View>
            </View>
          ) : null}

          {step === 2 ? (
            <View style={styles.stepWrap}>
              <Text style={text.pageTitle}>Opening balance?</Text>
              <Meta style={styles.body}>
                How much money is in your account today? Skip to start at
                zero — you can edit this from Settings later.
              </Meta>
              <View style={styles.field}>
                <Label>Opening balance</Label>
                <AmountField
                  currency={currency}
                  value={openingBalance}
                  onChangeText={setOpeningBalance}
                  placeholder="0.00"
                />
              </View>
            </View>
          ) : null}

          {step === 3 ? (
            <View style={styles.stepWrap}>
              <Text style={text.pageTitle}>Set a monthly budget?</Text>
              <Meta style={styles.body}>
                Optional. We'll show your spend vs this number on the home
                screen. You can add per-category budgets later.
              </Meta>
              <Pressable
                onPress={() => setWantsBudget((v) => !v)}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: wantsBudget }}
                style={styles.toggleRow}
              >
                <View
                  style={[styles.checkbox, wantsBudget && styles.checkboxOn]}
                >
                  {wantsBudget ? (
                    <SymbolView
                      name={{ ios: "checkmark", android: "check", web: "check" }}
                      tintColor={colors.surface}
                      size={12}
                    />
                  ) : null}
                </View>
                <Text style={styles.toggleText}>
                  Yes, set a monthly budget
                </Text>
              </Pressable>
              {wantsBudget ? (
                <View style={[styles.field, { marginTop: spacing.sm }]}>
                  <Label>Monthly budget</Label>
                  <AmountField
                    currency={currency}
                    value={monthlyBudget}
                    onChangeText={setMonthlyBudget}
                    placeholder="e.g. 30000"
                    autoFocus
                  />
                </View>
              ) : null}
            </View>
          ) : null}

          <FormError message={error} />
        </ScrollView>

        <View style={styles.footer}>
          <Button
            title="Back"
            variant="ghost"
            disabled={step === 1}
            onPress={() => setStep((s) => (s > 1 ? ((s - 1) as 1 | 2) : s))}
          />
          {step < 3 ? (
            <Button
              title="Next"
              variant="primary"
              onPress={() => setStep((s) => ((s + 1) as 2 | 3))}
              style={styles.nextBtn}
            />
          ) : (
            <Button
              title="Get started"
              variant="primary"
              onPress={submit}
              loading={submitting}
              style={styles.nextBtn}
            />
          )}
        </View>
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
            <PanelHeader title="Currency" />
            <ScrollView style={{ maxHeight: 360 }}>
              {CURRENCIES.map((c, i) => {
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
                      i > 0 && styles.pickerRowDivider,
                      pressed && { backgroundColor: colors.surfaceContainerHigh },
                    ]}
                  >
                    <Text
                      style={[
                        styles.pickerRowText,
                        selected && styles.pickerRowTextSelected,
                      ]}
                    >
                      {c}
                    </Text>
                    {selected ? (
                      <SymbolView
                        name={{
                          ios: "checkmark",
                          android: "check",
                          web: "check",
                        }}
                        tintColor={colors.primary}
                        size={15}
                      />
                    ) : null}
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

// Input-styled amount field with the currency code as an inline prefix.
function AmountField({
  currency,
  value,
  onChangeText,
  placeholder,
  autoFocus,
}: {
  currency: string;
  value: string;
  onChangeText: (v: string) => void;
  placeholder: string;
  autoFocus?: boolean;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [focused, setFocused] = useState(false);
  return (
    <View style={[styles.amountBox, focused && { borderColor: colors.outline }]}>
      <Text style={styles.currencyTag}>{currency}</Text>
      <TextInput
        value={value}
        onChangeText={onChangeText}
        placeholder={placeholder}
        placeholderTextColor={colors.onSurfaceVariant}
        keyboardType="decimal-pad"
        style={styles.amountInput}
        autoFocus={autoFocus}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
      />
    </View>
  );
}

const makeStyles = (colors: ColorPalette) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.background },
    scroll: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.lg,
      paddingBottom: spacing.xl,
      gap: spacing.xl,
    },

    stepHeader: { gap: spacing.sm },
    progressTrack: {
      height: 3,
      borderRadius: 2,
      backgroundColor: colors.outlineVariant,
      overflow: "hidden",
    },
    progressFill: {
      height: "100%",
      borderRadius: 2,
      backgroundColor: colors.primary,
    },

    stepWrap: { gap: spacing.md },
    body: { fontSize: 15, lineHeight: 21, color: colors.onSurfaceVariant },
    field: { gap: 6 },

    selectBox: {
      height: 44,
      backgroundColor: colors.surfaceContainer,
      borderColor: colors.outlineVariant,
      borderWidth: StyleSheet.hairlineWidth,
      borderRadius: radius.md,
      paddingHorizontal: spacing.md,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
    },
    selectValue: { color: colors.onSurface, fontSize: 15, fontWeight: "500" },
    selectRight: { flexDirection: "row", alignItems: "center", gap: 6 },

    amountBox: {
      height: 44,
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.sm,
      backgroundColor: colors.surfaceContainer,
      borderColor: colors.outlineVariant,
      borderWidth: StyleSheet.hairlineWidth,
      borderRadius: radius.md,
      paddingHorizontal: spacing.md,
    },
    currencyTag: {
      fontSize: 13,
      fontWeight: "500",
      color: colors.onSurfaceVariant,
    },
    amountInput: {
      flex: 1,
      height: "100%",
      fontSize: 15,
      color: colors.onSurface,
      fontVariant: ["tabular-nums"],
    },

    toggleRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.sm,
      paddingVertical: spacing.sm,
      alignSelf: "flex-start",
    },
    checkbox: {
      width: 18,
      height: 18,
      borderRadius: 4,
      borderWidth: 1,
      borderColor: colors.outline,
      alignItems: "center",
      justifyContent: "center",
    },
    checkboxOn: {
      backgroundColor: colors.onSurface,
      borderColor: colors.onSurface,
    },
    toggleText: { fontSize: 15, color: colors.onSurface },

    footer: {
      flexDirection: "row",
      justifyContent: "space-between",
      alignItems: "center",
      gap: spacing.md,
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.md,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: colors.outlineVariant,
      backgroundColor: colors.background,
    },
    nextBtn: { minWidth: 120 },

    modalBackdrop: {
      flex: 1,
      backgroundColor: "rgba(0,0,0,0.6)",
      justifyContent: "center",
      alignItems: "center",
      padding: spacing.lg,
    },
    pickerSheet: {
      backgroundColor: colors.surfaceContainer,
      borderRadius: radius.lg,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: colors.outlineVariant,
      overflow: "hidden",
      width: "100%",
      maxWidth: 380,
    },
    pickerRow: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      paddingHorizontal: spacing.lg,
      minHeight: 48,
    },
    pickerRowDivider: {
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: colors.outlineVariant,
    },
    pickerRowText: { color: colors.onSurfaceVariant, fontSize: 15 },
    pickerRowTextSelected: { color: colors.onSurface, fontWeight: "500" },
  });
