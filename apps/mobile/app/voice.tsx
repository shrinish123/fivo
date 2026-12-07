import {
  ApiError,
  BASE_URL,
  commitVoiceCommand,
  getAccessToken,
  parseVoiceCommand,
  type RecurrenceFrequency,
  type VoiceCommandDraft,
  type VoiceParseResponse,
} from "@fivo/api";
import { useAgentStore, useRefreshStore } from "@fivo/store";
import {
  AudioModule,
  RecordingPresets,
  useAudioRecorder,
  type AudioRecorder,
} from "expo-audio";
import { File } from "expo-file-system";
import {
  cacheDirectory,
  deleteAsync,
  FileSystemUploadType,
  getInfoAsync,
  uploadAsync,
} from "expo-file-system/legacy";
import { useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ComponentProps,
} from "react";
import {
  ActivityIndicator,
  Animated,
  Easing,
  Keyboard,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { FormError } from "@/components/FormError";
import { Button, Chip, Label, Meta, Panel } from "@/components/ui";
import { pickReceiptFile, type PickedFile } from "@/lib/file-picker";
import { useKeyboardHeight } from "@/lib/keyboard";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

type Phase =
  | "permission"
  | "ready"
  | "recording"
  | "uploading"
  | "done"
  | "discarding";

// Three ways to feed a command into the same downstream review flow.
// "file" is rendered in the UI as a disabled "Soon" pill so the
// segment looks intentional rather than half-built.
type InputMode = "voice" | "text" | "file";

interface ResultState {
  transcript: string;
  parsed: VoiceParseResponse;
}

// User-editable draft. Mirrors the server's draft on parse; mutated
// locally; sent to /voice/commit on Save. Frequency/interval/
// logFirstOccurrence only meaningful when isRecurring is true.
interface VoiceDraft {
  merchantName: string;
  amount: string; // input is text; coerced to number on save
  type: "expense" | "income";
  isRecurring: boolean;
  frequency: "daily" | "weekly" | "monthly" | "yearly";
  interval: string; // text → int on save
  logFirstOccurrence: boolean;
}

const FREQUENCIES: VoiceDraft["frequency"][] = [
  "daily",
  "weekly",
  "monthly",
  "yearly",
];

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

/** Advance a YYYY-MM-DD date by one cycle of the given recurrence.
 *  Used when the user unchecks "Log today's first occurrence" — the
 *  rule needs to start firing one cycle from now to avoid double-logging
 *  today. */
function nextCycleIso(frequency: RecurrenceFrequency, interval: number): string {
  const d = new Date();
  switch (frequency) {
    case "daily":
      d.setDate(d.getDate() + interval);
      break;
    case "weekly":
      d.setDate(d.getDate() + 7 * interval);
      break;
    case "monthly":
      d.setMonth(d.getMonth() + interval);
      break;
    case "yearly":
      d.setFullYear(d.getFullYear() + interval);
      break;
  }
  return d.toISOString().slice(0, 10);
}

export default function VoiceModal() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY);
  const [phase, setPhase] = useState<Phase>("ready");
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [state, setState] = useState<ResultState | null>(null);
  const [draft, setDraft] = useState<VoiceDraft | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Input mode for the command. Voice is default — text gives the user
  // a typed alternative for crowded rooms / accuracy-sensitive entries.
  // File is wired into the segment UI as disabled "Soon" for the next
  // iteration so the placement reads as intentional, not accidental.
  const [mode, setMode] = useState<InputMode>("voice");
  const [textInput, setTextInput] = useState("");
  const bumpRefresh = useRefreshStore((s) => s.bump);

  // Ask for mic permission on mount; start recording immediately if
  // granted AND we're in voice mode. In text mode we don't touch the
  // mic — sometimes the OS prompts for permission anyway depending on
  // platform, but at least we don't auto-start a recording the user
  // never asked for.
  useEffect(() => {
    if (mode !== "voice") return;
    (async () => {
      const permission = await AudioModule.requestRecordingPermissionsAsync();
      if (!permission.granted) {
        setPermissionDenied(true);
        setPhase("permission");
        return;
      }
      await startRecording(recorder, setPhase, setError);
    })();
    // Only run this once on mount. Mode-switching is handled in onModeChange.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Switch input mode mid-modal. Voice → Text: cancel any recording so
  // we don't leave the mic hot in the background. Text → Voice: kick
  // off a fresh recording so the modal "just works" again.
  async function onModeChange(next: InputMode) {
    if (next === mode || phase === "uploading" || phase === "done" || saving)
      return;
    setError(null);
    if (mode === "voice" && phase === "recording") {
      // Best-effort stop; the next mode doesn't care about the bytes.
      try {
        await recorder.stop();
      } catch {
        /* ignore */
      }
    }
    setMode(next);
    if (next === "voice") {
      await startRecording(recorder, setPhase, setError);
    } else {
      setPhase("ready");
    }
  }

  // Text-mode submit. Skips the audio file plumbing entirely and POSTs
  // the text straight to the backend. Funnels into the same review
  // form as the voice path so the user experience after the parse is
  // identical.
  async function onSubmitText() {
    const text = textInput.trim();
    if (!text || phase === "uploading") return;
    Keyboard.dismiss();
    setError(null);
    setPhase("uploading");
    try {
      const parsed = await parseVoiceCommand({ transcript: text });
      if (handoffToAgent(parsed)) return;
      setState({ transcript: parsed.transcript, parsed });
      setDraft(buildDraft(parsed));
      // No bumpRefresh here — parse writes nothing. Refresh happens
      // after commit succeeds in onSaveChanges.
      setPhase("done");
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Couldn't understand that. Try rephrasing.";
      setError(msg);
      setPhase("ready");
    }
  }

  // File-mode submit. Picks a file (image or PDF), uploads it to the
  // /voice/command/parse endpoint, funnels into the same review pipeline.
  async function onSubmitFile(file: PickedFile) {
    if (phase === "uploading") return;
    Keyboard.dismiss();
    setError(null);
    setPhase("uploading");
    try {
      const parsed = await uploadFileCommand(file);
      if (handoffToAgent(parsed)) return;
      setState({ transcript: parsed.transcript, parsed });
      setDraft(buildDraft(parsed));
      setPhase("done");
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Couldn't process this file. Try again.";
      setError(msg);
      setPhase("ready");
    }
  }

  async function onStop() {
    if (phase !== "recording") return;
    try {
      setPhase("uploading");
      await recorder.stop();
      // Android's MediaRecorder writes asynchronously — stop() resolves
      // before the final encoded frames hit disk. Poll for a non-empty
      // file (up to ~1s) before continuing; this is what makes the
      // difference between a 0-byte upload and the real audio.
      const uri = recorder.uri;
      if (!uri) {
        setPhase("ready");
        setError("Nothing was recorded. Try again.");
        return;
      }
      const finalUri = await waitForRecordingBytes(uri);
      console.log("[voice] uploading", { uri: finalUri });
      const parsed = await uploadVoiceCommand(finalUri);
      if (handoffToAgent(parsed)) return;
      setState({ transcript: parsed.transcript, parsed });
      setDraft(buildDraft(parsed));
      // No bumpRefresh here — parse writes nothing. Refresh happens
      // after commit succeeds in onSaveChanges.
      setPhase("done");
    } catch (err) {
      console.error("[voice] upload failed", err);
      // Surface the real error string. Without this we collapsed every
      // error into "Voice command failed" which made debugging impossible.
      const msg =
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Voice command failed";
      setError(msg);
      setPhase("ready");
    }
  }

  async function onDiscard() {
    // Parse wrote nothing to the DB, so discard is just a local-state
    // reset. No API call, no orphan cleanup needed.
    close();
  }

  // Build the final draft from local state and POST it to /voice/commit.
  // Server writes the txn (and optional recurring rule) atomically. No
  // PATCH/DELETE dance — the parse phase wrote nothing, so there's
  // nothing to update in place.
  async function onSaveChanges() {
    if (!state || !draft || !state.parsed.draft) {
      close();
      return;
    }
    Keyboard.dismiss();
    setSaving(true);
    setError(null);
    try {
      const amountNum = Number(draft.amount);
      if (!draft.merchantName.trim() || !(amountNum > 0)) {
        setError("Merchant and a positive amount are required.");
        setSaving(false);
        return;
      }

      const intervalNum = parseInt(draft.interval, 10);
      const interval =
        Number.isFinite(intervalNum) && intervalNum > 0 ? intervalNum : 1;

      // Compute recurrence start_date. If the user wants to log today's
      // first occurrence, start = today (server inline-materializes the
      // first txn). Otherwise start = next cycle so the rule kicks in
      // later without double-logging today.
      let recurrence: VoiceCommandDraft["recurrence"] = null;
      if (draft.isRecurring) {
        recurrence = {
          frequency: draft.frequency,
          interval,
          start_date: draft.logFirstOccurrence
            ? todayIso()
            : nextCycleIso(draft.frequency, interval),
        };
      }

      const commitDraft: VoiceCommandDraft = {
        ...state.parsed.draft,
        merchant_name: draft.merchantName.trim(),
        amount: amountNum,
        transaction_type: draft.type,
        recurrence,
      };

      await commitVoiceCommand(commitDraft);
      bumpRefresh();
      close();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save changes");
    } finally {
      setSaving(false);
    }
  }

  // Re-record / discard / start-over. Parse wrote nothing to the DB, so
  // these all collapse to a local-state reset.
  async function onReRecord() {
    setState(null);
    setDraft(null);
    setError(null);
    await startRecording(recorder, setPhase, setError);
  }

  function close() {
    router.back();
  }

  // A note the parser couldn't settle (a question, or a command it wasn't
  // sure of) goes to the agent: open the Assistant tab on the session the
  // server made for it and send the transcript there.
  function handoffToAgent(parsed: VoiceParseResponse): boolean {
    if (parsed.intent !== "agent_handoff") return false;
    const agent = useAgentStore.getState();
    agent.newSession();
    if (parsed.agent_session_id) {
      useAgentStore.setState({ sessionId: parsed.agent_session_id });
    }
    void agent.startTurn(parsed.transcript);
    // Close this sheet, then switch tab. Replacing the sheet with the tabs
    // route would stack a second copy of the whole tab navigator.
    router.back();
    router.navigate("/(tabs)/assistant");
    return true;
  }

  const kbHeight = useKeyboardHeight();

  return (
    // paddingBottom lifts the whole backdrop above the keyboard. The
    // sheet sits at the bottom of the backdrop's content rect, so it
    // rides up with the keyboard automatically.
    <View style={[styles.backdrop, { paddingBottom: kbHeight }]}>
      <Pressable style={styles.dismissArea} onPress={close} />
      <SafeAreaView
        // When the keyboard is up, suppress the bottom safe-area inset
        // — the keyboard's height already includes the home-indicator
        // area, so adding the inset on top of it would double-count.
        edges={kbHeight > 0 ? [] : ["bottom"]}
        style={styles.sheet}
      >
        <View style={styles.handle} />
        <View style={styles.header}>
          <View style={styles.headerText}>
            <Text style={text.sectionTitle} numberOfLines={1}>
              {phase === "recording"
                ? "Listening…"
                : phase === "uploading"
                  ? "Understanding…"
                  : phase === "discarding"
                    ? "Discarding…"
                    : phase === "done"
                      ? state?.parsed.draft?.recurrence
                        ? "Review recurring rule"
                        : state?.parsed.draft
                          ? "Review transaction"
                          : "Got it"
                      : permissionDenied
                        ? "Microphone needed"
                        : mode === "text"
                          ? "Type your command"
                          : "Ready"}
            </Text>
            <Meta numberOfLines={1}>Fivo Active</Meta>
          </View>
          <Pressable
            onPress={close}
            hitSlop={10}
            style={({ pressed }) => [
              styles.closeButton,
              pressed && { backgroundColor: colors.surfaceContainerHigh },
            ]}
            accessibilityLabel="Close voice modal"
          >
            <SymbolView
              name={{ ios: "xmark", android: "close", web: "close" }}
              tintColor={colors.onSurfaceVariant}
              size={16}
            />
          </Pressable>
        </View>

        {/* Mode segment — hide once the user has a result on screen so
            the review form stays the focus. */}
        {phase !== "done" && phase !== "uploading" && phase !== "discarding" ? (
          <ModeSegment mode={mode} onChange={onModeChange} />
        ) : null}

        {phase === "recording" ? <Waveform active /> : null}
        {phase === "uploading" ? (
          <ActivityIndicator
            color={colors.onSurfaceVariant}
            style={{ marginTop: 40 }}
          />
        ) : null}

        {state && draft ? (
          <ReviewForm
            state={state}
            draft={draft}
            setDraft={setDraft}
          />
        ) : phase === "permission" ? (
          <Text style={styles.permissionText}>
            Mic access was denied. Enable it in your phone's Settings → Apps →
            Fivo → Permissions, then reopen this sheet.
          </Text>
        ) : null}

        <FormError message={error} />

        {/* Per-mode input affordance. Only shown when no result yet —
            the review form takes over once phase === "done". */}
        {phase !== "done" && phase !== "uploading" && phase !== "discarding" ? (
          mode === "voice" ? (
            phase === "recording" ? (
              <MicButton
                onPress={onStop}
                icon="stop.fill"
                label="Tap to finish"
              />
            ) : null
          ) : mode === "text" ? (
            <TextEntry
              value={textInput}
              onChange={setTextInput}
              onSubmit={onSubmitText}
            />
          ) : mode === "file" ? (
            <FileEntry
              onPick={async () => {
                setError(null);
                try {
                  const picked = await pickReceiptFile();
                  if (picked) await onSubmitFile(picked);
                } catch (err) {
                  setError(
                    err instanceof Error ? err.message : "Couldn't open file picker",
                  );
                }
              }}
            />
          ) : null
        ) : null}

        {phase === "done" ? (
          <View style={styles.actionsRow}>
            <Button
              title="Discard"
              variant="danger"
              size="sm"
              onPress={onDiscard}
              disabled={saving}
            />
            <Button
              title="Re-record"
              variant="ghost"
              size="sm"
              onPress={onReRecord}
              disabled={saving}
              icon={
                <SymbolView
                  name={{ ios: "mic", android: "mic", web: "mic" }}
                  tintColor={colors.onSurfaceVariant}
                  size={14}
                />
              }
            />
            <View style={{ flex: 1 }} />
            <Button
              title="Save changes"
              variant="primary"
              onPress={onSaveChanges}
              loading={saving}
            />
          </View>
        ) : null}
      </SafeAreaView>
    </View>
  );
}

// -- audio helpers -----------------------------------------------------------

/**
 * Polls the recording file until it shows non-zero bytes. Android's
 * MediaRecorder finalizes the encoded file asynchronously after stop()
 * — reading the URI immediately gives you a 0-byte placeholder. Most
 * of the time the file is ready within 100-300ms; we give it up to 1s
 * before giving up.
 */
async function waitForRecordingBytes(uri: string): Promise<string> {
  const attempts = 10;
  for (let i = 0; i < attempts; i++) {
    const info = await getInfoAsync(uri);
    if (info.exists && info.size > 0) {
      console.log("[voice] source ready after", i * 100, "ms, size=", info.size);
      return uri;
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  // Last check: if it's still 0 bytes the encoder didn't write anything
  // useful. Throw so the user sees the empty-recording error and we
  // don't ship a useless multipart to Groq.
  const info = await getInfoAsync(uri);
  if (!info.exists) throw new Error("Recording file vanished.");
  if (info.size === 0) {
    throw new Error("Recording was empty (0 bytes) after waiting 1s.");
  }
  return uri;
}

async function safeDelete(uri: string): Promise<void> {
  try {
    await deleteAsync(uri, { idempotent: true });
  } catch {
    // Best-effort cleanup; never let it block the user flow.
  }
}

async function startRecording(
  recorder: AudioRecorder,
  setPhase: (p: Phase) => void,
  setError: (e: string | null) => void,
) {
  try {
    await recorder.prepareToRecordAsync();
    recorder.record();
    setPhase("recording");
  } catch (err) {
    setError(
      err instanceof Error ? err.message : "Could not start microphone.",
    );
    setPhase("ready");
  }
}

async function uploadVoiceCommand(uri: string): Promise<VoiceParseResponse> {
  // In Expo Go, expo-audio writes the recording to its own private cache
  // (/data/user/0/host.exp.exponent/cache/Audio/...). Expo-file-system's
  // native uploader can't open that path cross-module and bails with
  // "isn't readable". Fix: copy the file into our own cache dir first
  // (a path expo-file-system DOES have access to), then upload from
  // there. Clean up after either outcome.
  const token = getAccessToken();
  const url = `${BASE_URL}/voice/command/parse`;

  if (!cacheDirectory) {
    throw new Error("FileSystem.cacheDirectory unavailable on this platform.");
  }
  const stableUri = `${cacheDirectory}voice-${Date.now()}.m4a`;

  // File.copy() in SDK 56 returns a Promise. Without awaiting it, the
  // call returns immediately and the destination file doesn't exist yet
  // when we read it back. Awaiting fixes the "0 bytes" / "exists=false"
  // ghost. (This worked at all on dev builds because Expo Go's sandbox
  // permission check was the dominant failure; once that's gone, the
  // async-not-awaited bug surfaced.)
  try {
    const src = new File(uri);
    const dst = new File(stableUri);
    await src.copy(dst);
  } catch (err) {
    throw new Error(
      `Couldn't stage recording for upload. ` +
        `(${err instanceof Error ? err.message : "copy error"})`,
    );
  }

  // Verify the copy actually has bytes — silent zero-byte files are
  // common when stop() returns before the encoder flushes.
  // size is returned automatically when the file exists; no option needed.
  const info = await getInfoAsync(stableUri);
  console.log(
    "[voice] copied to",
    stableUri,
    "size=",
    info.exists ? info.size : "(missing)",
    "exists=",
    info.exists,
  );
  if (!info.exists || info.size === 0) {
    await safeDelete(stableUri);
    throw new Error("Recording was empty (0 bytes). Try again.");
  }

  console.log("[voice] uploadAsync", url, "tokenLen=", token?.length ?? 0);

  let result;
  try {
    result = await uploadAsync(url, stableUri, {
      httpMethod: "POST",
      uploadType: FileSystemUploadType.MULTIPART,
      fieldName: "audio",
      mimeType: "audio/m4a",
      parameters: {},
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    });
  } catch (networkErr) {
    await safeDelete(stableUri);
    throw new Error(
      `Couldn't reach ${url}. Phone on same Wi-Fi as Mac? IP changed? ` +
        `(${networkErr instanceof Error ? networkErr.message : "network error"})`,
    );
  }
  // Drop the temp file once we have a response (success OR error — the
  // body's been read either way, no point keeping the audio around).
  await safeDelete(stableUri);

  let parsed: unknown = null;
  try {
    parsed = result.body ? JSON.parse(result.body) : null;
  } catch {
    throw new Error(
      `Server returned ${result.status} with non-JSON body: ${result.body.slice(0, 200)}`,
    );
  }
  const json = parsed as VoiceParseResponse & {
    detail?: { code?: string; message?: string };
  } | null;

  if (result.status < 200 || result.status >= 300) {
    const detail = json?.detail;
    if (detail && typeof detail === "object") {
      throw new ApiError(
        result.status,
        detail.code ?? "ERROR",
        detail.message ?? "Voice command failed",
      );
    }
    throw new ApiError(
      result.status,
      "ERROR",
      `Voice command failed (HTTP ${result.status})`,
    );
  }
  return json as VoiceParseResponse;
}

async function uploadFileCommand(file: PickedFile): Promise<VoiceParseResponse> {
  // Receipt / bill upload. Same multipart shape as voice but the field
  // is "file" (matches the backend `UploadFile = File(...)` param name)
  // and the URL is the new /command/file endpoint.
  //
  // Unlike voice, we don't need to stage-copy: the file-picker wrapper
  // already copied the selection into our cache dir, so the URI passed
  // in is one we can read from cross-module.
  const token = getAccessToken();
  const url = `${BASE_URL}/voice/command/parse`;

  // Sanity-check size before we ship it across the LAN. Matches the
  // backend's MAX_FILE_BYTES so the user gets a clean local error
  // instead of waiting for the server to reject.
  if (file.size != null && file.size > 15 * 1024 * 1024) {
    throw new Error("File exceeds 15 MB limit. Crop or resize the photo.");
  }

  let result;
  try {
    result = await uploadAsync(url, file.uri, {
      httpMethod: "POST",
      uploadType: FileSystemUploadType.MULTIPART,
      fieldName: "file",
      mimeType: file.mimeType,
      parameters: {},
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    });
  } catch (networkErr) {
    throw new Error(
      `Couldn't reach ${url}. ` +
        `(${networkErr instanceof Error ? networkErr.message : "network error"})`,
    );
  }

  let parsed: unknown = null;
  try {
    parsed = result.body ? JSON.parse(result.body) : null;
  } catch {
    throw new Error(
      `Server returned ${result.status} with non-JSON body: ${result.body.slice(0, 200)}`,
    );
  }
  const json = parsed as
    | (VoiceParseResponse & {
        detail?: { code?: string; message?: string };
      })
    | null;

  if (result.status < 200 || result.status >= 300) {
    const detail = json?.detail;
    if (detail && typeof detail === "object") {
      throw new ApiError(
        result.status,
        detail.code ?? "ERROR",
        detail.message ?? "File command failed",
      );
    }
    throw new ApiError(
      result.status,
      "ERROR",
      `File command failed (HTTP ${result.status})`,
    );
  }
  return json as VoiceParseResponse;
}

// -- pieces ------------------------------------------------------------------

// Shared look for the two segmented controls in the sheet (input mode and
// expense/income): one bordered track, the active segment lifted onto the
// card surface with a hairline border. No accent fill.
function makeSegmentStyles(colors: ColorPalette) {
  return StyleSheet.create({
    track: {
      flexDirection: "row",
      gap: 2,
      padding: 2,
      height: 36,
      borderRadius: radius.md,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: colors.outlineVariant,
      backgroundColor: colors.surfaceContainerHigh,
    },
    seg: {
      flex: 1,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "center",
      gap: 6,
      paddingHorizontal: spacing.sm,
      borderRadius: radius.sm,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: "transparent",
    },
    segActive: {
      backgroundColor: colors.surfaceContainer,
      borderColor: colors.outlineVariant,
    },
    segText: {
      fontSize: 13.5,
      fontWeight: "500",
      color: colors.onSurfaceVariant,
    },
    segTextActive: { color: colors.onSurface },
  });
}

// Mode selector: three-up segment that swaps the input UI in the modal.
// "file" is rendered but disabled (`Soon`) so the placement reads as
// intentional rather than half-built; tapping it does nothing.
function ModeSegment({
  mode,
  onChange,
}: {
  mode: InputMode;
  onChange: (next: InputMode) => void;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeSegmentStyles(colors), [colors]);
  const items: {
    id: InputMode;
    icon: ComponentProps<typeof SymbolView>["name"];
    label: string;
    disabled?: boolean;
  }[] = [
    {
      id: "voice",
      icon: { ios: "mic", android: "mic", web: "mic" },
      label: "Voice",
    },
    {
      id: "text",
      icon: {
        ios: "keyboard",
        android: "keyboard",
        web: "keyboard",
      },
      label: "Text",
    },
    {
      id: "file",
      icon: {
        ios: "paperclip",
        android: "attach_file",
        web: "attach_file",
      },
      label: "File",
    },
  ];
  return (
    <View style={[styles.track, { marginTop: spacing.lg }]}>
      {items.map((it) => {
        const active = mode === it.id;
        return (
          <Pressable
            key={it.id}
            onPress={() => !it.disabled && onChange(it.id)}
            disabled={it.disabled}
            style={({ pressed }) => [
              styles.seg,
              active && styles.segActive,
              it.disabled && { opacity: 0.4 },
              pressed && !it.disabled && { opacity: 0.7 },
            ]}
            accessibilityRole="button"
            accessibilityLabel={`${it.label} input`}
            accessibilityState={{ selected: active, disabled: it.disabled }}
          >
            <SymbolView
              name={it.icon}
              tintColor={active ? colors.onSurface : colors.onSurfaceVariant}
              size={14}
            />
            <Text
              style={[styles.segText, active && styles.segTextActive]}
              numberOfLines={1}
            >
              {it.label}
            </Text>
            {it.disabled ? <Chip>Soon</Chip> : null}
          </Pressable>
        );
      })}
    </View>
  );
}

// Multi-line text command entry used when mode === "text". Send button
// mirrors the assistant chat's composer so users get a consistent
// muscle-memory across the two surfaces.
function TextEntry({
  value,
  onChange,
  onSubmit,
  disabled,
}: {
  value: string;
  onChange: (next: string) => void;
  onSubmit: () => void;
  disabled?: boolean;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeTextEntryStyles(colors), [colors]);
  const [focused, setFocused] = useState(false);
  const canSend = !disabled && value.trim().length > 0;
  return (
    <View style={[styles.wrap, focused && styles.wrapFocused]}>
      <TextInput
        value={value}
        onChangeText={onChange}
        placeholder="e.g. 200 on coffee · monthly 1500 rent"
        placeholderTextColor={colors.onSurfaceMuted}
        style={styles.input}
        multiline
        autoFocus
        editable={!disabled}
        maxLength={4000}
        textAlignVertical="top"
        returnKeyType="send"
        onSubmitEditing={() => canSend && onSubmit()}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
      />
      <Pressable
        onPress={onSubmit}
        disabled={!canSend}
        style={({ pressed }) => [
          styles.sendBtn,
          !canSend && { opacity: 0.4 },
          pressed && canSend && { opacity: 0.8 },
        ]}
        accessibilityRole="button"
        accessibilityLabel="Send command"
      >
        <SymbolView
          name={{
            ios: "arrow.up",
            android: "arrow_upward",
            web: "arrow_upward",
          }}
          tintColor={colors.surface}
          size={16}
        />
      </Pressable>
    </View>
  );
}

function makeTextEntryStyles(colors: ColorPalette) {
  return StyleSheet.create({
    wrap: {
      flexDirection: "row",
      alignItems: "flex-end",
      gap: spacing.sm,
      marginTop: spacing.xl,
      minHeight: 44,
      paddingLeft: spacing.md,
      paddingRight: 4,
      paddingVertical: 3,
      borderRadius: radius.md,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: colors.outlineVariant,
      backgroundColor: colors.surfaceContainer,
    },
    wrapFocused: { borderColor: colors.outline },
    input: {
      flex: 1,
      minHeight: 72,
      maxHeight: 140,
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
  });
}

// Receipt / bill picker for file mode. Pressing "Pick a file" opens the
// system picker; on selection the upload + review flow is handled by
// the parent (so the busy/error state lives next to the rest of the
// modal's phase machinery rather than being duplicated here).
function FileEntry({ onPick }: { onPick: () => Promise<void> }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeFileEntryStyles(), []);
  return (
    <View style={styles.wrap}>
      <SymbolView
        name={{
          ios: "doc.text.image",
          android: "receipt_long",
          web: "receipt_long",
        }}
        tintColor={colors.onSurfaceVariant}
        size={24}
      />
      <Text style={text.bodySemibold}>Pick a receipt or bill</Text>
      <Meta style={styles.subtitle}>
        Photo, PDF, or screenshot — we'll extract the merchant, amount,
        and date for you to review.
      </Meta>
      <Button
        title="Pick a file"
        variant="primary"
        onPress={() => {
          void onPick();
        }}
        icon={
          <SymbolView
            name={{
              ios: "paperclip",
              android: "attach_file",
              web: "attach_file",
            }}
            tintColor={colors.surface}
            size={16}
          />
        }
      />
    </View>
  );
}

function makeFileEntryStyles() {
  return StyleSheet.create({
    wrap: {
      alignItems: "center",
      gap: spacing.sm,
      marginTop: spacing.xl,
      paddingHorizontal: spacing.lg,
    },
    subtitle: {
      textAlign: "center",
      lineHeight: 18,
      maxWidth: 300,
      marginBottom: spacing.sm,
    },
  });
}

function MicButton({
  onPress,
  icon,
  label,
}: {
  onPress: () => void;
  icon: string;
  label: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={{ alignItems: "center", marginTop: spacing.xl }}>
      {/* Flat ink disc inside a single hairline ring — no glow. */}
      <View style={styles.micRing}>
        <Pressable
          onPress={onPress}
          accessibilityRole="button"
          accessibilityLabel={label}
          style={({ pressed }) => [
            styles.micButton,
            pressed && { opacity: 0.85 },
          ]}
        >
          <SymbolView
            name={
              {
                ios: icon as never,
                android: icon === "stop.fill" ? "stop" : "mic",
                web: icon === "stop.fill" ? "stop" : "mic",
              } as never
            }
            tintColor={colors.surface}
            size={26}
          />
        </Pressable>
      </View>
      <Meta style={{ marginTop: spacing.sm }}>{label}</Meta>
    </View>
  );
}

function Waveform({ active }: { active: boolean }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  // Eight bars with staggered scale animation. Visual only — not tied to
  // the actual audio amplitude; that's a polish iteration for later.
  const anims = useRef(
    Array.from({ length: 8 }).map(() => new Animated.Value(0.3)),
  ).current;

  useEffect(() => {
    if (!active) return;
    const loops = anims.map((v, i) =>
      Animated.loop(
        Animated.sequence([
          Animated.timing(v, {
            toValue: 1,
            duration: 500 + i * 50,
            delay: i * 60,
            easing: Easing.inOut(Easing.quad),
            useNativeDriver: true,
          }),
          Animated.timing(v, {
            toValue: 0.3,
            duration: 500 + i * 50,
            easing: Easing.inOut(Easing.quad),
            useNativeDriver: true,
          }),
        ]),
      ),
    );
    loops.forEach((l) => l.start());
    return () => loops.forEach((l) => l.stop());
  }, [active, anims]);

  return (
    <View style={styles.waveform}>
      {anims.map((v, i) => (
        <Animated.View
          key={i}
          style={[
            styles.waveformBar,
            {
              transform: [{ scaleY: v }],
            },
          ]}
        />
      ))}
    </View>
  );
}

function buildDraft(parsed: VoiceParseResponse): VoiceDraft {
  // The parse response carries either a fully-resolved draft (when
  // intent=add_transaction) or no draft (unknown intent, error). Map
  // the draft's flat shape into the modal's editable VoiceDraft and
  // surface any detected recurrence via the isRecurring toggle.
  const d = parsed.draft;
  if (!d) {
    return {
      merchantName: "",
      amount: "0",
      type: "expense",
      isRecurring: false,
      frequency: "monthly",
      interval: "1",
      logFirstOccurrence: true,
    };
  }
  return {
    merchantName: d.merchant_name,
    amount: String(d.amount),
    type: d.transaction_type,
    isRecurring: !!d.recurrence,
    frequency:
      (d.recurrence?.frequency as VoiceDraft["frequency"] | undefined) ??
      "monthly",
    interval: String(d.recurrence?.interval ?? 1),
    logFirstOccurrence: true,
  };
}

interface ReviewFormProps {
  state: ResultState;
  draft: VoiceDraft;
  setDraft: (d: VoiceDraft) => void;
}

function ReviewForm({ state, draft, setDraft }: ReviewFormProps) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const segStyles = useMemo(() => makeSegmentStyles(colors), [colors]);
  const [freqOpen, setFreqOpen] = useState(false);

  if (state.parsed.error && !state.parsed.draft) {
    return (
      <View style={styles.resultWrap}>
        {state.transcript ? (
          <Text style={styles.transcript}>"{state.transcript}"</Text>
        ) : null}
        <Text style={styles.errorInline}>{state.parsed.error}</Text>
      </View>
    );
  }

  return (
    <ScrollView
      style={styles.formScroll}
      contentContainerStyle={styles.formScrollContent}
      keyboardShouldPersistTaps="handled"
    >
      {state.transcript ? (
        <Text style={styles.transcript}>"{state.transcript}"</Text>
      ) : null}

      <Panel>
        <View style={styles.panelBody}>
          <View style={styles.formField}>
            <Label>Type</Label>
            <View style={segStyles.track}>
              {(["expense", "income"] as const).map((t) => {
                const active = draft.type === t;
                return (
                  <Pressable
                    key={t}
                    onPress={() => setDraft({ ...draft, type: t })}
                    style={[segStyles.seg, active && segStyles.segActive]}
                  >
                    <Text
                      style={[
                        segStyles.segText,
                        active && segStyles.segTextActive,
                      ]}
                    >
                      {t === "expense" ? "Expense" : "Income"}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
          </View>

          <View style={styles.formField}>
            <Label>Merchant</Label>
            <FormInput
              value={draft.merchantName}
              onChangeText={(v) => setDraft({ ...draft, merchantName: v })}
              maxLength={200}
            />
          </View>

          <View style={styles.formField}>
            <Label>Amount · {state.parsed.currency || "USD"}</Label>
            <FormInput
              value={draft.amount}
              onChangeText={(v) => setDraft({ ...draft, amount: v })}
              keyboardType="decimal-pad"
              style={styles.amountInput}
            />
          </View>
        </View>

        <View style={styles.panelSection}>
          <Pressable
            onPress={() =>
              setDraft({ ...draft, isRecurring: !draft.isRecurring })
            }
            style={styles.toggleRowVoice}
          >
            <View
              style={[
                styles.checkboxVoice,
                draft.isRecurring && styles.checkboxVoiceOn,
              ]}
            >
              {draft.isRecurring ? (
                <Text style={styles.checkMarkVoice}>✓</Text>
              ) : null}
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.toggleTitle}>Recurring</Text>
              <Meta style={{ marginTop: 2 }}>
                Auto-create this every cycle. Uncheck for a one-off.
              </Meta>
            </View>
          </Pressable>

          {draft.isRecurring ? (
            <>
              <View style={styles.formField}>
                <Label>Frequency</Label>
                <Pressable
                  onPress={() => setFreqOpen((v) => !v)}
                  style={[
                    styles.selectBoxVoice,
                    freqOpen && { borderColor: colors.outline },
                  ]}
                >
                  <Text style={styles.selectValueVoice}>
                    {freqLabel(draft.frequency)}
                  </Text>
                  <SymbolView
                    name={{
                      ios: freqOpen ? "chevron.up" : "chevron.down",
                      android: freqOpen ? "expand_less" : "expand_more",
                      web: freqOpen ? "expand_less" : "expand_more",
                    }}
                    tintColor={colors.onSurfaceVariant}
                    size={14}
                  />
                </Pressable>
                {freqOpen ? (
                  <View style={styles.freqList}>
                    {FREQUENCIES.map((f, i) => {
                      const selected = draft.frequency === f;
                      return (
                        <Pressable
                          key={f}
                          onPress={() => {
                            setDraft({ ...draft, frequency: f });
                            setFreqOpen(false);
                          }}
                          style={({ pressed }) => [
                            styles.freqRow,
                            i > 0 && styles.freqRowDivider,
                            pressed && {
                              backgroundColor: colors.surfaceContainerHigh,
                            },
                          ]}
                        >
                          <Text
                            style={[
                              styles.freqText,
                              selected && styles.freqTextSelected,
                            ]}
                          >
                            {freqLabel(f)}
                          </Text>
                          {selected ? (
                            <SymbolView
                              name={{
                                ios: "checkmark",
                                android: "check",
                                web: "check",
                              }}
                              tintColor={colors.onSurface}
                              size={14}
                            />
                          ) : null}
                        </Pressable>
                      );
                    })}
                  </View>
                ) : null}
              </View>

              <View style={styles.formField}>
                <Label>
                  Interval (every N {draft.frequency.replace("ly", "")}s)
                </Label>
                <FormInput
                  value={draft.interval}
                  onChangeText={(v) => setDraft({ ...draft, interval: v })}
                  keyboardType="number-pad"
                  maxLength={3}
                />
              </View>

              <Pressable
                onPress={() =>
                  setDraft({
                    ...draft,
                    logFirstOccurrence: !draft.logFirstOccurrence,
                  })
                }
                style={styles.toggleRowVoice}
              >
                <View
                  style={[
                    styles.checkboxVoice,
                    draft.logFirstOccurrence && styles.checkboxVoiceOn,
                  ]}
                >
                  {draft.logFirstOccurrence ? (
                    <Text style={styles.checkMarkVoice}>✓</Text>
                  ) : null}
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={styles.toggleTitle}>
                    Log first occurrence
                  </Text>
                  <Meta style={{ marginTop: 2 }}>
                    Include today's charge. Uncheck if it shouldn't post yet.
                  </Meta>
                </View>
              </Pressable>
            </>
          ) : null}
        </View>
      </Panel>
    </ScrollView>
  );
}

// Spec input: 44px, radius.md, hairline border that darkens on focus.
function FormInput({
  style,
  onFocus,
  onBlur,
  ...props
}: ComponentProps<typeof TextInput>) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [focused, setFocused] = useState(false);
  return (
    <TextInput
      {...props}
      placeholderTextColor={colors.onSurfaceMuted}
      onFocus={(e) => {
        setFocused(true);
        onFocus?.(e);
      }}
      onBlur={(e) => {
        setFocused(false);
        onBlur?.(e);
      }}
      style={[styles.formInput, focused && { borderColor: colors.outline }, style]}
    />
  );
}

function freqLabel(f: VoiceDraft["frequency"]): string {
  return f.charAt(0).toUpperCase() + f.slice(1);
}

// -- styles ------------------------------------------------------------------

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.55)",
    justifyContent: "flex-end",
  },
  dismissArea: { flex: 1 },
  sheet: {
    backgroundColor: colors.background,
    borderTopLeftRadius: radius.xl,
    borderTopRightRadius: radius.xl,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderColor: colors.outlineVariant,
    paddingHorizontal: spacing.lg,
    paddingTop: spacing.sm,
    paddingBottom: spacing.lg,
    minHeight: 420,
  },
  handle: {
    alignSelf: "center",
    width: 36,
    height: 4,
    borderRadius: radius.pill,
    backgroundColor: colors.outlineVariant,
    marginBottom: spacing.sm,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
    minHeight: 44,
  },
  headerText: { flex: 1, minWidth: 0, gap: 2 },
  closeButton: {
    width: 32,
    height: 32,
    borderRadius: radius.md,
    alignItems: "center",
    justifyContent: "center",
  },

  waveform: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    marginTop: spacing.xl,
    height: 56,
  },
  waveformBar: {
    width: 3,
    height: 40,
    borderRadius: radius.pill,
    backgroundColor: colors.onSurfaceVariant,
    opacity: 0.5,
  },

  micRing: {
    width: 80,
    height: 80,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.outlineVariant,
    alignItems: "center",
    justifyContent: "center",
  },
  micButton: {
    width: 72,
    height: 72,
    borderRadius: radius.pill,
    backgroundColor: colors.onSurface,
    alignItems: "center",
    justifyContent: "center",
  },

  permissionText: {
    ...text.body,
    color: colors.onSurfaceVariant,
    textAlign: "center",
    lineHeight: 21,
    marginTop: spacing.xl,
    paddingHorizontal: spacing.lg,
  },

  resultWrap: {
    marginTop: spacing.xl,
    gap: spacing.md,
  },
  transcript: {
    ...text.meta,
    fontStyle: "italic",
    lineHeight: 19,
  },
  errorInline: {
    color: colors.error,
    fontSize: 14,
    fontWeight: "500",
  },

  actionsRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "center",
    gap: spacing.sm,
    marginTop: spacing.lg,
    paddingTop: spacing.md,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.outlineVariant,
  },

  formScroll: { maxHeight: 400, marginTop: spacing.md },
  formScrollContent: { gap: spacing.md, paddingBottom: spacing.sm },
  panelBody: { padding: spacing.lg, gap: spacing.md },
  panelSection: {
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.sm,
    gap: spacing.md,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.outlineVariant,
  },
  formField: { gap: 6 },
  formInput: {
    height: 44,
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.outlineVariant,
    paddingHorizontal: spacing.md,
    color: colors.onSurface,
    fontSize: 15,
  },
  amountInput: { fontVariant: ["tabular-nums"] },

  toggleRowVoice: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: spacing.md,
    paddingVertical: spacing.sm,
  },
  checkboxVoice: {
    width: 18,
    height: 18,
    borderRadius: 4,
    borderWidth: 1,
    borderColor: colors.outline,
    alignItems: "center",
    justifyContent: "center",
    marginTop: 1,
  },
  checkboxVoiceOn: {
    backgroundColor: colors.onSurface,
    borderColor: colors.onSurface,
  },
  checkMarkVoice: { color: colors.surface, fontSize: 12, fontWeight: "600" },
  toggleTitle: {
    fontSize: 15,
    color: colors.onSurface,
    fontWeight: "500",
  },

  selectBoxVoice: {
    height: 44,
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.outlineVariant,
    paddingHorizontal: spacing.md,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  selectValueVoice: { color: colors.onSurface, fontSize: 15 },
  freqList: {
    marginTop: 4,
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.outlineVariant,
    overflow: "hidden",
  },
  freqRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    minHeight: 40,
    paddingHorizontal: spacing.md,
  },
  freqRowDivider: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.outlineVariant,
  },
  freqText: { color: colors.onSurface, fontSize: 15 },
  freqTextSelected: { fontWeight: "500" },
  });
