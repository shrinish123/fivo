import { Redirect } from "expo-router";

// Catch-all landing for the OAuth redirect URI
// (com.shrinish123.fivo://oauthredirect). The actual sign-in result is
// already consumed by expo-auth-session's `WebBrowser.maybeCompleteAuth-
// Session()` call at module scope in GoogleSignInButton — we just need
// a real route here so Expo Router doesn't render the +not-found screen
// during the split second between Chrome handing control back and the
// GoogleSignInButton's useEffect running the token exchange + final
// router.replace("/(tabs)").
//
// Returning a <Redirect /> means even if the user gets here without an
// in-flight auth session (e.g. they tapped a stale deep link), they
// land somewhere meaningful.
export default function OAuthRedirect() {
  return <Redirect href={"/(tabs)" as never} />;
}
