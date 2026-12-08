import { SymbolView } from "expo-symbols";
import { forwardRef, useMemo, useState, type Ref } from "react";
import {
  Pressable,
  StyleSheet,
  TextInput,
  View,
  type TextInputProps,
} from "react-native";

import { radius, spacing, useTheme } from "@/lib/theme";

// Shared input look for the auth / profile / onboarding forms: 44px tall,
// radius.md, hairline outlineVariant border on surfaceContainer, border
// lifts to `outline` while focused.
function useInputStyles() {
  const { colors } = useTheme();
  return useMemo(
    () =>
      StyleSheet.create({
        input: {
          height: 44,
          backgroundColor: colors.surfaceContainer,
          borderColor: colors.outlineVariant,
          borderWidth: StyleSheet.hairlineWidth,
          borderRadius: radius.md,
          paddingHorizontal: spacing.md,
          color: colors.onSurface,
          fontSize: 15,
        },
        focused: { borderColor: colors.outline },
      }),
    [colors],
  );
}

/** Themed single-line TextInput with the focus-border behaviour baked in. */
export const TextField = forwardRef<TextInput, TextInputProps>(
  function TextField({ style, onFocus, onBlur, ...rest }, ref) {
    const { colors } = useTheme();
    const s = useInputStyles();
    const [focused, setFocused] = useState(false);
    return (
      <TextInput
        ref={ref}
        placeholderTextColor={colors.onSurfaceVariant}
        {...rest}
        onFocus={(e) => {
          setFocused(true);
          onFocus?.(e);
        }}
        onBlur={(e) => {
          setFocused(false);
          onBlur?.(e);
        }}
        style={[s.input, focused && s.focused, style]}
      />
    );
  },
);

interface Props extends Omit<TextInputProps, "secureTextEntry"> {
  /** Used by accessibility tooling and for testing — defaults to "Password". */
  fieldLabel?: string;
  /** The input itself, so a form can move focus here from the field before. */
  inputRef?: Ref<TextInput>;
}

/**
 * Password input with an eye toggle on the right side that flips
 * secureTextEntry on/off. Inherits all TextInput props.
 */
export function PasswordInput({
  fieldLabel = "Password",
  style,
  inputRef,
  ...rest
}: Props) {
  const { colors } = useTheme();
  const [hidden, setHidden] = useState(true);
  return (
    <View style={styles.wrap}>
      <TextField
        {...rest}
        ref={inputRef}
        secureTextEntry={hidden}
        style={[styles.input, style]}
      />
      <Pressable
        onPress={() => setHidden((v) => !v)}
        hitSlop={10}
        accessibilityRole="button"
        accessibilityLabel={hidden ? `Show ${fieldLabel}` : `Hide ${fieldLabel}`}
        style={({ pressed }) => [
          styles.toggle,
          pressed && { opacity: 0.6 },
        ]}
      >
        <SymbolView
          name={
            hidden
              ? { ios: "eye", android: "visibility", web: "visibility" }
              : {
                  ios: "eye.slash",
                  android: "visibility_off",
                  web: "visibility_off",
                }
          }
          tintColor={colors.onSurfaceVariant}
          size={18}
        />
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { position: "relative" },
  input: { paddingRight: 44 },
  toggle: {
    position: "absolute",
    right: 6,
    top: 0,
    bottom: 0,
    justifyContent: "center",
    alignItems: "center",
    width: 32,
  },
});
