import { ApiError } from "@fivo/api";
import {
  boldRuns,
  replyBlocks,
  useAgentStore,
  useRefreshStore,
  type AgentMessage,
  type ProposalCard,
  type ToolStep,
} from "@fivo/store";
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
import { Button, Chip, Label, Meta, Panel } from "@/components/ui";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

// The FAB is anchored at `bottom: 30 + safeBottom`, height 64, so it
// protrudes ~32px ABOVE the tab bar's top edge into the tab content
// area. The tab framework already excludes the tab bar from this
// screen's content rect, so all we need to add is enough clearance
// to clear the FAB protrusion — adding the tab bar height on top of
// that double-counts and produces a big empty gap.
const FAB_CLEARANCE = 44;

/**
 * The Assistant tab: a chat with the Fivo agent (the same one as the web
 * app's Agent page, through the shared agent store). It answers from the
 * user's own data with tools, and drafts changes as cards that are saved
 * only when the user taps Save.
 */
export default function AssistantScreen() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const messages = useAgentStore((s) => s.messages);
  const turn = useAgentStore((s) => s.currentTurn);
  const startTurn = useAgentStore((s) => s.startTurn);
  const newSession = useAgentStore((s) => s.newSession);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Composer focus only drives the border colour.
  const [focused, setFocused] = useState(false);

  const scrollRef = useRef<ScrollView | null>(null);
  const contentHeight = useRef(0);
  const insets = useSafeAreaInsets();

  // Open on the latest conversation, unless one is already in the store
  // (a voice note handed over to the agent just before this tab opened).
  useEffect(() => {
    const store = useAgentStore.getState();
    if (store.sessionId || store.currentTurn || store.messages.length > 0) {
      setLoading(false);
      return;
    }
    store
      .loadSessions()
      .then(() => {
        const latest = useAgentStore.getState().sessions[0];
        // A handoff may have started while the list was loading.
        if (latest && !useAgentStore.getState().currentTurn) {
          return useAgentStore.getState().loadSession(latest.id);
        }
      })
      .catch((e) =>
        setError(e instanceof ApiError ? e.message : "Couldn't load chat"),
      )
      .finally(() => setLoading(false));
  }, []);

  // A turn stays in the store after an error (it never got `done`), so
  // "busy" is a turn with no error yet.
  const busy = turn !== null && turn.error === null;
  const canSend = !!input.trim() && !busy && !loading;

  function onSend() {
    const value = input.trim();
    if (!value || busy || loading) return;
    setInput("");
    setError(null);
    void startTurn(value);
    requestAnimationFrame(() =>
      scrollRef.current?.scrollToEnd({ animated: true }),
    );
  }

  function onNewChat() {
    if (busy) return;
    setError(null);
    newSession();
  }

  const empty = messages.length === 0 && !turn;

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
          <View style={styles.titleText}>
            <Text style={text.sectionTitle} numberOfLines={1}>
              Assistant
            </Text>
            <Meta numberOfLines={1} style={{ flexShrink: 1 }}>
              Nothing is saved until you confirm.
            </Meta>
          </View>
          {empty ? null : (
            <Button
              title="New chat"
              size="sm"
              variant="ghost"
              onPress={onNewChat}
              disabled={busy}
              testID="assistant-new-chat"
            />
          )}
        </View>

        <ScrollView
          ref={scrollRef}
          style={{ flex: 1 }}
          contentContainerStyle={styles.scroll}
          keyboardShouldPersistTaps="handled"
          // Follow the conversation as it grows; a card that gets shorter
          // (saved, cancelled) must not move what the user is looking at.
          onContentSizeChange={(_w, height) => {
            if (height > contentHeight.current) {
              scrollRef.current?.scrollToEnd({ animated: false });
            }
            contentHeight.current = height;
          }}
        >
          {loading ? (
            <ActivityIndicator
              color={colors.onSurfaceVariant}
              style={{ marginTop: 80 }}
            />
          ) : empty ? (
            <EmptyState onPick={setInput} />
          ) : (
            <>
              {messages.map((m) => (
                <MessageView key={m.id} message={m} />
              ))}
              {turn ? (
                <AssistantMessage>
                  <TurnBody
                    steps={turn.toolSteps}
                    proposals={turn.proposals}
                    content={turn.text}
                    waiting={busy}
                  />
                  {turn.error ? (
                    <Text style={styles.turnError}>{turn.error.message}</Text>
                  ) : null}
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
            // FAB doesn't sit on top of it.
            { paddingBottom: FAB_CLEARANCE },
          ]}
        >
          <View style={[styles.composer, focused && styles.composerFocused]}>
            <TextInput
              value={input}
              onChangeText={setInput}
              placeholder="Ask about your money, or tell me what to change…"
              placeholderTextColor={colors.onSurfaceMuted}
              style={styles.input}
              multiline
              maxLength={8000}
              editable={!loading}
              onSubmitEditing={onSend}
              onFocus={() => setFocused(true)}
              onBlur={() => setFocused(false)}
              testID="assistant-input"
            />
            <Pressable
              onPress={onSend}
              disabled={!canSend}
              style={({ pressed }) => [
                styles.sendBtn,
                !canSend && { opacity: 0.4 },
                pressed && { opacity: 0.8 },
              ]}
              accessibilityRole="button"
              accessibilityLabel="Send"
              testID="assistant-send"
            >
              {busy ? (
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
  "How much did I spend this month?",
  "What's my biggest expense category?",
  "Log 250 for lunch at Subway",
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

function MessageView({ message }: { message: AgentMessage }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  if (message.role === "user") {
    return (
      <View style={styles.userRow}>
        <View style={styles.userBubble}>
          <Text style={styles.userText}>{message.content}</Text>
        </View>
      </View>
    );
  }
  return (
    <AssistantMessage>
      <TurnBody
        steps={message.toolSteps}
        proposals={message.proposals}
        content={message.content}
        waiting={false}
      />
    </AssistantMessage>
  );
}

// One assistant turn, finished or still streaming: what it looked up,
// the drafts it made, then its reply.
function TurnBody({
  steps,
  proposals,
  content,
  waiting,
}: {
  steps: ToolStep[];
  proposals: ProposalCard[];
  content: string;
  waiting: boolean;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  // A draft's own card says what was drafted, so its step isn't listed.
  const lookups = steps.filter((s) => !s.name.startsWith("propose_"));
  return (
    <View style={styles.turnBody}>
      {lookups.map((step) => (
        <StepLine key={step.toolId} step={step} />
      ))}
      {proposals.map((p) => (
        <DraftCard key={p.proposalId} proposal={p} steps={steps} />
      ))}
      {content ? (
        <ReplyText content={content} streaming={waiting} />
      ) : waiting ? (
        <TypingDots />
      ) : null}
    </View>
  );
}

function StepLine({ step }: { step: ToolStep }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.stepRow}>
      {step.status === "running" ? (
        <ActivityIndicator size="small" color={colors.onSurfaceVariant} />
      ) : (
        <SymbolView
          name={
            step.status === "ok"
              ? { ios: "checkmark", android: "check", web: "check" }
              : {
                  ios: "exclamationmark.triangle",
                  android: "warning",
                  web: "warning",
                }
          }
          tintColor={
            step.status === "ok" ? colors.onSurfaceVariant : colors.error
          }
          size={12}
        />
      )}
      <Meta numberOfLines={2} style={{ flex: 1 }}>
        {step.status === "error"
          ? (step.resultSummary ?? step.stepSummary)
          : step.stepSummary}
      </Meta>
    </View>
  );
}

const KIND_TITLES: Record<string, string> = {
  transaction: "Transaction",
  recurring: "Recurring payment",
  budget: "Budget",
  distribute: "Spread over months",
  audit: "Review",
};

const PAYMENT_LABELS: Record<string, string> = {
  upi: "UPI",
  card: "Card",
  cash: "Cash",
  bank_transfer: "Bank transfer",
  wallet: "Wallet",
};

/** What a draft will do, in the tool's own words: "Drafted transaction:
 * Cafe · expense · 200.00" becomes "Transaction: Cafe · expense · 200.00". */
function draftSummary(proposal: ProposalCard, steps: ToolStep[]): string | null {
  const step = steps.find(
    (s) => s.resultData?.proposal_id === proposal.proposalId,
  );
  const summary = step?.resultSummary?.replace(/^Drafted\s+/i, "");
  return summary ? summary.charAt(0).toUpperCase() + summary.slice(1) : null;
}

/** "2026-12-07T08:12:00+00:00" as "7 Dec 2026", on the device's own day.
 * A date with no time ("2026-12-07") is that calendar day everywhere. */
function shortDate(iso: string): string | null {
  const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  const when = day
    ? new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3]))
    : new Date(iso);
  return Number.isNaN(when.getTime())
    ? null
    : when.toLocaleDateString(undefined, {
        day: "numeric",
        month: "short",
        year: "numeric",
      });
}

