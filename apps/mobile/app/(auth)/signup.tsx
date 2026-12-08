import { ApiError, signup } from "@fivo/api";
import { Link, useRouter } from "expo-router";
import { useMemo, useRef, useState } from "react";
import {
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  View,
  type TextInput,
} from "react-native";

import { FormError } from "@/components/FormError";
import { GoogleSignInButton } from "@/components/GoogleSignInButton";
import { PasswordInput, TextField } from "@/components/PasswordInput";
import { Button, Label, Meta } from "@/components/ui";
import { spacing, useTheme, type ColorPalette } from "@/lib/theme";

export default function SignupScreen() {
  const router = useRouter();
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeAuthStyles(colors), [colors]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Return moves to the next field; on the last one it submits.
  const lastNameRef = useRef<TextInput>(null);
  const emailRef = useRef<TextInput>(null);
  const passwordRef = useRef<TextInput>(null);

  async function onSubmit() {
    if (submitting) return; // Return pressed again while the first is on its way
    setError(null);
    if (!email.trim() || !password || !firstName.trim() || !lastName.trim()) {
      setError("All fields are required.");
      return;
    }
    setSubmitting(true);
    try {
      await signup({
        email: email.trim(),
        password,
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        preferred_currency: "INR",
      });
      router.replace("/(tabs)");
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Something went wrong.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <KeyboardAvoidingView
      behavior={Platform.OS === "ios" ? "padding" : undefined}
      style={styles.container}
    >
      <ScrollView
        contentContainerStyle={styles.inner}
        keyboardShouldPersistTaps="handled"
      >
        <View style={styles.form}>
          <Text style={styles.wordmark}>fivo</Text>
          <Text style={text.pageTitle}>Create account</Text>
          <Meta style={styles.subtitle}>Start tracking with your voice</Meta>

          <View style={styles.nameRow}>
            <View style={[styles.field, styles.nameCol]}>
              <Label>First name</Label>
              <TextField
                value={firstName}
                onChangeText={setFirstName}
                autoCapitalize="words"
                autoComplete="given-name"
                returnKeyType="next"
                onSubmitEditing={() => lastNameRef.current?.focus()}
                blurOnSubmit={false}
              />
            </View>
            <View style={[styles.field, styles.nameCol]}>
              <Label>Last name</Label>
              <TextField
                value={lastName}
                onChangeText={setLastName}
                autoCapitalize="words"
                autoComplete="family-name"
                ref={lastNameRef}
                returnKeyType="next"
                onSubmitEditing={() => emailRef.current?.focus()}
                blurOnSubmit={false}
              />
            </View>
          </View>
          <View style={[styles.field, { marginTop: spacing.lg }]}>
            <Label>Email</Label>
            <TextField
              value={email}
              onChangeText={setEmail}
              autoCapitalize="none"
              autoComplete="email"
              keyboardType="email-address"
              ref={emailRef}
              returnKeyType="next"
              onSubmitEditing={() => passwordRef.current?.focus()}
              blurOnSubmit={false}
            />
          </View>
          <View style={[styles.field, { marginTop: spacing.lg }]}>
            <Label>Password</Label>
            <PasswordInput
              value={password}
              onChangeText={setPassword}
              autoComplete="new-password"
              inputRef={passwordRef}
              returnKeyType="go"
              onSubmitEditing={onSubmit}
            />
          </View>

          <FormError message={error} />

          <Button
            title="Create account"
            variant="primary"
            onPress={onSubmit}
            loading={submitting}
            style={styles.submit}
          />

          <View style={styles.dividerRow}>
            <View style={styles.dividerLine} />
            <Meta>or</Meta>
            <View style={styles.dividerLine} />
          </View>

          <GoogleSignInButton />

          <View style={styles.altRow}>
            <Meta>Already have an account? </Meta>
            <Link href={"/(auth)/login" as never} style={styles.altLink}>
              Sign in
            </Link>
          </View>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

// Same shape as the login screen's styles, plus the two-up name row.
const makeAuthStyles = (colors: ColorPalette) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.background },
    inner: {
      flexGrow: 1,
      justifyContent: "center",
      paddingHorizontal: spacing.lg,
      paddingVertical: spacing.xxl,
    },
    form: { width: "100%", maxWidth: 400, alignSelf: "center" },
    wordmark: {
      fontSize: 20,
      fontWeight: "600",
      letterSpacing: -0.6,
      color: colors.onSurface,
      marginBottom: spacing.xl,
    },
    subtitle: { marginTop: 4, marginBottom: spacing.xl },
    field: { gap: 6 },
    nameRow: { flexDirection: "row", gap: spacing.md },
    nameCol: { flex: 1, minWidth: 0 },
    submit: { marginTop: spacing.xl },
    dividerRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: spacing.md,
      marginVertical: spacing.lg,
    },
    dividerLine: {
      flex: 1,
      height: StyleSheet.hairlineWidth,
      backgroundColor: colors.outlineVariant,
    },
    altRow: {
      marginTop: spacing.xl,
      flexDirection: "row",
      justifyContent: "center",
      flexWrap: "wrap",
    },
    altLink: { color: colors.onSurface, fontSize: 13, fontWeight: "500" },
  });
