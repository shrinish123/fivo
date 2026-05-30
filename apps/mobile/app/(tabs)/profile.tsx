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
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import ScreenHeader, { setCachedInitial } from "@/components/ScreenHeader";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

export default function ProfileScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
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
      <ScrollView contentContainerStyle={styles.scroll}>
        <View style={styles.header}>
          <Text style={text.pageTitle}>Profile</Text>
        </View>

        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ marginTop: 60 }} />
        ) : error ? (
          <Text style={styles.errorText}>{error}</Text>
        ) : user ? (
          <>
            <View style={styles.userCard}>
              <View style={styles.avatar}>
                <Text style={styles.avatarInitial}>
                  {(user.first_name?.[0] ?? "?").toUpperCase()}
                </Text>
              </View>
              <View style={{ flex: 1 }}>
                <Text style={styles.userName}>
                  {user.first_name} {user.last_name}
                </Text>
                <Text style={text.meta}>{user.email}</Text>
              </View>
            </View>

            <Text style={[text.label, styles.sectionLabel]}>Edit profile</Text>
            <View style={styles.card}>
              <View style={styles.field}>
                <Text style={text.label}>First name</Text>
                <TextInput
                  value={firstName}
                  onChangeText={setFirstName}
                  style={styles.input}
                  placeholderTextColor={colors.onSurfaceVariant}
                  autoCapitalize="words"
                  maxLength={100}
                />
              </View>
              <View style={styles.field}>
                <Text style={text.label}>Last name</Text>
                <TextInput
                  value={lastName}
                  onChangeText={setLastName}
                  style={styles.input}
                  placeholderTextColor={colors.onSurfaceVariant}
                  autoCapitalize="words"
                  maxLength={100}
                />
              </View>
              <View style={styles.saveRow}>
                <View style={{ flex: 1 }}>
                  {saveStatus ? (
                    <Text style={styles.statusOk}>{saveStatus}</Text>
                  ) : saveError ? (
                    <Text style={styles.statusErr}>{saveError}</Text>
                  ) : null}
                </View>
                <Pressable
                  onPress={onSaveName}
                  disabled={!nameDirty || saving}
                  style={({ pressed }) => [
                    styles.saveBtn,
                    (!nameDirty || saving) && { opacity: 0.4 },
                    pressed && { opacity: 0.8 },
                  ]}
                >
                  <Text style={styles.saveBtnText}>
                    {saving ? "Saving…" : "Save"}
                  </Text>
                </Pressable>
              </View>
            </View>

            <Text style={[text.label, styles.sectionLabel]}>Account</Text>
            <View style={styles.group}>
              <InfoRow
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
            </View>

            <Text style={[text.label, styles.sectionLabel]}>Manage</Text>
            <View style={styles.group}>
              <NavRow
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
            </View>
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
}: {
  icon: ComponentProps<typeof SymbolView>["name"];
  label: string;
  value: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.row}>
      <View style={styles.rowIconWrap}>
        <SymbolView name={icon} tintColor={colors.primary} size={18} />
      </View>
      <Text style={styles.rowLabel}>{label}</Text>
      <View style={{ flex: 1 }} />
      <Text style={styles.rowValue}>{value}</Text>
    </View>
  );
}

function NavRow({
  icon,
  label,
  onPress,
}: {
  icon: ComponentProps<typeof SymbolView>["name"];
  label: string;
  onPress: () => void;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => pressed && { opacity: 0.6 }}
    >
      <View style={styles.row}>
        <View style={styles.rowIconWrap}>
          <SymbolView name={icon} tintColor={colors.primary} size={18} />
        </View>
        <Text style={styles.rowLabel}>{label}</Text>
        <View style={{ flex: 1 }} />
        <SymbolView
          name={{
            ios: "chevron.right",
            android: "chevron_right",
            web: "chevron_right",
          }}
          tintColor={colors.onSurfaceVariant}
          size={14}
        />
      </View>
    </Pressable>
  );
}

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.background },
  scroll: { padding: spacing.xl, paddingBottom: 120 },

  header: { marginBottom: spacing.xl },

  userCard: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.lg,
    padding: spacing.lg,
    marginBottom: spacing.xl,
  },
  avatar: {
    width: 48,
    height: 48,
    borderRadius: radius.pill,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarInitial: {
    color: colors.onPrimary,
    fontSize: 18,
    fontWeight: "800",
  },
  userName: {
    fontSize: 16,
    fontWeight: "700",
    color: colors.onSurface,
  },

  sectionLabel: { marginBottom: spacing.sm, marginTop: spacing.md },

  card: {
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.lg,
    padding: spacing.lg,
    gap: spacing.md,
  },
  field: { gap: spacing.sm },
  input: {
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: 12,
    color: colors.onSurface,
    fontSize: 15,
  },
  saveRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
    marginTop: spacing.sm,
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

  group: {
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radius.md,
    overflow: "hidden",
  },
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.md,
  },
  rowIconWrap: {
    width: 32,
    height: 32,
    borderRadius: radius.sm,
    backgroundColor: colors.primary + "1F",
    alignItems: "center",
    justifyContent: "center",
  },
  rowLabel: {
    fontSize: 14,
    color: colors.onSurface,
    fontWeight: "500",
  },
  rowValue: {
    fontSize: 13,
    color: colors.onSurfaceVariant,
    fontWeight: "600",
  },

  errorText: { color: colors.error, textAlign: "center", marginTop: 60 },
  });
