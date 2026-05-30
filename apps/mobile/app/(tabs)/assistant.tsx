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
import { useEffect, useMemo, useRef, useState } from "react";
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
        <View style={styles.titleWrap}>
          <Text style={text.pageTitle}>Assistant</Text>
          <Text style={[text.meta, { marginTop: 4 }]}>
            Ask anything about your money.
          </Text>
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
              color={colors.primary}
              style={{ marginTop: 80 }}
            />
          ) : messages.length === 0 && !draft ? (
            <EmptyState />
          ) : (
            <>
              {messages.map((m) => (
                <MessageBubble key={m.id} message={m} />
              ))}
              {draft ? (
                <View style={[styles.bubbleWrap, styles.bubbleWrapAssistant]}>
                  <View
                    style={[styles.bubble, styles.bubbleAssistant]}
                  >
                    {draft.content ? (
                      <Text style={styles.bubbleTextAssistant}>
                        {draft.content}
                      </Text>
                    ) : (
                      <TypingDots />
                    )}
                  </View>
                </View>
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
          <TextInput
            value={input}
            onChangeText={setInput}
            placeholder="Ask about your money…"
            placeholderTextColor={colors.outline}
            style={styles.input}
            multiline
            maxLength={8000}
            editable={!loading}
            onSubmitEditing={onSend}
          />
          <Pressable
            onPress={onSend}
            disabled={!input.trim() || sending || !sessionId}
            style={({ pressed }) => [
              styles.sendBtn,
              (!input.trim() || sending || !sessionId) && { opacity: 0.4 },
              pressed && { opacity: 0.8 },
            ]}
            accessibilityLabel="Send"
          >
            {sending ? (
              <ActivityIndicator color={colors.onPrimary} size="small" />
            ) : (
              <SymbolView
                name={{
                  ios: "arrow.up",
                  android: "arrow_upward",
                  web: "arrow_upward",
                }}
                tintColor={colors.onPrimary}
                size={18}
              />
            )}
          </Pressable>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

function EmptyState() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.empty}>
      <View style={styles.emptyIconWrap}>
        <SymbolView
          name={{
            ios: "sparkles",
            android: "auto_awesome",
            web: "auto_awesome",
          }}
          tintColor={colors.primary}
          size={32}
        />
      </View>
      <Text style={styles.emptyTitle}>Ready when you are</Text>
      <Text style={styles.emptyBody}>
        Try "How much did I spend on coffee last month?" or "What's my biggest
        expense category?"
      </Text>
    </View>
  );
}

function MessageBubble({ message }: { message: ChatMessageResponse }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const isUser = message.role === "user";
  return (
    <View
      style={[
        styles.bubbleWrap,
        isUser ? styles.bubbleWrapUser : styles.bubbleWrapAssistant,
      ]}
    >
      <View
        style={[
          styles.bubble,
          isUser ? styles.bubbleUser : styles.bubbleAssistant,
        ]}
      >
        <Text
          style={isUser ? styles.bubbleTextUser : styles.bubbleTextAssistant}
        >
          {message.content}
        </Text>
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
  titleWrap: { paddingHorizontal: spacing.xl, paddingBottom: spacing.md },
  scroll: { padding: spacing.xl, paddingBottom: 40, gap: spacing.md },

  empty: {
    marginTop: spacing.xxl,
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radius.lg,
    padding: spacing.xl,
    alignItems: "center",
    gap: spacing.sm,
  },
  emptyIconWrap: {
    width: 64,
    height: 64,
    borderRadius: radius.pill,
    backgroundColor: colors.primary + "1F",
    alignItems: "center",
    justifyContent: "center",
  },
  emptyTitle: {
    fontSize: 16,
    fontWeight: "800",
    color: colors.onSurface,
  },
  emptyBody: {
    ...text.meta,
    textAlign: "center",
    lineHeight: 18,
    maxWidth: 320,
  },

  bubbleWrap: { flexDirection: "row" },
  bubbleWrapUser: { justifyContent: "flex-end" },
  bubbleWrapAssistant: { justifyContent: "flex-start" },
  bubble: {
    maxWidth: "85%",
    paddingHorizontal: spacing.md,
    paddingVertical: 10,
    borderRadius: radius.lg,
  },
  bubbleUser: {
    backgroundColor: colors.primary,
    borderTopRightRadius: 4,
  },
  bubbleAssistant: {
    backgroundColor: colors.surfaceContainerLow,
    borderTopLeftRadius: 4,
  },
  bubbleTextUser: {
    color: colors.onPrimary,
    fontSize: 14,
    lineHeight: 19,
  },
  bubbleTextAssistant: {
    color: colors.onSurface,
    fontSize: 14,
    lineHeight: 19,
  },

  dotsRow: { flexDirection: "row", gap: 4 },
  dot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: colors.onSurfaceVariant,
  },

  inputRow: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: spacing.sm,
    paddingHorizontal: spacing.md,
    paddingTop: spacing.md,
    // paddingBottom set inline using safe-area + tab-bar + FAB clearance.
    backgroundColor: colors.background,
    borderTopColor: colors.surfaceContainer,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  input: {
    flex: 1,
    maxHeight: 120,
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radius.lg,
    paddingHorizontal: spacing.md,
    paddingVertical: 10,
    color: colors.onSurface,
    fontSize: 15,
  },
  sendBtn: {
    width: 44,
    height: 44,
    borderRadius: radius.pill,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
  },

  errorText: {
    color: colors.error,
    textAlign: "center",
    marginTop: spacing.md,
    fontSize: 12,
  },
  });