const FREQUENCY_LABELS: Record<string, string> = {
  daily: "day",
  weekly: "week",
  monthly: "month",
  yearly: "year",
};

function everyLabel(frequency: unknown, interval: unknown): string | null {
  if (typeof frequency !== "string") return null;
  const unit = FREQUENCY_LABELS[frequency] ?? frequency;
  const n = Number(interval ?? 1);
  return n > 1 ? `Every ${n} ${unit}s` : `Every ${unit}`;
}

function money(value: unknown): string | null {
  const n = Number(value);
  return value != null && value !== "" && Number.isFinite(n)
    ? n.toLocaleString()
    : null;
}

function capitalised(value: unknown): string | null {
  return typeof value === "string" && value
    ? value.charAt(0).toUpperCase() + value.slice(1)
    : null;
}

/** True when saving the draft removes something for good: a transaction
 * delete, or cancelling recurring payments (which deletes their rules). */
function isRemoval(proposal: ProposalCard): boolean {
  const p = proposal.payload as { op?: string; action?: string };
  return p.op === "delete" || (proposal.kind === "audit" && p.op === "cancel");
}

function draftTitle(proposal: ProposalCard): string {
  const p = proposal.payload as { op?: string };
  if (proposal.kind === "audit") {
    return p.op === "cancel"
      ? "Cancel recurring payments"
      : "Pause recurring payments";
  }
  if (proposal.kind === "transaction" && p.op === "delete") {
    return "Delete transaction";
  }
  if (proposal.kind === "distribute" && p.op === "clear") {
    return "Undo spreading";
  }
  return KIND_TITLES[proposal.kind] ?? "Draft";
}

