import {
  ApiError,
  getMe,
  listAccounts,
  logout,
  updateMe,
  type AccountResponse,
  type UserResponse,
} from "@fivo/api";
import { Stack, useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useEffect, useMemo, useState, type ComponentProps } from "react";
import {
  ActivityIndicator,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { resetOnboardingCheck } from "@/lib/onboarding-gate";
import {
  radius,
  spacing,
  useTheme,
  type ColorPalette,
  type TextStyles,
  type ThemeMode,
} from "@/lib/theme";

// Mirrors the curated list in apps/web/.../settings/page.tsx. If the
// user's stored timezone isn't in this list we append it so they don't
// "lose" their existing choice.
const TIMEZONES = [
  "UTC",
  "America/Los_Angeles",
  "America/New_York",
  "Europe/London",
  "Europe/Berlin",
  "Asia/Kolkata",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Australia/Sydney",
];

// Mirrors the web's settings → Appearance triplet. Picking one persists
// via SecureStore through the ThemeProvider; on next launch we restore.
const THEME_OPTIONS: {
  value: ThemeMode;
  label: string;
  description: string;
  icon: ComponentProps<typeof SymbolView>["name"];
}[] = [
  {
    value: "system",
    label: "System",
    description: "Follow your phone's setting",
    icon: {
      ios: "circle.lefthalf.filled",
      android: "brightness_medium",
      web: "brightness_medium",
    },
  },
  {
    value: "light",
    label: "Light",
    description: "Bright surfaces, dark text",
    icon: { ios: "sun.max", android: "light_mode", web: "light_mode" },
  },
  {
    value: "dark",
    label: "Dark",
    description: "Dim surfaces, light text",
    icon: { ios: "moon", android: "dark_mode", web: "dark_mode" },
  },
];

export default function SettingsScreen() {
  const router = useRouter();
  const { colors, text, mode, setMode } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [user, setUser] = useState<UserResponse | null>(null);
  const [timezone, setTimezone] = useState("UTC");
  const [accounts, setAccounts] = useState<AccountResponse[] | null>(null);
  const [acctError, setAcctError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tzPickerOpen, setTzPickerOpen] = useState(false);

  useEffect(() => {
    getMe()
      .then((u) => {
        setUser(u);
        setTimezone(u.timezone || "UTC");
      })
      .catch((e) =>
        setError(e instanceof ApiError ? e.message : "Couldn't load"),
      );
    listAccounts()
      .then(setAccounts)
      .catch((e) =>
        setAcctError(
          e instanceof ApiError ? e.message : "Couldn't load accounts",
        ),
      );
  }, []);

  async function onSave() {
    if (!user) return;
    setSaving(true);
    setStatus(null);
    setError(null);
    try {
      const updated = await updateMe({ timezone });
      setUser(updated);
      setStatus("Saved");
      setTimeout(() => setStatus(null), 2000);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save");
    } finally {
      setSaving(false);
    }
  }

  function onSignOut() {
    logout();
    // Reset the gate cache so the next signed-in user (could be a fresh
    // signup) gets re-evaluated for onboarding instead of inheriting our
    // "already onboarded" state.
    resetOnboardingCheck();
    router.replace("/(auth)/login" as never);
  }

  const tzOptions = TIMEZONES.includes(timezone)
    ? TIMEZONES
    : [...TIMEZONES, timezone];
  const dirty = user && timezone !== (user.timezone || "UTC");

  return (
    <>
      <Stack.Screen
        options={{
          title: "Settings",
          headerStyle: { backgroundColor: colors.background },
          headerTintColor: colors.onSurface,
          headerTitleStyle: { fontWeight: "700" },
        }}
      />
      <SafeAreaView style={styles.container} edges={["bottom"]}>
        <ScrollView contentContainerStyle={styles.scroll}>
          {!user ? (
            <ActivityIndicator
              color={colors.primary}
              style={{ marginTop: 80 }}
            />
          ) : (
            <>
              <Text style={text.pageTitle}>Settings</Text>
              <Text style={[text.meta, { marginTop: 4, marginBottom: spacing.xl }]}>
                Preferences and account controls.
              </Text>

              <Text style={[text.label, styles.sectionLabel]}>Preferences</Text>
              <View style={styles.card}>
                <View style={styles.lockedField}>
                  <Text style={text.label}>Preferred currency</Text>
                  <View style={styles.lockedRow}>
                    <Text style={styles.lockedValue}>
                      {user.preferred_currency}
                    </Text>
                    <SymbolView
                      name={{ ios: "lock.fill", android: "lock", web: "lock" }}
                      tintColor={colors.onSurfaceVariant}
                      size={14}
                    />
                  </View>
                  <Text style={styles.fieldHint}>
                    Locked until multi-currency support ships.
                  </Text>
                </View>

                <View style={styles.field}>
                  <Text style={text.label}>Timezone</Text>
                  <Pressable
                    onPress={() => setTzPickerOpen(true)}
                    style={({ pressed }) => [
                      styles.selectBox,
                      pressed && { opacity: 0.7 },
                    ]}
                  >
                    <Text style={styles.selectValue}>{timezone}</Text>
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
                </View>

                <View style={styles.saveRow}>
                  <View style={{ flex: 1 }}>
                    {status ? (
                      <Text style={styles.statusOk}>{status}</Text>
                    ) : error ? (
                      <Text style={styles.statusErr}>{error}</Text>
                    ) : null}
                  </View>
                  <Pressable
                    onPress={onSave}
                    disabled={!dirty || saving}
                    style={({ pressed }) => [
                      styles.saveBtn,
                      (!dirty || saving) && { opacity: 0.4 },
                      pressed && { opacity: 0.8 },
                    ]}
                  >
                    <Text style={styles.saveBtnText}>
                      {saving ? "Saving…" : "Save"}
                    </Text>
                  </Pressable>
                </View>
              </View>

              <Text style={[text.label, styles.sectionLabel]}>Appearance</Text>
              <Text style={[text.meta, { marginBottom: spacing.md }]}>
                Saved on this device only.
              </Text>
              <View style={styles.themeRow}>
                {THEME_OPTIONS.map((opt) => {
                  const selected = mode === opt.value;
                  return (
                    <Pressable
                      key={opt.value}
                      onPress={() => setMode(opt.value)}
                      style={({ pressed }) => [
                        styles.themeCard,
                        selected && styles.themeCardSelected,
                        pressed && { opacity: 0.8 },
                      ]}
                    >
                      <SymbolView
                        name={opt.icon}
                        tintColor={
                          selected ? colors.primary : colors.onSurfaceVariant
                        }
                        size={22}
                      />
                      <Text
                        style={[
                          styles.themeCardLabel,
                          selected && { color: colors.onSurface },
                        ]}
                      >
                        {opt.label}
                      </Text>
                      <Text style={styles.themeCardDesc}>{opt.description}</Text>
                    </Pressable>
                  );
                })}
              </View>

              <Text style={[text.label, styles.sectionLabel]}>Accounts</Text>
              <Text style={[text.meta, { marginBottom: spacing.md }]}>
                Money sources Fivo tracks for you.
              </Text>
              <View style={styles.card}>
                {acctError ? (
                  <Text style={styles.statusErr}>{acctError}</Text>
                ) : accounts == null ? (
                  <ActivityIndicator color={colors.primary} />
                ) : accounts.length === 0 ? (
                  <Text style={text.meta}>No accounts yet.</Text>
                ) : (
                  <View style={{ gap: spacing.sm }}>
                    {accounts.map((a) => (
                      <AccountRow key={a.id} acc={a} />
                    ))}
                  </View>
                )}
              </View>

              <Pressable
                onPress={onSignOut}
                style={({ pressed }) => [
                  styles.signOut,
                  pressed && { opacity: 0.6 },
                ]}
              >
                <SymbolView
                  name={{
                    ios: "rectangle.portrait.and.arrow.right",
                    android: "logout",
                    web: "logout",
                  }}
                  tintColor={colors.error}
                  size={18}
                />
                <Text style={styles.signOutText}>Sign out of Fivo</Text>
              </Pressable>
            </>
          )}
        </ScrollView>

        <Modal
          visible={tzPickerOpen}
          transparent
          animationType="fade"
          onRequestClose={() => setTzPickerOpen(false)}
        >
          <Pressable
            style={styles.modalBackdrop}
            onPress={() => setTzPickerOpen(false)}
          >
            <Pressable style={styles.pickerSheet}>
              <Text style={styles.pickerTitle}>Timezone</Text>
              <ScrollView style={{ maxHeight: 360 }}>
                {tzOptions.map((tz) => {
                  const selected = tz === timezone;
                  return (
                    <Pressable
                      key={tz}
                      onPress={() => {
                        setTimezone(tz);
                        setTzPickerOpen(false);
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
                        {tz}
                      </Text>
                      {selected ? (
                        <SymbolView
                          name={{
                            ios: "checkmark",
                            android: "check",
                            web: "check",
                          }}
                          tintColor={colors.primary}
                          size={16}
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
    </>
  );
}

function AccountRow({ acc }: { acc: AccountResponse }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.acctRow}>
      <View style={{ flex: 1 }}>
        <View style={styles.acctTitleRow}>
          <Text style={styles.acctName}>{acc.name}</Text>
          {acc.is_primary ? (
            <View style={styles.primaryPill}>
              <Text style={styles.primaryPillText}>PRIMARY</Text>
            </View>
          ) : null}
        </View>
        <Text style={text.meta}>
          {acc.account_type.replace(/_/g, " ")} · {acc.currency}
        </Text>
      </View>
      <Text style={styles.acctBalance}>
        {formatCurrency(acc.balance, acc.currency)}
      </Text>
    </View>
  );
}

function formatCurrency(amount: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
    }).format(amount);
  } catch {
    return `${currency} ${amount.toFixed(2)}`;
  }
}

const makeStyles = (colors: ColorPalette, _text: TextStyles) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.background },
    scroll: { padding: spacing.xl, paddingBottom: 120 },

    sectionLabel: { marginTop: spacing.lg, marginBottom: spacing.sm },

    card: {
      backgroundColor: colors.surfaceContainer,
      borderRadius: radius.lg,
      padding: spacing.lg,
      gap: spacing.lg,
    },

    field: { gap: spacing.sm },
    lockedField: { gap: spacing.sm },
    lockedRow: {
      backgroundColor: colors.surfaceContainerLow,
      borderRadius: radius.md,
      paddingHorizontal: spacing.md,
      paddingVertical: spacing.md,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
    },
    lockedValue: {
      color: colors.onSurfaceVariant,
      fontSize: 15,
      fontWeight: "600",
    },
    fieldHint: {
      color: colors.onSurfaceVariant,
      fontSize: 10,
      lineHeight: 14,
      marginTop: 2,
    },

    selectBox: {
      backgroundColor: colors.surfaceContainerHigh,
      borderRadius: radius.md,
      paddingHorizontal: spacing.md,
      paddingVertical: spacing.md,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
    },
    selectValue: { color: colors.onSurface, fontSize: 15, fontWeight: "600" },

    saveRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.md,
    },
    saveBtn: {
      backgroundColor: colors.primary,
      paddingHorizontal: spacing.xl,
      paddingVertical: 10,
      borderRadius: radius.md,
    },
    saveBtnText: {
      color: colors.onPrimary,
      fontWeight: "800",
      fontSize: 12,
      letterSpacing: 1.2,
      textTransform: "uppercase",
    },
    statusOk: { color: colors.primary, fontSize: 12, fontWeight: "700" },
    statusErr: { color: colors.error, fontSize: 12, fontWeight: "600" },

    // Appearance picker — 3-up grid of tappable cards
    themeRow: { flexDirection: "row", gap: spacing.sm },
    themeCard: {
      flex: 1,
      gap: 6,
      backgroundColor: colors.surfaceContainerLow,
      borderWidth: 1,
      borderColor: colors.outlineVariant + "55",
      borderRadius: radius.md,
      padding: spacing.md,
      alignItems: "flex-start",
    },
    themeCardSelected: {
      backgroundColor: colors.primary + "1A",
      borderColor: colors.primary + "88",
    },
    themeCardLabel: {
      fontSize: 13,
      fontWeight: "800",
      color: colors.onSurface,
    },
    themeCardDesc: {
      fontSize: 10,
      color: colors.onSurfaceVariant,
      lineHeight: 13,
    },

    acctRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.md,
      paddingVertical: spacing.sm,
    },
    acctTitleRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.sm,
    },
    acctName: { fontSize: 14, fontWeight: "700", color: colors.onSurface },
    primaryPill: {
      borderColor: colors.primary + "66",
      borderWidth: 1,
      paddingHorizontal: 6,
      paddingVertical: 2,
      borderRadius: 4,
    },
    primaryPillText: {
      color: colors.primary,
      fontSize: 8,
      fontWeight: "800",
      letterSpacing: 1.2,
    },
    acctBalance: {
      fontSize: 14,
      fontWeight: "800",
      color: colors.onSurface,
    },

    signOut: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "center",
      gap: spacing.sm,
      marginTop: spacing.xxl,
      paddingVertical: spacing.lg,
      borderRadius: radius.md,
      backgroundColor: colors.error + "1A",
      borderWidth: 1,
      borderColor: colors.error + "33",
    },
    signOutText: {
      color: colors.error,
      fontSize: 15,
      fontWeight: "700",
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
