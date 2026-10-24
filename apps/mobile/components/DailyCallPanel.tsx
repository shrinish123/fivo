import {
  ApiError,
  startVoiceCall,
  updateMe,
  type CallLanguage,
  type UserResponse,
} from "@fivo/api";
import { SymbolView } from "expo-symbols";
import { useMemo, useRef, useState } from "react";
import {
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  View,
} from "react-native";

import { TextField } from "@/components/PasswordInput";
import { Button, Label, Meta, Panel, PanelHeader, Row } from "@/components/ui";
import { radius, spacing, useTheme, type ColorPalette } from "@/lib/theme";

const LANGUAGES: Array<{ value: CallLanguage; label: string }> = [
  { value: "en", label: "English" },
  { value: "hi", label: "Hindi / Hinglish" },
  { value: "mr", label: "Marathi · मराठी" },
  { value: "ta", label: "Tamil · தமிழ்" },
  { value: "bn", label: "Bengali · বাংলা" },
  { value: "te", label: "Telugu · తెలుగు" },
];

// Monday first, matching the API (weekday 0 = Monday; daily_call_days bit 0).
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const EVERY_DAY = 0b1111111;

// Half-hour slots from 6 am to 11:30 pm — a call outside that window
// would only wake people up.
const TIMES = Array.from({ length: 36 }, (_, i) => {
  const minutes = 6 * 60 + i * 30;
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
});

const PICKER_ROW_HEIGHT = 48;

const RETRY_OPTIONS = [
  { value: "15", label: "15 minutes" },
  { value: "30", label: "30 minutes" },
  { value: "60", label: "1 hour" },
];

