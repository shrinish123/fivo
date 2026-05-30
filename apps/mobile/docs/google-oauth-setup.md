# Google sign-in setup (mobile)

Web already uses `NEXT_PUBLIC_GOOGLE_CLIENT_ID` + Google Identity Services
on the page directly. Mobile can't do that — Expo apps go through
**expo-auth-session** with the Google provider, which means a separate
OAuth client per platform.

You need **3 client IDs** from Google Cloud Console and they all live in
the **same** GCP project so they share the same OAuth consent screen.
The mobile code will read them from `apps/mobile/.env`.

---

## 1. Pick the GCP project

Use the same project as web. If the web client ID was issued by a
different project, create a new one for the whole product or move web
into the same project — Google verifies the audience on the server, and
you want a single `iss=accounts.google.com` + `aud=<client>` pair the
backend can trust.

> Open https://console.cloud.google.com/, pick the project, go to
> **APIs & Services → Credentials**.

## 2. Configure the OAuth consent screen (if not already)

1. **APIs & Services → OAuth consent screen**
2. User type: **External**
3. App name: `Fivo` (or whatever the web uses — they share this)
4. User support email + developer contact: your email
5. Scopes: leave defaults (`openid`, `email`, `profile`)
6. Test users: add your own gmail while you're in testing mode

You only do this once per project. Web's existing client uses this
screen too.

## 3. Create the 3 OAuth client IDs

In **APIs & Services → Credentials → + Create credentials → OAuth client
ID**. Do this **three times**:

### A. Web client (for backend ID-token verification)

If web already has one, **reuse it** — don't make a second. Otherwise:

- Application type: **Web application**
- Name: `Fivo Web`
- Authorized JavaScript origins:
  - `http://localhost:3000`
  - `https://fivoai.netlify.app`
- Authorized redirect URIs: (optional, leave blank if using GSI on web)

The "web" client ID is what the backend uses as the `audience` when it
verifies any Google ID token (regardless of which platform issued it).
The mobile clients below issue ID tokens whose audience the backend
recognizes because we pass this web client ID as `webClientId` in the
Expo Google auth request.

### B. iOS client

- Application type: **iOS**
- Name: `Fivo iOS`
- Bundle ID: `com.shrinish123.fivo`  (matches `app.json`
  `ios.bundleIdentifier`)

That's all iOS needs — no SHA1 fingerprint, just the bundle ID.

### C. Android client

- Application type: **Android**
- Name: `Fivo Android`
- Package name: `com.shrinish123.fivo`  (matches `app.json` `android.package`)
- SHA-1 certificate fingerprint:
  - For **EAS development builds**, run this and paste the result:
    ```sh
    cd apps/mobile
    eas credentials
    # → select Android → development profile → see "Default Keystore" → "SHA1 Fingerprint"
    ```
    Or generate the keystore first if you haven't:
    ```sh
    eas credentials --platform android --profile development
    ```
  - For **production**, you'll add another Android OAuth client with
    the prod keystore's SHA-1 fingerprint. Skip until you're shipping.

> **Common gotcha:** if the Android SHA-1 is wrong, sign-in opens the
> Google chooser fine but fails with `DEVELOPER_ERROR` when the user
> picks an account. The fix is always "check the SHA-1 matches the
> keystore that actually signs the app".

## 4. Add the IDs to `apps/mobile/.env`

```env
EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID=000000000000-xxxxxxxxxxxxxxxxxxxxx.apps.googleusercontent.com
EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID=000000000000-yyyyyyyyyyyyyyyyyyyyy.apps.googleusercontent.com
EXPO_PUBLIC_GOOGLE_ANDROID_CLIENT_ID=000000000000-zzzzzzzzzzzzzzzzzzzzz.apps.googleusercontent.com
```

These are public — they're embedded in the app binary, that's by design.
The backend is what enforces audience + signature.

## 5. Install Expo deps

```sh
cd apps/mobile
npx expo install expo-auth-session expo-crypto expo-web-browser
```

## 6. Rebuild dev client

`expo-auth-session` uses native modules for the in-app browser, so:

```sh
eas build --profile development --platform android
# or --platform ios
```

After install on device, you're done — the mobile code (next step) will
pick up the env vars and the Google button will work.

---

## What the backend does with the ID token

Once mobile gets an `id_token` from Google, it POSTs to `/auth/google`
with `{ id_token }`. The backend:

1. Verifies the JWT signature using Google's published JWKS.
2. Checks the `aud` claim matches **the web client ID** (because we set
   `webClientId` in Expo's request — Google issues tokens against that
   client even when the platform-specific iOS/Android client kicked off
   the flow).
3. Looks up the user by email; creates one if new.
4. Returns our own `{ access_token, refresh_token }` pair.

That's why **all three client IDs must be in the same GCP project** —
the audience match wouldn't work cross-project.
