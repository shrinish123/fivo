import { ApiError, login } from "@fivo/api";
import { Link, useRouter } from "expo-router";
import { useState } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";

import { FormError } from "@/components/FormError";
import { GoogleSignInButton } from "@/components/GoogleSignInButton";
import { PasswordInput } from "@/components/PasswordInput";

export default function LoginScreen() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit() {
    setError(null);
    if (!email.trim() || !password) {
      setError("Email and password are required.");
      return;
    }
    setSubmitting(true);
    try {
      await login({ email: email.trim(), password });
      // login() persists tokens; the (tabs) layout reads isAuthenticated()
      // on every mount so a router.replace lands inside the authed tree.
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
      <View style={styles.inner}>
        <Text style={styles.title}>Fivo</Text>
        <Text style={styles.subtitle}>Voice-first finance</Text>

        <View style={styles.form}>
          <Text style={styles.label}>Email</Text>
          <TextInput
            value={email}
            onChangeText={setEmail}
            autoCapitalize="none"
            autoComplete="email"
            keyboardType="email-address"
            placeholder="you@example.com"
            placeholderTextColor="#5f6f6c"
            style={styles.input}
          />
          <Text style={[styles.label, { marginTop: 16 }]}>Password</Text>
          <PasswordInput
            value={password}
            onChangeText={setPassword}
            autoComplete="current-password"
            placeholder="••••••••"
            placeholderTextColor="#5f6f6c"
          />

          <FormError message={error} />

          <Pressable
            onPress={onSubmit}
            disabled={submitting}
            style={({ pressed }) => [
              styles.button,
              (pressed || submitting) && { opacity: 0.6 },
            ]}
          >
            {submitting ? (
              <ActivityIndicator color="#0B3A36" />
            ) : (
              <Text style={styles.buttonText}>Sign in</Text>
            )}
          </Pressable>

          <View style={styles.dividerRow}>
            <View style={styles.dividerLine} />
            <Text style={styles.dividerText}>or</Text>
            <View style={styles.dividerLine} />
          </View>

          <GoogleSignInButton />

          <View style={styles.altRow}>
            <Text style={styles.altText}>New here? </Text>
            <Link href={"/(auth)/signup" as never} style={styles.altLink}>
              Create an account
            </Link>
          </View>
        </View>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#0a1311" },
  inner: { flex: 1, paddingHorizontal: 28, justifyContent: "center" },
  title: {
    fontSize: 48,
    fontWeight: "800",
    color: "#6BD8CB",
    letterSpacing: -1,
  },
  subtitle: {
    fontSize: 12,
    color: "#5f6f6c",
    textTransform: "uppercase",
    letterSpacing: 2,
    marginTop: 4,
    marginBottom: 40,
  },
  form: {},
  label: {
    fontSize: 11,
    color: "#9aa6a3",
    textTransform: "uppercase",
    letterSpacing: 1.4,
    fontWeight: "700",
    marginBottom: 6,
  },
  input: {
    backgroundColor: "#11201e",
    borderColor: "#1d3431",
    borderWidth: 1,
    borderRadius: 14,
    paddingHorizontal: 16,
    paddingVertical: 14,
    color: "#e6f0ee",
    fontSize: 16,
  },
  button: {
    marginTop: 28,
    backgroundColor: "#6BD8CB",
    borderRadius: 16,
    paddingVertical: 14,
    alignItems: "center",
  },
  buttonText: {
    color: "#0B3A36",
    fontSize: 16,
    fontWeight: "700",
    letterSpacing: 0.5,
  },
  dividerRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    marginTop: 24,
    marginBottom: 16,
  },
  dividerLine: { flex: 1, height: 1, backgroundColor: "#1d3431" },
  dividerText: {
    color: "#5f6f6c",
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 1.4,
    textTransform: "uppercase",
  },
  altRow: { marginTop: 24, flexDirection: "row", justifyContent: "center" },
  altText: { color: "#9aa6a3", fontSize: 14 },
  altLink: { color: "#6BD8CB", fontSize: 14, fontWeight: "700" },
});
