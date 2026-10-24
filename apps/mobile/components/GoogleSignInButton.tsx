import { ApiError, googleSignin } from "@fivo/api";
import {
  GoogleSignin,
  isErrorWithCode,
  statusCodes,
} from "@react-native-google-signin/google-signin";
import { useRouter } from "expo-router";
import { useMemo, useState } from "react";
import {
  ActivityIndicator,
  Image,
  Pressable,
  StyleSheet,
  Text,
  View,
} from "react-native";

import { setCachedInitial } from "@/components/ScreenHeader";
import { resetOnboardingCheck } from "@/lib/onboarding-gate";
import { radius, spacing, useTheme, type ColorPalette } from "@/lib/theme";

// One-time SDK configuration. Safe to run at module scope — Google's
// docs explicitly support it and it short-circuits on subsequent calls.
// `webClientId` is what Google embeds as the id_token's `aud` claim;
// the backend verifies tokens against this single audience.
// `iosClientId` enables iOS-side configuration when we add that target.
const WEB_CLIENT_ID = process.env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID;
const IOS_CLIENT_ID = process.env.EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID;

if (WEB_CLIENT_ID) {
  GoogleSignin.configure({
    webClientId: WEB_CLIENT_ID,
    iosClientId: IOS_CLIENT_ID,
    // Default scopes (openid/profile/email) are added automatically
    // when you ask for an id_token, so no `scopes` array needed.
    offlineAccess: false,
  });
}

interface Props {
  // Called when sign-in fully completes, after tokens are persisted.
  // Parent screen typically does `router.replace("/(tabs)")` here.
  onSuccess?: () => void;
}

// Sign-in-with-Google button shared by login + signup screens. Uses the
// native Google Sign-In SDK rather than raw OAuth — Google's Android
// OAuth client doesn't permit raw code or implicit flows from outside
// the SDK, so expo-auth-session was a dead end.
//
// The backend treats signup and login as the same op (POST /auth/google
// with id_token): existing email → login, new email → create.
export function GoogleSignInButton({ onSuccess }: Props) {
  const router = useRouter();
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const missingConfig = !WEB_CLIENT_ID;

  async function onPress() {
    if (missingConfig || busy) return;
    setError(null);
    setBusy(true);
    try {
      // hasPlayServices throws on devices without Google Play (e.g. some
      // Android emulators without Play); fall through to the catch below.
      await GoogleSignin.hasPlayServices({ showPlayServicesUpdateDialog: true });
      const result = await GoogleSignin.signIn();
      console.log("[google] native signIn result", {
        type: result.type,
        hasIdToken: !!result.data?.idToken,
      });

      if (result.type !== "success") {
        // User cancelled — not an error worth surfacing.
        setBusy(false);
        return;
      }

      const idToken = result.data.idToken;
      if (!idToken) {
        setError("Google didn't return an ID token. Check the web client ID.");
        setBusy(false);
        return;
      }

      console.log("[google] exchanging idToken with backend");
      const tokens = await googleSignin(idToken);
      console.log("[google] backend returned tokens; routing");
      setCachedInitial((tokens.user.first_name?.[0] ?? "?").toUpperCase());
      // Force the tabs gate to re-probe onboarded_at; otherwise a
      // freshly-created Google user might land on the home tab before
      // the gate notices their onboarded_at is null.
      resetOnboardingCheck();
      if (onSuccess) onSuccess();
      else router.replace("/(tabs)" as never);
    } catch (e) {
      if (isErrorWithCode(e)) {
        // Standard library error codes — translate to something human.
        switch (e.code) {
          case statusCodes.SIGN_IN_CANCELLED:
            // User dismissed the picker; stay silent.
            break;
          case statusCodes.IN_PROGRESS:
            setError("Sign-in already in progress.");
            break;
          case statusCodes.PLAY_SERVICES_NOT_AVAILABLE:
            setError("Google Play Services unavailable on this device.");
            break;
          default:
            console.warn("[google] native SDK error", e.code, e.message);
            setError(e.message || "Google sign-in failed");
        }
      } else if (e instanceof ApiError) {
        setError(e.message);
      } else {
        console.warn("[google] unexpected error", e);
        setError(e instanceof Error ? e.message : "Couldn't sign in");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={{ gap: spacing.sm }}>
      <Pressable
        onPress={onPress}
        disabled={busy || missingConfig}
        style={({ pressed }) => [
          styles.button,
          (busy || missingConfig) && { opacity: 0.5 },
          pressed && { backgroundColor: colors.surfaceContainerHigh },
        ]}
        accessibilityLabel="Sign in with Google"
      >
        {busy ? (
          <ActivityIndicator color={colors.onSurface} size="small" />
        ) : (
          <View style={styles.row}>
            <Image
              source={require("../assets/images/google-g.png")}
              style={styles.logo}
              resizeMode="contain"
            />
            <Text style={styles.label}>
              {missingConfig
                ? "Google sign-in not configured"
                : "Continue with Google"}
            </Text>
          </View>
        )}
      </Pressable>
      {error ? <Text style={styles.error}>{error}</Text> : null}
    </View>
  );
}

// Secondary-style button (bordered, surfaceContainer) matching the app's
// `Button variant="secondary"`, keeping Google's real 4-colour G mark.
const makeStyles = (colors: ColorPalette) =>
  StyleSheet.create({
    button: {
      height: 40,
      alignItems: "center",
      justifyContent: "center",
      paddingHorizontal: spacing.lg,
      borderRadius: radius.md,
      backgroundColor: colors.surfaceContainer,
      borderColor: colors.outlineVariant,
      borderWidth: StyleSheet.hairlineWidth,
    },
    row: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.sm,
    },
    logo: {
      width: 16,
      height: 16,
    },
    label: {
      color: colors.onSurface,
      fontSize: 15,
      fontWeight: "500",
    },
    error: {
      color: colors.error,
      fontSize: 13,
      textAlign: "center",
    },
  });