/** What to check before Save: every kind names what it will change. */
function draftRows(proposal: ProposalCard): Array<[string, string]> {
  const p = proposal.payload as Record<string, unknown>;
  const rows: Array<[string, string]> = [];
  const add = (label: string, value: unknown) => {
    if (typeof value === "string" && value.trim()) rows.push([label, value]);
  };
  switch (proposal.kind) {
    case "transaction":
      add("Merchant", p.merchant_name);
      add("Amount", money(p.amount));
      add("Type", capitalised(p.transaction_type));
      add(
        "Date",
        typeof p.occurred_at === "string" ? shortDate(p.occurred_at) : null,
      );
      add(
        "Paid by",
        typeof p.payment_method === "string"
          ? (PAYMENT_LABELS[p.payment_method] ?? p.payment_method)
          : null,
      );
      add("Category", p.category_name);
      break;
    case "recurring":
      add("Merchant", p.merchant_name);
      add("Amount", money(p.amount));
      add("Repeats", everyLabel(p.frequency, p.interval));
      add(
        "Starts",
        typeof p.start_date === "string" ? shortDate(p.start_date) : null,
      );
      add("Category", p.category_name);
      break;
    case "budget":
      add("Category", p.category_name);
      add("Amount", money(p.amount));
      // A change to a budget that exists says what it is now.
      add("Now", money(p.previous_amount));
      add("Period", capitalised(p.period));
      break;
    case "distribute":
      add("Merchant", p.merchant_name);
      add("Total", money(p.total));
      add("Months", p.months != null ? String(p.months) : null);
      add("Per month", money(p.per_month));
      break;
    case "audit":
      // Name every payment the draft touches.
      for (const item of Array.isArray(p.items) ? p.items : []) {
        const it = item as Record<string, unknown>;
        const detail = [money(it.amount), everyLabel(it.frequency, it.interval)]
          .filter(Boolean)
          .join(" · ");
        if (typeof it.merchant === "string") rows.push([it.merchant, detail]);
      }
      break;
  }
  return rows;
}

