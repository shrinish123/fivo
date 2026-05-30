import { SymbolView } from "expo-symbols";
import { useState } from "react";
import {
  Pressable,
  StyleSheet,
  TextInput,
  View,
  type TextInputProps,
} from "react-native";

interface Props extends Omit<TextInputProps, "secureTextEntry"> {
  /** Used by accessibility tooling and for testing — defaults to "Password". */
  fieldLabel?: string;
}

/**
 * Password input with an eye toggle on the right side that flips
 * secureTextEntry on/off. Inherits all TextInput props.
 */
export function PasswordInput({
  fieldLabel = "Password",
  style,
  ...rest
}: Props) {
  const [hidden, setHidden] = useState(true);
  return (
    <View style={styles.wrap}>
      <TextInput
        {...rest}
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
          tintColor="#9aa6a3"
          size={20}
        />
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { position: "relative" },
  input: {
    backgroundColor: "#11201e",
    borderColor: "#1d3431",
    borderWidth: 1,
    borderRadius: 14,
    paddingHorizontal: 16,
    paddingRight: 44,
    paddingVertical: 14,
    color: "#e6f0ee",
    fontSize: 16,
  },
  toggle: {
    position: "absolute",
    right: 12,
    top: 0,
    bottom: 0,
    justifyContent: "center",
    alignItems: "center",
    width: 32,
  },
});
