import { ApiError, signup } from "@fivo/api";
import { Link, useRouter } from "expo-router";
import { useState } from "react";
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

import { FormError } from "@/components/FormError";
import { GoogleSignInButton } from "@/components/GoogleSignInButton";
import { PasswordInput } from "@/components/PasswordInput";

export default function SignupScreen() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit() {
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
      <ScrollView contentContainerStyle={styles.inner}>
        <Text style={styles.title}>Create account</Text>
        <Text style={styles.subtitle}>Start tracking with your voice</Text>

        <Text style={styles.label}>First name</Text>
        <TextInput
          value={firstName}
          onChangeText={setFirstName}
          autoCapitalize="words"
          autoComplete="given-name"
          style={styles.input}
        />
        <Text style={[styles.label, { marginTop: 16 }]}>Last name</Text>
        <TextInput
          value={lastName}
          onChangeText={setLastName}
          autoCapitalize="words"
          autoComplete="family-name"
          style={styles.input}
        />
        <Text style={[styles.label, { marginTop: 16 }]}>Email</Text>
        <TextInput
          value={email}
          onChangeText={setEmail}
          autoCapitalize="none"
          autoComplete="email"
          keyboardType="email-address"
          style={styles.input}
        />
        <Text style={[styles.label, { marginTop: 16 }]}>Password</Text>
        <PasswordInput
          value={password}
          onChangeText={setPassword}
          autoComplete="new-password"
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
            <Text style={styles.buttonText}>Create account</Text>
          )}
        </Pressable>

        <View style={styles.dividerRow}>
          <View style={styles.dividerLine} />
          <Text style={styles.dividerText}>or</Text>
          <View style={styles.dividerLine} />
        </View>

        <GoogleSignInButton />

        <View style={styles.altRow}>
          <Text style={styles.altText}>Already have an account? </Text>
          <Link href={"/(auth)/login" as never} style={styles.altLink}>
            Sign in
          </Link>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#0a1311" },
  inner: { paddingHorizontal: 28, paddingVertical: 60, flexGrow: 1 },
  title: {
    fontSize: 32,
    fontWeight: "800",
    color: "#e6f0ee",
    letterSpacing: -0.5,
  },
  subtitle: { fontSize: 14, color: "#9aa6a3", marginTop: 4, marginBottom: 32 },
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