// A drafted change. Nothing is saved until the user taps Save here.
function DraftCard({
  proposal,
  steps,
}: {
  proposal: ProposalCard;
  steps: ToolStep[];
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const confirm = useAgentStore((s) => s.confirmProposal);
  const cancel = useAgentStore((s) => s.cancelProposal);
  const bump = useRefreshStore((s) => s.bump);

  const rows = draftRows(proposal);
  // Kinds without their own rows are described by the tool's summary.
  const summary = rows.length === 0 ? draftSummary(proposal, steps) : null;
  const removes = isRemoval(proposal);
  const open =
    proposal.status === "proposed" ||
    proposal.status === "committing" ||
    proposal.status === "cancelling";

  async function onSave() {
    await confirm(proposal.proposalId);
    // Other tabs show the saved change the next time they're opened.
    bump();
  }

  return (
    <Panel style={styles.card} testID="assistant-draft-card">
      <View style={styles.cardHeader}>
        <Text style={text.bodySemibold} numberOfLines={1}>
          {draftTitle(proposal)}
        </Text>
        {proposal.status === "committed" ? (
          <Chip>{removes ? "Deleted" : "Saved"}</Chip>
        ) : proposal.status === "cancelled" ? (
          <Chip>Discarded</Chip>
        ) : proposal.status === "expired" ? (
          <Chip>Expired</Chip>
        ) : (
          <Chip>Draft</Chip>
        )}
      </View>
      {summary ? <Text style={styles.cardSummary}>{summary}</Text> : null}
      {rows.map(([label, value], i) => (
        <View key={`${i}-${label}`} style={styles.cardRow}>
          <Meta>{label}</Meta>
          <Text style={styles.cardValue} numberOfLines={1}>
            {value}
          </Text>
        </View>
      ))}
      {proposal.error ? (
        <Text style={styles.turnError}>{proposal.error}</Text>
      ) : null}
      {open ? (
        <View style={styles.cardActions}>
          <Button
            // "Discard", not "Cancel": some drafts are themselves a
            // cancellation (of recurring payments).
            title="Discard"
            size="sm"
            onPress={() => void cancel(proposal.proposalId)}
            loading={proposal.status === "cancelling"}
            disabled={proposal.status !== "proposed"}
            style={{ flex: 1 }}
            testID="assistant-draft-cancel"
          />
          <Button
            title={removes ? "Delete" : "Save"}
            size="sm"
            variant={removes ? "danger" : "primary"}
            onPress={() => void onSave()}
            loading={proposal.status === "committing"}
            disabled={proposal.status !== "proposed"}
            style={{ flex: 1 }}
            testID="assistant-draft-save"
          />
        </View>
      ) : null}
    </Panel>
  );
}

// The reply as paragraphs, bullet lists and headings, with **bold** runs
// (the rules are in @fivo/store's reply-text, shared with the web app).
function ReplyText({ content, streaming }: { content: string; streaming: boolean }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={styles.reply}>
      {replyBlocks(content, streaming).map((block, i) =>
        block.kind === "ul" ? (
          block.items.map((item, j) => (
            <View key={`${i}-${j}`} style={styles.bulletRow}>
              <View style={styles.bulletDot} />
              <Text style={[styles.assistantText, { flex: 1 }]}>
                <Inline value={item} />
              </Text>
            </View>
          ))
        ) : (
          <Text
            key={i}
            style={[styles.assistantText, block.kind === "heading" && { fontWeight: "600" }]}
          >
            <Inline value={block.text} />
          </Text>
        ),
      )}
    </View>
  );
}

function Inline({ value }: { value: string }) {
  return (
    <>
      {boldRuns(value).map((run, i) =>
        run.bold ? (
          <Text key={i} style={{ fontWeight: "600" }}>
            {run.text}
          </Text>
        ) : (
          run.text
        ),
      )}
    </>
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
    alignItems: "center",
    gap: spacing.sm,
    paddingHorizontal: spacing.lg,
    paddingBottom: spacing.md,
    borderBottomColor: colors.outlineVariant,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  titleText: {
    flex: 1,
    minWidth: 0,
    flexDirection: "row",
    alignItems: "baseline",
    gap: spacing.sm,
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

  turnBody: { gap: spacing.sm },
  reply: { gap: 6 },
  bulletRow: { flexDirection: "row", alignItems: "flex-start", gap: spacing.sm },
  bulletDot: {
    width: 4,
    height: 4,
    borderRadius: 2,
    marginTop: 9,
    backgroundColor: colors.onSurfaceVariant,
  },
  stepRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, minHeight: 21 },
  turnError: { color: colors.error, fontSize: 13, lineHeight: 18 },

  card: { padding: spacing.md, gap: spacing.sm },
  cardHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: spacing.sm,
  },
  cardSummary: { ...text.body, fontSize: 14 },
  cardRow: {
    flexDirection: "row",
    alignItems: "baseline",
    justifyContent: "space-between",
    gap: spacing.md,
  },
  cardValue: {
    ...text.body,
    fontSize: 14,
    flexShrink: 1,
    textAlign: "right",
    fontVariant: ["tabular-nums"],
  },
  cardActions: { flexDirection: "row", gap: spacing.sm, marginTop: spacing.xs },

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
