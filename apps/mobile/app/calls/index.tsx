import {
  ApiError,
  getCallStats,
  getMe,
  listVoiceCalls,
  type CallStatsResponse,
  type VoiceCallResponse,
} from "@fivo/api";
import { Stack, useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { Button, Chip, Meta, Panel, PanelHeader, Row } from "@/components/ui";
import {
  callHref,
  callLabel,
  callStatusLabel,
  callWhen,
  formatCallAmount,
  formatDuration,
  isCallFailed,
} from "@/lib/calls";
import { spacing, useTheme, type ColorPalette } from "@/lib/theme";

/** Every check-in call, newest first. Tap one for its transcript. */
export default function CallsScreen() {
  const router = useRouter();
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [calls, setCalls] = useState<VoiceCallResponse[] | null>(null);
  const [currency, setCurrency] = useState("INR");
  // Settings → Call stats (opt-in).
  const [stats, setStats] = useState<CallStatsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      setCalls(await listVoiceCalls());
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load calls");
    }
  }, []);

  useEffect(() => {
    void load();
    getMe()
      .then((u) => {
        setCurrency(u.preferred_currency || "INR");
        if (u.call_stats_enabled) return getCallStats().then(setStats);
      })
      .catch(() => {});
  }, [load]);

  async function onRefresh() {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  }

  return (
    <>
      <Stack.Screen
        options={{
          title: "Calls",
          headerStyle: { backgroundColor: colors.background },
          headerTintColor: colors.onSurface,
          headerTitleStyle: { fontWeight: "600" },
        }}
      />
      <SafeAreaView style={styles.container} edges={["bottom"]}>
        <ScrollView
          contentContainerStyle={styles.scroll}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={onRefresh}
              tintColor={colors.onSurfaceVariant}
            />
          }
        >
          <Meta>Every check-in call: what you said and what got saved.</Meta>

          {stats ? <CallStats stats={stats} /> : null}

          {error ? (
            <Text style={styles.error}>{error}</Text>
          ) : calls == null ? (
            <ActivityIndicator color={colors.onSurfaceVariant} style={{ marginTop: 48 }} />
          ) : calls.length === 0 ? (
            <Panel style={styles.empty}>
              <Text style={text.bodySemibold}>No calls yet</Text>
              <Meta style={{ textAlign: "center" }}>
                Add your phone number and Fivo will call you to log the
                day&apos;s spends.
              </Meta>
              <Button
                title="Set up daily call"
                variant="primary"
                onPress={() => router.push("/settings" as never)}
                style={{ marginTop: spacing.sm }}
              />
            </Panel>
          ) : (
            <Panel>
              {calls.map((c, i) => (
                <CallRow
                  key={c.id}
                  call={c}
                  currency={currency}
                  first={i === 0}
                  onPress={() => router.push(callHref(c.id) as never)}
                />
              ))}
            </Panel>
          )}
        </ScrollView>
      </SafeAreaView>
    </>
  );
}

/** The last 30 days in four numbers (web: CallStatsCard). */
function CallStats({ stats }: { stats: CallStatsResponse }) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const tiles = [
    {
      label: "Calls picked up",
      value: stats.answer_rate == null ? "—" : `${Math.round(stats.answer_rate * 100)}%`,
      note: `${stats.answered} of ${stats.calls}`,
    },
    {
      label: "Average call",
      value: stats.avg_seconds == null ? "—" : formatDuration(stats.avg_seconds),
    },
    {
      label: "Saved per call",
      value: stats.items_per_call == null ? "—" : String(stats.items_per_call),
      note: `${stats.items_logged} in all`,
    },
    { label: "Days logged", value: String(stats.days_logged), note: `of ${stats.days}` },
  ];
  return (
    <Panel testID="call-stats">
      <PanelHeader title={`Last ${stats.days} days`} />
      <View style={styles.tiles}>
        {tiles.map((t) => (
          <View key={t.label} style={styles.tile}>
            <Meta>{t.label}</Meta>
            <Text style={styles.tileValue}>{t.value}</Text>
            {t.note ? <Meta>{t.note}</Meta> : null}
          </View>
        ))}
      </View>
    </Panel>
  );
}

function CallRow({
  call,
  currency,
  first,
  onPress,
}: {
  call: VoiceCallResponse;
  currency: string;
  first: boolean;
  onPress: () => void;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const meta = [
    callLabel(call),
    call.duration_seconds ? formatDuration(call.duration_seconds) : null,
    call.expense_count > 0
      ? `${call.expense_count} saved · ${formatCallAmount(call.expense_total, currency)}`
      : null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <Row first={first} onPress={onPress} testID="call-row">
      <View style={styles.rowMain}>
        <Text style={styles.rowTitle} numberOfLines={1}>
          {callWhen(call.created_at)}
        </Text>
        <Meta numberOfLines={1}>{meta}</Meta>
      </View>
      <Chip tone={isCallFailed(call.status) ? "error" : "default"}>
        {callStatusLabel(call.status)}
      </Chip>
      <SymbolView
        name={{ ios: "chevron.right", android: "chevron_right", web: "chevron_right" }}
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
    empty: {
      alignItems: "center",
      gap: spacing.xs,
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.xl,
    },
    rowMain: { flex: 1, minWidth: 0, gap: 2 },
    rowTitle: { fontSize: 15, fontWeight: "500", color: colors.onSurface },
    error: { color: colors.error, fontSize: 13, fontWeight: "500" },
    tiles: { flexDirection: "row", flexWrap: "wrap" },
    tile: {
      width: "50%",
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.md,
      gap: 2,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderColor: colors.outlineVariant,
    },
    tileValue: {
      fontSize: 20,
      fontWeight: "600",
      color: colors.onSurface,
      fontVariant: ["tabular-nums"],
    },
  });