/** "21:30" → "9:30 pm" */
function timeLabel(value: string): string {
  const [h, m] = value.split(":").map(Number);
  const suffix = h >= 12 ? "pm" : "am";
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${suffix}`;
}

type Picker = "language" | "time" | "reviewDay" | "reviewTime" | "retry" | null;

/**
 * Settings for Fivo's calls; mirrors the web's DailyCallSection. Every
 * call feature is opt-in: the daily check-in (time + days), the weekly
 * review (day + time), and what calls mention. Past calls live on the
 * Calls screen, not here.
 */
export function DailyCallPanel({
  user,
  onUserChange,
}: {
  user: UserResponse;
  onUserChange: (user: UserResponse) => void;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const isDemo = !!user.is_demo;
  const [phone, setPhone] = useState(user.phone_number ?? "");
  const [language, setLanguage] = useState<CallLanguage>(user.call_language ?? "en");
  const [daily, setDaily] = useState(user.daily_call_enabled ?? false);
  const [time, setTime] = useState(user.daily_call_time?.slice(0, 5) ?? "21:00");
  const [days, setDays] = useState(user.daily_call_days ?? EVERY_DAY);
  const [review, setReview] = useState(user.weekly_review_enabled ?? false);
  const [reviewDay, setReviewDay] = useState(user.weekly_review_day ?? 6);
  const [reviewTime, setReviewTime] = useState(user.weekly_review_time?.slice(0, 5) ?? "19:00");
  const [goalUpdates, setGoalUpdates] = useState(user.call_goal_updates ?? true);
  const [budgetAlerts, setBudgetAlerts] = useState(user.call_budget_alerts ?? true);
  const [streaks, setStreaks] = useState(user.streaks_enabled ?? true);
  const [budgetEdits, setBudgetEdits] = useState(user.call_budget_edits ?? false);
  const [stats, setStats] = useState(user.call_stats_enabled ?? false);
  const [retry, setRetry] = useState(user.call_retry_enabled ?? false);
  const [retryMinutes, setRetryMinutes] = useState(user.call_retry_minutes ?? 30);
  const [saving, setSaving] = useState(false);
  const [calling, setCalling] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picker, setPicker] = useState<Picker>(null);

  const hasPhone = !!phone.trim();

  function toggleDay(i: number) {
    const next = days ^ (1 << i);
    if (next !== 0) setDays(next); // at least one day
  }

  async function onSave() {
    setSaving(true);
    setStatus(null);
    setError(null);
    try {
      const updated = await updateMe(
        isDemo
          ? {
              call_goal_updates: goalUpdates,
              call_budget_alerts: budgetAlerts,
              streaks_enabled: streaks,
              call_budget_edits: budgetEdits,
              call_stats_enabled: stats,
            }
          : {
              phone_number: phone.trim() || null,
              call_language: language,
              daily_call_enabled: daily && hasPhone,
              daily_call_time: time,
              daily_call_days: days,
              weekly_review_enabled: review && hasPhone,
              weekly_review_day: reviewDay,
              weekly_review_time: reviewTime,
              call_goal_updates: goalUpdates,
              call_budget_alerts: budgetAlerts,
              streaks_enabled: streaks,
              call_budget_edits: budgetEdits,
              call_stats_enabled: stats,
              call_retry_enabled: retry && hasPhone,
              call_retry_minutes: retryMinutes as 15 | 30 | 60,
            },
      );
      onUserChange(updated);
      setDaily(updated.daily_call_enabled ?? false);
      setReview(updated.weekly_review_enabled ?? false);
      setRetry(updated.call_retry_enabled ?? false);
      setStatus("Saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save call settings");
    } finally {
      setSaving(false);
    }
  }

  async function onCallNow() {
    setCalling(true);
    setStatus(null);
    setError(null);
    try {
      const call = await startVoiceCall();
      if (call.status === "error") setError(call.error ?? "Couldn't place the call");
      else setStatus("Calling you now. Pick up!");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't place the call");
    } finally {
      setCalling(false);
    }
  }

  const languageLabel = LANGUAGES.find((l) => l.value === language)?.label ?? language;

  return (
    <Panel>
      <PanelHeader
        title="Fivo calls"
        subtitle="Everything here is opt-in. Nothing is saved until you say yes on the call."
      />

      {isDemo ? (
        <View style={styles.body} testID="daily-call-demo">
          <Meta>
            Phone calls are off in the demo. Real users choose when Fivo rings them.
          </Meta>
        </View>
      ) : (
        <>
          <View style={styles.body}>
            <View style={{ gap: 6 }}>
              <Label>Phone number</Label>
              <TextField
                value={phone}
                onChangeText={setPhone}
                placeholder="+919876543210"
                keyboardType="phone-pad"
                autoComplete="tel"
                textContentType="telephoneNumber"
                editable={!saving}
                testID="daily-call-phone"
              />
              {!hasPhone ? <Meta>Add your number to turn on the calls below.</Meta> : null}
              <Meta>Calls start in your language; speak another mid-call and Fivo switches.</Meta>
            </View>
          </View>
          <Row onPress={() => setPicker("language")} testID="daily-call-language">
            <Text style={styles.rowTitle}>Language</Text>
            <PickerValue text={languageLabel} />
          </Row>

          <Section title="Daily check-in" body="A one-minute call to log the day's spending.">
            <Switch
              value={daily && hasPhone}
              onValueChange={setDaily}
              disabled={saving || !hasPhone}
              trackColor={{ true: colors.primary, false: colors.surfaceContainerHigh }}
              testID="daily-call-enabled"
              accessibilityLabel="Daily check-in"
            />
          </Section>
          {daily && hasPhone ? (
            <>
              <Row onPress={() => setPicker("time")} testID="daily-call-time">
                <View style={styles.rowMain}>
                  <Text style={styles.rowTitle}>Call time</Text>
                  <Meta>{user.timezone || "UTC"}</Meta>
                </View>
                <PickerValue text={timeLabel(time)} />
              </Row>
              <View style={styles.daysRow} accessibilityLabel="Call days">
                {WEEKDAYS.map((day, i) => {
                  const on = !!(days & (1 << i));
                  return (
                    <Pressable
                      key={day}
                      onPress={() => toggleDay(i)}
                      accessibilityRole="checkbox"
                      accessibilityState={{ checked: on }}
                      accessibilityLabel={day}
                      testID={`daily-call-day-${i}`}
                      style={[styles.dayChip, on && styles.dayChipOn]}
                    >
                      <Text style={[styles.dayText, on && styles.dayTextOn]}>{day.slice(0, 2)}</Text>
                    </Pressable>
                  );
                })}
              </View>
            </>
          ) : null}

          <Section
            title="Weekly review"
            body="A look back at your week and a goal for the next seven days."
          >
            <Switch
              value={review && hasPhone}
              onValueChange={setReview}
              disabled={saving || !hasPhone}
              trackColor={{ true: colors.primary, false: colors.surfaceContainerHigh }}
              testID="weekly-review-enabled"
              accessibilityLabel="Weekly review"
            />
          </Section>
          {review && hasPhone ? (
            <>
              <Row onPress={() => setPicker("reviewDay")} testID="weekly-review-day">
                <Text style={styles.rowTitle}>Day</Text>
                <PickerValue text={WEEKDAYS[reviewDay]} />
              </Row>
              <Row onPress={() => setPicker("reviewTime")} testID="weekly-review-time">
                <Text style={styles.rowTitle}>Time</Text>
                <PickerValue text={timeLabel(reviewTime)} />
              </Row>
            </>
          ) : null}

          <Section
            title="Missed calls"
            body="Ring once more if I don't pick up (never after 11 pm), and catch up on an empty day on the next call."
          >
            <Switch
              value={retry && hasPhone}
              onValueChange={setRetry}
              disabled={saving || !hasPhone}
              trackColor={{ true: colors.primary, false: colors.surfaceContainerHigh }}
              testID="call-retry-enabled"
              accessibilityLabel="Ring again if I miss a call"
            />
          </Section>
          {retry && hasPhone ? (
            <Row onPress={() => setPicker("retry")} testID="call-retry-minutes">
              <Text style={styles.rowTitle}>Ring again after</Text>
              <PickerValue
                text={RETRY_OPTIONS.find((o) => o.value === String(retryMinutes))?.label ?? ""}
              />
            </Row>
          ) : null}
        </>
      )}

      <Section
        title="Streak"
        body="Days in a row you log something, on Home and at the end of a call."
      >
        <Switch
          value={streaks}
          onValueChange={setStreaks}
          disabled={saving}
          trackColor={{ true: colors.primary, false: colors.surfaceContainerHigh }}
          testID="streaks-enabled"
          accessibilityLabel="Streak"
        />
      </Section>

      <Section title="On calls, Fivo mentions" />
      <Row>
        <View style={styles.rowMain}>
          <Text style={styles.rowTitle}>My weekly goal</Text>
          <Meta>How the goal from your weekly review is going.</Meta>
        </View>
        <Switch
          value={goalUpdates}
          onValueChange={setGoalUpdates}
          disabled={saving}
          trackColor={{ true: colors.primary, false: colors.surfaceContainerHigh }}
          testID="call-goal-updates"
        />
      </Row>
      <Row>
        <View style={styles.rowMain}>
          <Text style={styles.rowTitle}>Budget heads-up</Text>
          <Meta>A short warning when a budget is near its limit.</Meta>
        </View>
        <Switch
          value={budgetAlerts}
          onValueChange={setBudgetAlerts}
          disabled={saving}
          trackColor={{ true: colors.primary, false: colors.surfaceContainerHigh }}
          testID="call-budget-alerts"
        />
      </Row>

      <Section title="On calls, Fivo can" />
      <Row>
        <View style={styles.rowMain}>
          <Text style={styles.rowTitle}>Change my budgets</Text>
          <Meta>Say “make my food budget ₹3,000”; saved after your yes.</Meta>
        </View>
        <Switch
          value={budgetEdits}
          onValueChange={setBudgetEdits}
          disabled={saving}
          trackColor={{ true: colors.primary, false: colors.surfaceContainerHigh }}
          testID="call-budget-edits"
        />
      </Row>

      <Section
        title="Call stats"
        body="On Calls: calls picked up, call length, saved per call, days logged."
      >
        <Switch
          value={stats}
          onValueChange={setStats}
          disabled={saving}
          trackColor={{ true: colors.primary, false: colors.surfaceContainerHigh }}
          testID="call-stats-enabled"
          accessibilityLabel="Call stats"
        />
      </Section>

      <View style={styles.footer}>
        {status ? (
          <Text style={styles.statusOk} testID="daily-call-status">
            {status}
          </Text>
        ) : error ? (
          <Text style={styles.statusErr} testID="daily-call-error">
            {error}
          </Text>
        ) : null}
        <View style={styles.actions}>
          {!isDemo ? (
            <Button
              title={calling ? "Calling…" : "Call me now"}
              onPress={onCallNow}
              disabled={calling || saving || !user.phone_number}
              style={{ flex: 1 }}
              testID="daily-call-now"
            />
          ) : null}
          <Button
            title={saving ? "Saving…" : "Save"}
            variant="primary"
            onPress={onSave}
            disabled={saving}
            style={{ flex: 1 }}
            testID="daily-call-save"
          />
        </View>
      </View>

      <OptionSheet
        title="Language"
        visible={picker === "language"}
        options={LANGUAGES}
        selected={language}
        onSelect={(v) => setLanguage(v as CallLanguage)}
        onClose={() => setPicker(null)}
      />
      <OptionSheet
        title="Call time"
        visible={picker === "time"}
        options={TIMES.map((t) => ({ value: t, label: timeLabel(t) }))}
        selected={time}
        onSelect={setTime}
        onClose={() => setPicker(null)}
      />
      <OptionSheet
        title="Review day"
        visible={picker === "reviewDay"}
        options={WEEKDAYS.map((d, i) => ({ value: String(i), label: d }))}
        selected={String(reviewDay)}
        onSelect={(v) => setReviewDay(Number(v))}
        onClose={() => setPicker(null)}
      />
      <OptionSheet
        title="Ring again after"
        visible={picker === "retry"}
        options={RETRY_OPTIONS}
        selected={String(retryMinutes)}
        onSelect={(v) => setRetryMinutes(Number(v))}
        onClose={() => setPicker(null)}
      />
      <OptionSheet
        title="Review time"
        visible={picker === "reviewTime"}
        options={TIMES.map((t) => ({ value: t, label: timeLabel(t) }))}
        selected={reviewTime}
        onSelect={setReviewTime}
        onClose={() => setPicker(null)}
      />
    </Panel>
  );
}

function Section({
  title,
  body,
  children,
}: {
  title: string;
  body?: string;
  children?: React.ReactNode;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <View style={styles.section}>
      <View style={styles.rowMain}>
        <Text style={styles.sectionTitle}>{title}</Text>
        {body ? <Meta>{body}</Meta> : null}
      </View>
      {children}
    </View>
  );
}

function PickerValue({ text }: { text: string }) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <View style={styles.rowRight}>
      <Text style={styles.rowValue} numberOfLines={1}>
        {text}
      </Text>
      <SymbolView
        name={{ ios: "chevron.up.chevron.down", android: "unfold_more", web: "unfold_more" }}
        tintColor={colors.onSurfaceVariant}
        size={13}
      />
    </View>
  );
}

function OptionSheet({
  title,
  visible,
  options,
  selected,
  onSelect,
  onClose,
}: {
  title: string;
  visible: boolean;
  options: Array<{ value: string; label: string }>;
  selected: string;
  onSelect: (value: string) => void;
  onClose: () => void;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const scrollRef = useRef<ScrollView>(null);
  // Open on the current choice: the time list is 36 rows, and 9 pm sits
  // far below the fold.
  const selectedIndex = Math.max(0, options.findIndex((o) => o.value === selected));
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <Pressable style={styles.modalBackdrop} onPress={onClose}>
        <Pressable style={styles.pickerSheet}>
          <PanelHeader title={title} />
          <ScrollView
            ref={scrollRef}
            style={{ maxHeight: 360 }}
            onLayout={() =>
              scrollRef.current?.scrollTo({
                y: Math.max(0, (selectedIndex - 2) * PICKER_ROW_HEIGHT),
                animated: false,
              })
            }
          >
            {options.map((opt, i) => {
              const isSelected = opt.value === selected;
              return (
                <Pressable
                  key={opt.value}
                  onPress={() => {
                    onSelect(opt.value);
                    onClose();
                  }}
                  style={({ pressed }) => [
                    styles.pickerRow,
                    i > 0 && styles.pickerRowDivider,
                    pressed && { backgroundColor: colors.surfaceContainerHigh },
                  ]}
                >
                  <Text
                    style={[styles.pickerRowText, isSelected && styles.pickerRowTextSelected]}
                    numberOfLines={1}
                  >
                    {opt.label}
                  </Text>
                  {isSelected ? (
                    <SymbolView
                      name={{ ios: "checkmark", android: "check", web: "check" }}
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
  );
}

const makeStyles = (colors: ColorPalette) =>
  StyleSheet.create({
    body: { padding: spacing.lg },
    section: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.md,
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.lg,
      paddingBottom: spacing.sm,
      borderTopColor: colors.outlineVariant,
      borderTopWidth: StyleSheet.hairlineWidth,
    },
    sectionTitle: { fontSize: 15, fontWeight: "600", color: colors.onSurface },
    daysRow: {
      flexDirection: "row",
      gap: 6,
      paddingHorizontal: spacing.lg,
      paddingBottom: spacing.md,
    },
    dayChip: {
      flex: 1,
      height: 34,
      borderRadius: radius.md,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: colors.outlineVariant,
      alignItems: "center",
      justifyContent: "center",
    },
    dayChipOn: { borderColor: colors.onSurface, backgroundColor: colors.surfaceContainerHigh },
    dayText: { fontSize: 13, fontWeight: "500", color: colors.onSurfaceVariant },
    dayTextOn: { color: colors.onSurface },
    rowMain: { flex: 1, minWidth: 0, gap: 2 },
    rowTitle: { fontSize: 15, fontWeight: "500", color: colors.onSurface, flexShrink: 1 },
    rowRight: {
      flexDirection: "row",
      alignItems: "center",
      gap: 6,
      marginLeft: "auto",
      maxWidth: "60%",
    },
    rowValue: { fontSize: 15, color: colors.onSurfaceVariant, flexShrink: 1 },
    footer: {
      gap: spacing.sm,
      padding: spacing.lg,
      borderTopColor: colors.outlineVariant,
      borderTopWidth: StyleSheet.hairlineWidth,
    },
    actions: { flexDirection: "row", gap: spacing.sm },
    statusOk: { color: colors.primary, fontSize: 13, fontWeight: "500" },
    statusErr: { color: colors.error, fontSize: 13, fontWeight: "500" },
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
      height: PICKER_ROW_HEIGHT,
    },
    pickerRowDivider: {
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: colors.outlineVariant,
    },
    pickerRowText: { color: colors.onSurfaceVariant, fontSize: 15, flexShrink: 1 },
    pickerRowTextSelected: { color: colors.onSurface, fontWeight: "500" },
  });
