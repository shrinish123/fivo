import {
  ApiError,
  getMe,
  updateMe,
  type UserResponse,
} from "@fivo/api";
import { useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useEffect, useMemo, useState, type ComponentProps } from "react";
import {
  ActivityIndicator,
  Keyboard,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { TextField } from "@/components/PasswordInput";
import ScreenHeader, { setCachedInitial } from "@/components/ScreenHeader";
import { Button, Chip, Label, Meta, Panel, PanelHeader, Row } from "@/components/ui";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette } from "@/lib/theme";

export default function ProfileScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const router = useRouter();
  const [user, setUser] = useState<UserResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Local edit buffers — initialized from `user` and committed via Save.
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveStatus, setSaveStatus] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    getMe()
      .then((u) => {
        setUser(u);
        setFirstName(u.first_name);
        setLastName(u.last_name);
        setCachedInitial((u.first_name?.[0] ?? "?").toUpperCase());
      })
      .catch((e) =>
        setError(e instanceof ApiError ? e.message : "Couldn't load profile"),
      )
      .finally(() => setLoading(false));
  }, []);

  async function onSaveName() {
    if (!user) return;
    Keyboard.dismiss();
    setSaving(true);
    setSaveStatus(null);
    setSaveError(null);
    try {
      const updated = await updateMe({
        first_name: firstName.trim(),
        last_name: lastName.trim(),
      });
      setUser(updated);
      setCachedInitial((updated.first_name?.[0] ?? "?").toUpperCase());
      setSaveStatus("Saved");
      setTimeout(() => setSaveStatus(null), 2000);
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.message : "Couldn't save");
    } finally {
      setSaving(false);
    }
  }

  const nameDirty =
    user &&
    (firstName.trim() !== user.first_name ||
      lastName.trim() !== user.last_name) &&
    firstName.trim().length > 0 &&
    lastName.trim().length > 0;

  return (
    <SafeAreaView style={styles.container} edges={["top"]}>
      <ScreenHeader />
      <ScrollView
        contentContainerStyle={styles.scroll}
        keyboardShouldPersistTaps="handled"
      >
        <Text style={text.pageTitle}>Profile</Text>

        {loading ? (
          <ActivityIndicator
            color={colors.onSurfaceVariant}
            style={{ marginTop: 60 }}
          />
        ) : error ? (
          <Text style={styles.errorText}>{error}</Text>
        ) : user ? (
          <>
            <Panel>
              <Row first>
                <View style={styles.avatar}>
                  <Text style={styles.avatarInitial}>
                    {(user.first_name?.[0] ?? "?").toUpperCase()}
                  </Text>
                </View>
                <View style={styles.rowMain}>
                  <Text style={styles.userName} numberOfLines={1}>
                    {user.first_name} {user.last_name}
                  </Text>
                  <Meta numberOfLines={1}>{user.email}</Meta>
                </View>
                <Chip>{user.tier}</Chip>
              </Row>
            </Panel>

            <Panel>
              <PanelHeader title="Edit profile" />
              <View style={styles.form}>
                <View style={styles.field}>
                  <Label>First name</Label>
                  <TextField
                    value={firstName}
                    onChangeText={setFirstName}
                    autoCapitalize="words"
                    maxLength={100}
                  />
                </View>
                <View style={styles.field}>
                  <Label>Last name</Label>
                  <TextField
                    value={lastName}
                    onChangeText={setLastName}
                    autoCapitalize="words"
                    maxLength={100}
                  />
                </View>
                <View style={styles.saveRow}>
                  <View style={{ flex: 1, minWidth: 0 }}>
                    {saveStatus ? (
                      <Text style={styles.statusOk}>{saveStatus}</Text>
                    ) : saveError ? (
                      <Text style={styles.statusErr}>{saveError}</Text>
                    ) : null}
                  </View>
                  <Button
                    title={saving ? "Saving…" : "Save"}
                    variant="primary"
                    onPress={onSaveName}
                    disabled={!nameDirty || saving}
                  />
                </View>
              </View>
            </Panel>

            <Panel>
              <PanelHeader title="Account" />
              <InfoRow
                first
                icon={{
                  ios: "star.circle",
                  android: "workspace_premium",
                  web: "workspace_premium",
                }}
                label="Tier"
                value={user.tier}
              />
              <InfoRow
                icon={{
                  ios: "calendar",
                  android: "calendar_today",
                  web: "calendar_today",
                }}
                label="Joined"
                value={formatJoinDate(user.created_at)}
              />
            </Panel>

            <Panel>
              <PanelHeader title="Manage" />
              <NavRow
                first
                icon={{
                  ios: "gearshape",
                  android: "settings",
                  web: "settings",
                }}
                label="Settings"
                onPress={() => router.push("/settings" as never)}
              />
              <NavRow
                icon={{
                  ios: "arrow.triangle.2.circlepath",
                  android: "loop",
                  web: "loop",
                }}
                label="Recurring rules"
                onPress={() => router.push("/(tabs)/recurring" as never)}
              />
              <NavRow
                icon={{
                  ios: "building.columns",
                  android: "account_balance",
                  web: "account_balance",
                }}
                label="Loans & cards"
                onPress={() => router.push("/loans" as never)}
              />
              <NavRow
                icon={{ ios: "phone", android: "call", web: "call" }}
                label="Calls"
                onPress={() => router.push("/calls" as never)}
              />
            </Panel>
          </>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
}

function formatJoinDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return iso.slice(0, 10);
  }
}

function InfoRow({
  icon,
  label,
  value,
  first = false,
}: {
  icon: ComponentProps<typeof SymbolView>["name"];
  label: string;
  value: string;
  first?: boolean;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <Row first={first}>
      <SymbolView name={icon} tintColor={colors.onSurfaceVariant} size={18} />
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={styles.rowValue} numberOfLines={1}>
        {value}
      </Text>
    </Row>
  );
}

function NavRow({
  icon,
  label,
  onPress,
  first = false,
}: {
  icon: ComponentProps<typeof SymbolView>["name"];
  label: string;
  onPress: () => void;
  first?: boolean;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <Row first={first} onPress={onPress}>
      <SymbolView name={icon} tintColor={colors.onSurfaceVariant} size={18} />
      <Text style={styles.rowLabel}>{label}</Text>
      <SymbolView
        name={{
          ios: "chevron.right",
          android: "chevron_right",
          web: "chevron_right",
        }}
        tintColor={colors.onSurfaceVariant}
        size={13}
      />
    </Row>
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

    avatar: {
      width: 40,
      height: 40,
      borderRadius: radius.pill,
      backgroundColor: colors.primaryContainer,
      alignItems: "center",
      justifyContent: "center",
    },
    avatarInitial: {
      color: colors.onPrimaryContainer,
      fontSize: 15,
      fontWeight: "600",
    },
    rowMain: { flex: 1, minWidth: 0, gap: 2 },
    userName: {
      fontSize: 15,
      fontWeight: "500",
      color: colors.onSurface,
    },

    form: { padding: spacing.lg, gap: spacing.lg },
    field: { gap: 6 },
    saveRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.md,
    },
    statusOk: { color: colors.primary, fontSize: 13, fontWeight: "500" },
    statusErr: { color: colors.error, fontSize: 13, fontWeight: "500" },

    rowLabel: {
      flex: 1,
      fontSize: 15,
      color: colors.onSurface,
      fontWeight: "500",
    },
    rowValue: {
      fontSize: 15,
      color: colors.onSurfaceVariant,
      flexShrink: 1,
    },

    errorText: { color: colors.error, textAlign: "center", marginTop: 60 },
  });
