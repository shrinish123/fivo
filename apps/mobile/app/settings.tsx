import {
  ApiError,
  getMe,
  listAccounts,
  logout,
  updateMe,
  type AccountResponse,
  type UserResponse,
} from "@fivo/api";
import { useAgentStore } from "@fivo/store";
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

import { DailyCallPanel } from "@/components/DailyCallPanel";
import { Button, Chip, Meta, Panel, PanelHeader, Row } from "@/components/ui";
import { resetOnboardingCheck } from "@/lib/onboarding-gate";
import {
  radius,
  spacing,
  useTheme,
  type ColorPalette,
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
  const { colors, mode, setMode } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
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
    // The Assistant chat belongs to the user who is leaving.
    useAgentStore.getState().reset();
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
          headerTitleStyle: { fontWeight: "600" },
        }}
      />
      <SafeAreaView style={styles.container} edges={["bottom"]}>
        <ScrollView contentContainerStyle={styles.scroll}>
          {!user ? (
            <ActivityIndicator
              color={colors.onSurfaceVariant}
              style={{ marginTop: 80 }}
            />
          ) : (
            <>
              <Panel>
                <PanelHeader title="Preferences" />
                <Row first>
                  <View style={styles.rowMain}>
                    <Text style={styles.rowTitle}>Preferred currency</Text>
                    <Meta>Locked until multi-currency support ships.</Meta>
                  </View>
                  <View style={styles.rowRight}>
                    <Text style={styles.rowValue}>
                      {user.preferred_currency}
                    </Text>
                    <SymbolView
                      name={{ ios: "lock.fill", android: "lock", web: "lock" }}
                      tintColor={colors.onSurfaceVariant}
                      size={13}
                    />
                  </View>
                </Row>
                <Row onPress={() => setTzPickerOpen(true)}>
                  <View style={styles.rowMain}>
                    <Text style={styles.rowTitle}>Timezone</Text>
                  </View>
                  <View style={styles.rowRight}>
                    <Text style={styles.rowValue} numberOfLines={1}>
                      {timezone}
                    </Text>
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
                </Row>
                <Row>
                  <View style={styles.rowMain}>
                    {status ? (
                      <Text style={styles.statusOk}>{status}</Text>
                    ) : error ? (
                      <Text style={styles.statusErr}>{error}</Text>
                    ) : null}
                  </View>
                  <Button
                    title={saving ? "Saving…" : "Save"}
                    variant="primary"
                    size="sm"
                    onPress={onSave}
                    disabled={!dirty || saving}
                  />
                </Row>
              </Panel>

              <DailyCallPanel user={user} onUserChange={setUser} />

              <Panel>
                <PanelHeader
                  title="Appearance"
                  subtitle="Saved on this device only."
                />
                <View style={styles.panelBody}>
                  <View style={styles.segmented} accessibilityRole="radiogroup">
                    {THEME_OPTIONS.map((opt) => {
                      const selected = mode === opt.value;
                      return (
                        <Pressable
                          key={opt.value}
                          onPress={() => setMode(opt.value)}
                          accessibilityRole="radio"
                          accessibilityState={{ selected }}
                          accessibilityLabel={`${opt.label}: ${opt.description}`}
                          style={({ pressed }) => [
                            styles.segment,
                            selected && styles.segmentSelected,
                            pressed && !selected && { opacity: 0.7 },
                          ]}
                        >
                          <SymbolView
                            name={opt.icon}
                            tintColor={
                              selected
                                ? colors.onSurface
                                : colors.onSurfaceVariant
                            }
                            size={15}
                          />
                          <Text
                            style={[
                              styles.segmentLabel,
                              selected && { color: colors.onSurface },
                            ]}
                            numberOfLines={1}
                          >
                            {opt.label}
                          </Text>
                        </Pressable>
                      );
                    })}
                  </View>
                  <Meta style={{ marginTop: spacing.sm }}>
                    {THEME_OPTIONS.find((o) => o.value === mode)?.description}
                  </Meta>
                </View>
              </Panel>

              <Panel>
                <PanelHeader
                  title="Accounts"
                  subtitle="Money sources Fivo tracks for you."
                />
                {acctError ? (
                  <View style={styles.panelBody}>
                    <Text style={styles.statusErr}>{acctError}</Text>
                  </View>
                ) : accounts == null ? (
                  <View style={styles.panelBody}>
                    <ActivityIndicator color={colors.onSurfaceVariant} />
                  </View>
                ) : accounts.length === 0 ? (
                  <View style={styles.panelBody}>
                    <Meta>No accounts yet.</Meta>
                  </View>
                ) : (
                  accounts.map((a, i) => (
                    <AccountRow key={a.id} acc={a} first={i === 0} />
                  ))
                )}
              </Panel>

              <Button
                title="Sign out of Fivo"
                variant="danger"
                onPress={onSignOut}
                icon={
                  <SymbolView
                    name={{
                      ios: "rectangle.portrait.and.arrow.right",
                      android: "logout",
                      web: "logout",
                    }}
                    tintColor={colors.error}
                    size={16}
                  />
                }
              />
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
              <PanelHeader title="Timezone" />
              <ScrollView style={{ maxHeight: 360 }}>
                {tzOptions.map((tz, i) => {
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
                        i > 0 && styles.pickerRowDivider,
                        pressed && { backgroundColor: colors.surfaceContainerHigh },
                      ]}
                    >
                      <Text
                        style={[
                          styles.pickerRowText,
                          selected && styles.pickerRowTextSelected,
                        ]}
                        numberOfLines={1}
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
    </>
  );
}

function AccountRow({
  acc,
  first,
}: {
  acc: AccountResponse;
  first: boolean;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <Row first={first}>
      <SymbolView
        name={{
          ios: "creditcard",
          android: "account_balance_wallet",
          web: "account_balance_wallet",
        }}
        tintColor={colors.onSurfaceVariant}
        size={18}
      />
      <View style={styles.rowMain}>
        <View style={styles.acctTitleRow}>
          <Text style={styles.rowTitle} numberOfLines={1}>
            {acc.name}
          </Text>
          {acc.is_primary ? <Chip>Primary</Chip> : null}
        </View>
        <Meta numberOfLines={1}>
          {acc.account_type.replace(/_/g, " ")} · {acc.currency}
        </Meta>
      </View>
      <Text style={styles.amount} numberOfLines={1}>
        {formatCurrency(acc.balance, acc.currency)}
      </Text>
    </Row>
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

const makeStyles = (colors: ColorPalette) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.background },
    scroll: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.lg,
      paddingBottom: 120,
      gap: spacing.xl,
    },

    panelBody: { padding: spacing.lg },

    rowMain: { flex: 1, minWidth: 0, gap: 2 },
    rowTitle: {
      fontSize: 15,
      fontWeight: "500",
      color: colors.onSurface,
      flexShrink: 1,
    },
    rowRight: {
      flexDirection: "row",
      alignItems: "center",
      gap: 6,
      maxWidth: "55%",
    },
    rowValue: {
      fontSize: 15,
      color: colors.onSurfaceVariant,
      flexShrink: 1,
    },

    statusOk: { color: colors.primary, fontSize: 13, fontWeight: "500" },
    statusErr: { color: colors.error, fontSize: 13, fontWeight: "500" },

    // Appearance picker — 3-segment control
    segmented: {
      flexDirection: "row",
      gap: 2,
      padding: 2,
      borderRadius: radius.md,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: colors.outlineVariant,
      backgroundColor: colors.surfaceContainerLow,
    },
    segment: {
      flex: 1,
      height: 34,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "center",
      gap: 6,
      borderRadius: radius.sm,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: "transparent",
    },
    segmentSelected: {
      backgroundColor: colors.surfaceContainerHigh,
      borderColor: colors.onSurface,
    },
    segmentLabel: {
      fontSize: 13.5,
      fontWeight: "500",
      color: colors.onSurfaceVariant,
    },

    acctTitleRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.sm,
    },
    amount: {
      fontSize: 15,
      fontWeight: "500",
      color: colors.onSurface,
      fontVariant: ["tabular-nums"],
    },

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
      gap: spacing.md,
      paddingHorizontal: spacing.lg,
      minHeight: 48,
    },
    pickerRowDivider: {
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: colors.outlineVariant,
    },
    pickerRowText: { color: colors.onSurfaceVariant, fontSize: 15, flexShrink: 1 },
    pickerRowTextSelected: { color: colors.onSurface, fontWeight: "500" },
  });
