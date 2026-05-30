import { useEffect, useState } from "react";
import { Keyboard, Platform } from "react-native";

// React Native's KeyboardAvoidingView is great for content-flow layouts
// where you can simply wrap a screen body — assistant chat tab uses it
// successfully. But it doesn't help bottom-anchored sheets (voice modal,
// future bottom-sheet pickers) because those need to lift the sheet
// itself, not the content inside.
//
// `useKeyboardHeight` is the primitive: it returns the current height
// of the soft keyboard (0 when hidden). Consumers apply it however
// their layout needs — paddingBottom on a backdrop, marginBottom on a
// sheet, animated offsets, whatever fits the structure.
//
// Usage:
//   const kb = useKeyboardHeight();
//   <View style={{ paddingBottom: kb }}>...</View>
//
// Platform notes:
// - iOS fires `keyboardWillShow` / `keyboardWillHide` ~250ms before the
//   keyboard actually animates. We listen to "will" events so the UI
//   moves in sync with the keyboard rather than after.
// - Android only emits `keyboardDidShow` / `keyboardDidHide` reliably
//   (the "will" events exist but fire AT the same time as "did"). So
//   we use "did" on Android — the lift happens a frame or two after
//   the keyboard appears, which is acceptable.
export function useKeyboardHeight(): number {
  const [height, setHeight] = useState(0);

  useEffect(() => {
    const showEvent =
      Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow";
    const hideEvent =
      Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide";

    const showSub = Keyboard.addListener(showEvent, (e) => {
      setHeight(e.endCoordinates.height);
    });
    const hideSub = Keyboard.addListener(hideEvent, () => {
      setHeight(0);
    });

    return () => {
      showSub.remove();
      hideSub.remove();
    };
  }, []);

  return height;
}
