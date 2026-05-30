// Phantom tab — exists only so the tab bar reserves a middle slot for the
// FAB overlay (so the 4 real tab icons don't crowd into the FAB's space).
// `tabBarButton` is overridden to nothing, `href: null` prevents nav, so
// this screen is never actually rendered.
//
// Expo Router requires every Tabs.Screen to have a backing file; without
// this, the layout logs "No route named …" warnings every frame.
export default function VoiceSlot() {
  return null;
}
