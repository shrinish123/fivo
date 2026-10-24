import {
  ApiError,
  getMe,
  getVoiceCall,
  type VoiceCallDetailResponse,
} from "@fivo/api";
import { useAudioPlayer, useAudioPlayerStatus } from "expo-audio";
import { Stack, useLocalSearchParams } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { Label, Meta, Panel, PanelHeader, Row } from "@/components/ui";
import {
  CALL_LANGUAGE_LABEL,
  callStatusLabel,
  callTriggerLabel,
  callWhen,
  formatCallAmount,
  formatDuration,
  isCallFailed,
} from "@/lib/calls";
import { radius, spacing, useTheme, type ColorPalette } from "@/lib/theme";

/** One call: the recording, what got saved, and the full transcript. */
export default function CallDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [call, setCall] = useState<VoiceCallDetailResponse | null>(null);
  const [currency, setCurrency] = useState("INR");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    getVoiceCall(id)
      .then(setCall)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load the call"));
    getMe()
      .then((u) => setCurrency(u.preferred_currency || "INR"))
      .catch(() => {});
  }, [id]);

  const failed = call ? isCallFailed(call.status) : false;

  return (
    <>
      <Stack.Screen
        options={{
          title: "Call",
          headerStyle: { backgroundColor: colors.background },
          headerTintColor: colors.onSurface,
          headerTitleStyle: { fontWeight: "600" },
        }}
      />
      <SafeAreaView style={styles.container} edges={["bottom"]}>
        <ScrollView contentContainerStyle={styles.scroll}>
          {error ? (
            <Text style={styles.error}>{error}</Text>
          ) : !call ? (
            <ActivityIndicator color={colors.onSurfaceVariant} style={{ marginTop: 48 }} />
          ) : (
            <>
              <Panel>
                <PanelHeader
                  title={callWhen(call.created_at)}
                  subtitle={[
                    callTriggerLabel(call.trigger),
                    call.duration_seconds ? formatDuration(call.duration_seconds) : null,
                    CALL_LANGUAGE_LABEL[call.language] ?? call.language,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                  right={
                    <Text style={[styles.status, failed && { color: colors.error }]}>
                      {callStatusLabel(call.status)}
                    </Text>
                  }
                />
                {call.error ? (
                  <View style={styles.panelBody}>
                    <Text style={styles.error}>{call.error}</Text>
                  </View>
                ) : null}
                {call.recording_url ? <RecordingPlayer url={call.recording_url} /> : null}
              </Panel>

              <Panel>
                <PanelHeader title="Saved on this call" />
                {call.transactions.length === 0 ? (
                  <View style={styles.panelBody}>
                    <Meta>Nothing was saved on this call.</Meta>
                  </View>
                ) : (
                  call.transactions.map((t, i) => (
                    <Row key={t.id} first={i === 0}>
                      <View style={styles.rowMain}>
                        <Text style={styles.rowTitle} numberOfLines={1}>
                          {t.merchant_name}
                        </Text>
                        <Meta numberOfLines={1}>{t.category ?? "Uncategorized"}</Meta>
                      </View>
                      <Text
                        style={[
                          styles.amount,
                          t.transaction_type === "income" && { color: colors.primary },
                        ]}
                      >
                        {t.transaction_type === "income" ? "+" : "−"}
                        {formatCallAmount(t.amount, currency)}
                      </Text>
                    </Row>
                  ))
                )}
              </Panel>

              <View style={{ gap: spacing.sm }}>
                <Label>Transcript</Label>
                {call.transcript.length === 0 ? (
                  <Meta>No transcript for this call yet.</Meta>
                ) : (
                  call.transcript.map((turn, i) => (
                    <View
                      key={i}
                      style={[
                        styles.bubble,
                        turn.role === "user" ? styles.bubbleUser : styles.bubbleAgent,
                      ]}
                    >
                      <Text
                        style={[
                          styles.bubbleText,
                          turn.role === "user" && { color: colors.surface },
                        ]}
                      >
                        {turn.text}
                      </Text>
                    </View>
                  ))
                )}
              </View>
            </>
          )}
        </ScrollView>
      </SafeAreaView>
    </>
  );
}

function RecordingPlayer({ url }: { url: string }) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const player = useAudioPlayer(url);
  const status = useAudioPlayerStatus(player);

  function toggle() {
    if (status.playing) {
      player.pause();
      return;
    }
    if (status.didJustFinish || (status.duration > 0 && status.currentTime >= status.duration)) {
      void player.seekTo(0);
    }
    player.play();
  }

  const elapsed = Math.floor(status.currentTime);
  const total = Math.floor(status.duration);
  return (
    <Pressable
      onPress={toggle}
      accessibilityRole="button"
      accessibilityLabel={status.playing ? "Pause recording" : "Play recording"}
      style={({ pressed }) => [styles.player, pressed && { opacity: 0.8 }]}
    >
      <View style={styles.playButton}>
        <SymbolView
          name={
            status.playing
              ? { ios: "pause.fill", android: "pause", web: "pause" }
              : { ios: "play.fill", android: "play_arrow", web: "play_arrow" }
          }
          tintColor={colors.surface}
          size={14}
        />
      </View>
      <Text style={styles.rowTitle}>Recording</Text>
      <Meta style={{ marginLeft: "auto", fontVariant: ["tabular-nums"] }}>
        {total > 0 ? `${formatClock(elapsed)} / ${formatClock(total)}` : ""}
      </Meta>
    </Pressable>
  );
}

function formatClock(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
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
    status: { fontSize: 13, fontWeight: "500", color: colors.onSurfaceVariant },
    rowMain: { flex: 1, minWidth: 0, gap: 2 },
    rowTitle: { fontSize: 15, fontWeight: "500", color: colors.onSurface },
    amount: {
      fontSize: 15,
      fontWeight: "500",
      color: colors.onSurface,
      fontVariant: ["tabular-nums"],
    },
    error: { color: colors.error, fontSize: 13, fontWeight: "500" },
    player: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.md,
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.md,
    },
    playButton: {
      width: 32,
      height: 32,
      borderRadius: radius.pill,
      backgroundColor: colors.onSurface,
      alignItems: "center",
      justifyContent: "center",
    },
    bubble: {
      maxWidth: "85%",
      borderRadius: radius.lg,
      paddingHorizontal: spacing.md,
      paddingVertical: 6,
    },
    bubbleUser: { alignSelf: "flex-end", backgroundColor: colors.onSurface },
    bubbleAgent: { alignSelf: "flex-start", backgroundColor: colors.surfaceContainerHigh },
    bubbleText: { fontSize: 14, lineHeight: 19, color: colors.onSurface },
  });
