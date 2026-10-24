import {
  ApiError,
  listVoiceCalls,
  startVoiceCall,
  updateMe,
  type CallLanguage,
  type UserResponse,
  type VoiceCallResponse,
} from "@fivo/api";
import { useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import { useEffect, useMemo, useRef, useState } from "react";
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
import {
  callHref,
  callStatusLabel,
  callTriggerLabel,
  callWhen,
  formatDuration,
} from "@/lib/calls";
import { radius, spacing, useTheme, type ColorPalette } from "@/lib/theme";

const LANGUAGES: Array<{ value: CallLanguage; label: string }> = [
  { value: "en", label: "English" },
  { value: "hi", label: "Hindi / Hinglish" },
];

// Half-hour slots from 6 am to 11:30 pm — a check-in call outside that
// window would only wake people up.
const TIMES = Array.from({ length: 36 }, (_, i) => {
  const minutes = 6 * 60 + i * 30;
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
});

const PICKER_ROW_HEIGHT = 48;

/** "21:30" → "9:30 pm" */
function timeLabel(value: string): string {
  const [h, m] = value.split(":").map(Number);
  const suffix = h >= 12 ? "pm" : "am";
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${suffix}`;
}

/**
 * Settings panel for the Bolna daily check-in call: phone, language,
 * time, on/off, a "Call me now" test button and the last few calls.
 * Mirrors the web's DailyCallSection.
 */
export function DailyCallPanel({
  user,
  onUserChange,
}: {
  user: UserResponse;
  onUserChange: (user: UserResponse) => void;
}) {
  const router = useRouter();
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [phone, setPhone] = useState(user.phone_number ?? "");
  const [language, setLanguage] = useState<CallLanguage>(user.call_language ?? "en");
  const [time, setTime] = useState(user.daily_call_time?.slice(0, 5) ?? "21:00");
  const [enabled, setEnabled] = useState(user.daily_call_enabled ?? false);
  const [saving, setSaving] = useState(false);
  const [calling, setCalling] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [calls, setCalls] = useState<VoiceCallResponse[] | null>(null);
  const [picker, setPicker] = useState<"language" | "time" | null>(null);

  async function refreshCalls() {
    try {
      setCalls(await listVoiceCalls());
    } catch {
      setCalls([]);
    }
  }

  useEffect(() => {
    void refreshCalls();
  }, []);

  const trimmed = phone.trim();
  const dirty =
    trimmed !== (user.phone_number ?? "") ||
    language !== (user.call_language ?? "en") ||
    time !== (user.daily_call_time?.slice(0, 5) ?? "21:00") ||
    (enabled && !!trimmed) !== (user.daily_call_enabled ?? false);

  async function onSave() {
    setSaving(true);
    setStatus(null);
    setError(null);
    try {
      const updated = await updateMe({
        phone_number: trimmed || null,
        call_language: language,
        daily_call_time: time,
        daily_call_enabled: enabled && !!trimmed,
      });
      onUserChange(updated);
      setEnabled(updated.daily_call_enabled ?? false);
      setStatus(
        updated.daily_call_enabled
          ? `Fivo will call you every day at ${timeLabel(time)}.`
          : "Saved.",
      );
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
      if (call.status === "error") {
        setError(call.error ?? "Couldn't place the call");
      } else {
        setStatus("Calling you now. Pick up!");
      }
      await refreshCalls();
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
        title="Daily check-in call"
        subtitle="Fivo calls you once a day to log what you spent. Nothing is saved until you say yes."
      />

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
        </View>
      </View>

      <Row onPress={() => setPicker("language")} testID="daily-call-language">
        <Text style={styles.rowTitle}>Language</Text>
        <PickerValue text={languageLabel} />
      </Row>
      <Row onPress={() => setPicker("time")} testID="daily-call-time">
        <View style={styles.rowMain}>
          <Text style={styles.rowTitle}>Call time</Text>
          <Meta>{user.timezone || "UTC"}</Meta>
        </View>
        <PickerValue text={timeLabel(time)} />
      </Row>
      <Row>
        <View style={styles.rowMain}>
          <Text style={styles.rowTitle}>Call me every day</Text>
          {!trimmed ? <Meta>Add a phone number first.</Meta> : null}
        </View>
        <Switch
          value={enabled && !!trimmed}
          onValueChange={setEnabled}
          disabled={saving || !trimmed}
          trackColor={{ true: colors.primary, false: colors.surfaceContainerHigh }}
          testID="daily-call-enabled"
        />
      </Row>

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
          <Button
            title={calling ? "Calling…" : "Call me now"}
            onPress={onCallNow}
            disabled={calling || saving || !user.phone_number}
            style={{ flex: 1 }}
            testID="daily-call-now"
          />
          <Button
            title={saving ? "Saving…" : "Save"}
            variant="primary"
            onPress={onSave}
            disabled={saving || !dirty}
            style={{ flex: 1 }}
            testID="daily-call-save"
          />
        </View>
      </View>

      {calls && calls.length > 0 ? (
        <>
          <View style={styles.recentHeader}>
            <Label>Recent calls</Label>
            <Pressable onPress={() => router.push("/calls" as never)} hitSlop={8}>
              <Text style={styles.link}>All calls</Text>
            </Pressable>
          </View>
          {calls.slice(0, 3).map((c) => (
            <Row
              key={c.id}
              onPress={() => router.push(callHref(c.id) as never)}
              testID="daily-call-row"
            >
              <View style={styles.rowMain}>
                <Text style={styles.rowTitle} numberOfLines={1}>
                  {callWhen(c.created_at)}
                </Text>
                <Meta numberOfLines={1}>
                  {[
                    callTriggerLabel(c.trigger),
                    callStatusLabel(c.status),
                    c.duration_seconds ? formatDuration(c.duration_seconds) : null,
                    c.expense_count > 0 ? `${c.expense_count} saved` : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </Meta>
              </View>
              <SymbolView
                name={{ ios: "chevron.right", android: "chevron_right", web: "chevron_right" }}
                tintColor={colors.onSurfaceVariant}
                size={13}
              />
            </Row>
          ))}
        </>
      ) : null}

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
    </Panel>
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
    recentHeader: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.md,
      paddingBottom: spacing.xs,
      borderTopColor: colors.outlineVariant,
      borderTopWidth: StyleSheet.hairlineWidth,
    },
    link: { fontSize: 13.5, fontWeight: "500", color: colors.onSurface },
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
