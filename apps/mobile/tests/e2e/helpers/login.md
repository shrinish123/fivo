# Sign in helper

Signs in as the seeded local test user. The app must be built against a
backend that has this user (local backend through bolna/dev_tunnel.sh).

## Open the sign-in screen
Open the app and wait for the "Sign in" screen with Email and Password fields.
If the Home screen is already showing a greeting, skip the rest of this helper.

## Submit credentials
Type "{{email}}" into the Email field.
Type "{{password}}" into the Password field.
Tap the "Sign in" button.
Verify the Home screen shows a greeting that contains "{{first_name}}".
