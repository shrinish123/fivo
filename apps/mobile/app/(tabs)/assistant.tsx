import {
  ApiError,
  createChatSession,
  listChatMessages,
  listChatSessions,
  postChatMessage,
  streamAssistantReply,
  type ChatMessageResponse,
} from "@fivo/api";
import { useRefreshStore } from "@fivo/store";
import { SymbolView } from "expo-symbols";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView, useSafeAreaInsets } from "react-native-safe-area-context";

import ScreenHeader from "@/components/ScreenHeader";
import { Label, Meta } from "@/components/ui";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

// The FAB is anchored at `bottom: 30 + safeBottom`, height 64, so it
// protrudes ~32px ABOVE the tab bar's top edge into the tab content
// area. The tab framework already excludes the tab bar from this
// screen's content rect, so all we need to add is enough clearance
// to clear the FAB protrusion — adding the tab bar height on top of
// that double-counts and produces a big empty gap.
const FAB_CLEARANCE = 44;

// Local shape for the streaming-in-progress assistant message. We keep
// it separate from the server-side ChatMessageResponse so partial deltas
// don't try to satisfy the full schema (e.g. no id yet).
interface DraftAssistant {
  content: string;
}

export default function AssistantScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageResponse[]>([]);
  const [draft, setDraft] = useState<DraftAssistant | null>(null);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  // Composer focus only drives the border colour.
  const [focused, setFocused] = useState(false);
  const refreshTick = useRefreshStore((s) => s.tick);

  const scrollRef = useRef<ScrollView | null>(null);
  // AbortController for the in-flight stream so we can cancel cleanly if
  // the user navigates away mid-stream.
  const streamAbortRef = useRef<AbortController | null>(null);
  const insets = useSafeAreaInsets();

  useEffect(() => {
    bootstrap()
      .catch((e) =>
        setError(e instanceof ApiError ? e.message : "Couldn't load chat"),
      )
      .finally(() => setLoading(false));
    return () => {
      streamAbortRef.current?.abort();
    };
    // refreshTick re-runs bootstrap if other screens hint at server-side
    // data changes (e.g. a transaction created via voice could be relevant
    // context for the assistant — we re-fetch session list).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshTick]);

  async function bootstrap() {
    const sessions = await listChatSessions();
    let sid: string;
    if (sessions.length === 0) {
      const created = await createChatSession(null);
      sid = created.id;
    } else {
      // Sessions come back ordered by updated_at desc; use the freshest one.
      sid = sessions[0].id;
    }
    setSessionId(sid);
    const list = await listChatMessages(sid);
    setMessages(list.messages);
    requestAnimationFrame(() =>
      scrollRef.current?.scrollToEnd({ animated: false }),
    );
  }

  async function onSend() {
    const text = input.trim();
    if (!text || !sessionId || sending) return;
    setInput("");
    setError(null);
    setSending(true);

    // Optimistic user bubble — server will mirror this back when we re-fetch.
    const optimisticUser: ChatMessageResponse = {
      id: `local-${Date.now()}`,
      session_id: sessionId,
      role: "user",
      content: text,
      visualization_data: null,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setDraft({ content: "" });
    requestAnimationFrame(() =>
      scrollRef.current?.scrollToEnd({ animated: true }),
    );

    try {
      await postChatMessage(sessionId, text);

      // Now stream the assistant reply. Deltas accumulate into `draft`;
      // when the stream completes we refetch the server's authoritative
      // message list (which will include the persisted assistant row).
      const controller = new AbortController();
      streamAbortRef.current = controller;
      await streamAssistantReply(sessionId, {
        signal: controller.signal,
        onDelta: (chunk) => {
          setDraft((d) => ({ content: (d?.content ?? "") + chunk }));
          scrollRef.current?.scrollToEnd({ animated: false });
        },
        onDone: async () => {
          setDraft(null);
          const list = await listChatMessages(sessionId);
          setMessages(list.messages);
          requestAnimationFrame(() =>
            scrollRef.current?.scrollToEnd({ animated: true }),
          );
        },
        onError: (msg) => setError(msg),
      });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't send");
      setDraft(null);
    } finally {
      setSending(false);
      streamAbortRef.current = null;
    }
  }

  // On iOS the input row is lifted with explicit padding from the
  // KeyboardAvoidingView. On Android the system already resizes the
  // window when the soft keyboard appears, so we set behavior to
  // "height" — without it the input snaps in place but the chat
  // doesn't scroll up. The tab bar exclusion already gives us margin
  // off the bottom; FAB_CLEARANCE is all we need on top of that to
  // sit above where the FAB protrudes into the content area.
  const bottomClearance = FAB_CLEARANCE;

  const canSend = !!input.trim() && !sending && !!sessionId;

  return (
    <SafeAreaView style={styles.container} edges={["top"]}>
      <ScreenHeader />
      <KeyboardAvoidingView
        behavior={Platform.OS === "ios" ? "padding" : "height"}
        style={{ flex: 1 }}
        // The offset must equal anything above the KeyboardAvoidingView
        // that the OS can't see (status bar + ScreenHeader ~52px). Too
        // small → input still gets covered. Too big → input lifts above
        // the keyboard with a gap.
        keyboardVerticalOffset={Platform.OS === "ios" ? insets.top + 52 : 0}
      >
        <View style={styles.titleRow}>
          <Text style={text.sectionTitle} numberOfLines={1}>
            Assistant
          </Text>
          <Meta numberOfLines={1} style={{ flexShrink: 1 }}>
            Ask anything about your money.
          </Meta>
        </View>

        <ScrollView
          ref={scrollRef}
          style={{ flex: 1 }}
          contentContainerStyle={styles.scroll}
          keyboardShouldPersistTaps="handled"
          onContentSizeChange={() =>
            scrollRef.current?.scrollToEnd({ animated: false })
          }
        >
          {loading ? (
            <ActivityIndicator
              color={colors.onSurfaceVariant}
              style={{ marginTop: 80 }}
            />
          ) : messages.length === 0 && !draft ? (
            <EmptyState onPick={setInput} />
          ) : (
            <>
              {messages.map((m) => (
                <MessageBubble key={m.id} message={m} />
              ))}
              {draft ? (
                <AssistantMessage>
                  {draft.content ? (
                    <Text style={styles.assistantText}>{draft.content}</Text>
                  ) : (
                    <TypingDots />
                  )}
                </AssistantMessage>
              ) : null}
            </>
          )}
          {error ? <Text style={styles.errorText}>{error}</Text> : null}
        </ScrollView>

        <View
          style={[
            styles.inputRow,
            // Lift the input row above the voice FAB + tab bar so the
            // FAB doesn't sit on top of it. The FAB protrudes ~32px
            // upward from the tab bar, so we add ~56px of breathing room.
            { paddingBottom: bottomClearance },
          ]}
        >
          <View style={[styles.composer, focused && styles.composerFocused]}>
            <TextInput
              value={input}
              onChangeText={setInput}
              placeholder="Ask about your money…"
              placeholderTextColor={colors.onSurfaceMuted}
              style={styles.input}
              multiline
              maxLength={8000}
              editable={!loading}
              onSubmitEditing={onSend}
              onFocus={() => setFocused(true)}
              onBlur={() => setFocused(false)}
            />
            <Pressable
              onPress={onSend}
              disabled={!canSend}
              style={({ pressed }) => [
                styles.sendBtn,
                !canSend && { opacity: 0.4 },
                pressed && { opacity: 0.8 },
              ]}
              accessibilityLabel="Send"
            >
              {sending ? (
                <ActivityIndicator color={colors.surface} size="small" />
              ) : (
                <SymbolView
                  name={{
                    ios: "arrow.up",
                    android: "arrow_upward",
                    web: "arrow_upward",
                  }}
                  tintColor={colors.surface}
                  size={16}
                />
              )}
            </Pressable>
          </View>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const SUGGESTIONS = [
  "How much did I spend on coffee last month?",
  "What's my biggest expense category?",
];

function EmptyState({ onPick }: { onPick: (prompt: string) => void }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.empty}>
      <Text style={text.bodySemibold}>Ready when you are</Text>
      <Label style={{ marginTop: spacing.md }}>Try asking</Label>
      <View style={styles.suggestions}>
        {SUGGESTIONS.map((s) => (
          <Pressable
            key={s}
            onPress={() => onPick(s)}
            accessibilityRole="button"
            accessibilityLabel={s}
            style={({ pressed }) => [
              styles.suggestion,
              pressed && { backgroundColor: colors.surfaceContainerHigh },
            ]}
          >
            <SymbolView
              name={{
                ios: "text.bubble",
                android: "chat_bubble_outline",
                web: "chat_bubble_outline",
              }}
              tintColor={colors.onSurfaceVariant}
              size={16}
            />
            <Text style={styles.suggestionText} numberOfLines={2}>
              {s}
            </Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}

// Assistant replies render as plain text next to a small muted mark —
// only the user's own messages get a bubble, so the thread reads calmly.
function AssistantMessage({ children }: { children: ReactNode }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.assistantRow}>
      <View style={styles.assistantIcon}>
        <SymbolView
          name={{
            ios: "sparkles",
            android: "auto_awesome",
            web: "auto_awesome",
          }}
          tintColor={colors.onSurfaceVariant}
          size={14}
        />
      </View>
      <View style={styles.assistantBody}>{children}</View>
    </View>
  );
}

function MessageBubble({ message }: { message: ChatMessageResponse }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  if (message.role !== "user") {
    return (
      <AssistantMessage>
        <Text style={styles.assistantText}>{message.content}</Text>
      </AssistantMessage>
    );
  }
  return (
    <View style={styles.userRow}>
      <View style={styles.userBubble}>
        <Text style={styles.userText}>{message.content}</Text>
      </View>
    </View>
  );
}

function TypingDots() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.dotsRow}>
      <View style={styles.dot} />
      <View style={[styles.dot, { opacity: 0.6 }]} />
      <View style={[styles.dot, { opacity: 0.3 }]} />
    </View>
  );
}

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.background },
  titleRow: {
    flexDirection: "row",
    alignItems: "baseline",
    gap: spacing.sm,
    paddingHorizontal: spacing.lg,
    paddingBottom: spacing.md,
    borderBottomColor: colors.outlineVariant,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  scroll: {
    paddingHorizontal: spacing.lg,
    paddingTop: spacing.lg,
    paddingBottom: 40,
    gap: spacing.lg,
  },

  empty: { marginTop: spacing.xl },
  suggestions: { marginTop: spacing.sm, gap: spacing.sm },
  suggestion: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    minHeight: 44,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.outlineVariant,
    backgroundColor: colors.surfaceContainer,
  },
  suggestionText: { ...text.body, fontSize: 14, flex: 1 },

  userRow: { flexDirection: "row", justifyContent: "flex-end" },
  userBubble: {
    maxWidth: "85%",
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    borderRadius: radius.lg,
    backgroundColor: colors.onSurface,
  },
  userText: { fontSize: 15, lineHeight: 21, color: colors.surface },

  assistantRow: { flexDirection: "row", alignItems: "flex-start", gap: spacing.sm },
  assistantIcon: {
    width: 20,
    height: 21,
    alignItems: "center",
    justifyContent: "center",
  },
  assistantBody: { flex: 1, minWidth: 0, justifyContent: "center", minHeight: 21 },
  assistantText: { fontSize: 15, lineHeight: 21, color: colors.onSurface },

  dotsRow: { flexDirection: "row", gap: 4, alignItems: "center" },
  dot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: colors.onSurfaceVariant,
  },

  inputRow: {
    paddingHorizontal: spacing.lg,
    paddingTop: spacing.md,
    // paddingBottom set inline using safe-area + tab-bar + FAB clearance.
    backgroundColor: colors.background,
    borderTopColor: colors.outlineVariant,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  composer: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: spacing.sm,
    minHeight: 44,
    paddingLeft: spacing.md,
    paddingRight: 4,
    paddingVertical: 3,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.outlineVariant,
    backgroundColor: colors.surfaceContainer,
  },
  composerFocused: { borderColor: colors.outline },
  input: {
    flex: 1,
    minHeight: 36,
    maxHeight: 120,
    paddingTop: 8,
    paddingBottom: 8,
    paddingHorizontal: 0,
    color: colors.onSurface,
    fontSize: 15,
  },
  sendBtn: {
    width: 36,
    height: 36,
    borderRadius: radius.sm,
    backgroundColor: colors.onSurface,
    alignItems: "center",
    justifyContent: "center",
  },

  errorText: {
    color: colors.error,
    textAlign: "center",
    marginTop: spacing.md,
    fontSize: 13,
  },
  });
